from __future__ import annotations

import csv
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from load_data import run_pipeline


def copy_data_tree(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst)


def read_csv(path: Path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def db_counts(db_path: Path):
    con = sqlite3.connect(db_path)
    try:
        samples = con.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
        rejections = con.execute("SELECT COUNT(*) FROM rejection_occurrences").fetchone()[0]
        return {"samples": samples, "rejections": rejections}
    finally:
        con.close()


def sample_row(sample_id="S0001", **overrides):
    row = {
        "sample_id": sample_id,
        "subject_id": "SUBJ-001",
        "collection_date": "2026-03-14",
        "collection_time": "09:30",
        "dose_mg": "50",
        "cohort": "A",
        "age": "45",
        "sex": "M",
        "response": "yes",
        "site_notes": "",
    }
    row.update(overrides)
    return row


def write_site_a_csv(path: Path, rows):
    fieldnames = [
        "sample_id", "subject_id", "collection_date", "collection_time",
        "dose_mg", "cohort", "age", "sex", "response", "site_notes",
    ]
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


class TestPipelineAtomicPublish:
    def test_publishes_samples_and_rejections_atomically(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        write_site_a_csv(data_dir / "batch_1_site_A.csv", [
            sample_row("S0001"),
            sample_row("S0002", subject_id=""),  # invalid: missing subject
        ])
        db_path = tmp_path / "samples.db"

        result = run_pipeline(data_dir=data_dir, db_path=db_path)

        counts = db_counts(db_path)
        assert counts["samples"] == 1
        assert counts["rejections"] == 1
        assert result.accepted_inserted == 1
        assert result.rejections_inserted == 1

    def test_no_partial_changes_on_publication_error(self, tmp_path, monkeypatch):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        write_site_a_csv(data_dir / "batch_1_site_A.csv", [
            sample_row("S0001"),
            sample_row("S0002", subject_id=""),  # will stage a rejection
        ])
        db_path = tmp_path / "samples.db"

        import load_data

        real = load_data._publish_rejections

        def boom(*args, **kwargs):
            real(*args, **kwargs)
            raise RuntimeError("boom-secret-SQL-params")

        monkeypatch.setattr(load_data, "_publish_rejections", boom)

        with pytest.raises(RuntimeError):
            run_pipeline(data_dir=data_dir, db_path=db_path)

        # No partial publication: DB may not exist or have no rows.
        if db_path.exists():
            counts = db_counts(db_path)
            assert counts["samples"] == 0
            assert counts["rejections"] == 0


class TestMalformedFileRollback:
    def test_malformed_file_aborts_without_partial_publication(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        # Good file
        write_site_a_csv(data_dir / "a_site_A.csv", [sample_row("S0001")])
        # Malformed file (missing required column)
        bad = data_dir / "b_site_A.csv"
        bad.write_text(
            "subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            "SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,\n",
            encoding="utf-8",
        )
        db_path = tmp_path / "samples.db"

        with pytest.raises(Exception):
            run_pipeline(data_dir=data_dir, db_path=db_path)

        if db_path.exists():
            counts = db_counts(db_path)
            assert counts["samples"] == 0
            assert counts["rejections"] == 0


class TestRerunAndDedup:
    def test_rerun_does_not_duplicate_accepted_or_rejections(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        write_site_a_csv(data_dir / "batch_1_site_A.csv", [
            sample_row("S0001"),
            sample_row("S0001"),  # exact duplicate in same run
            sample_row("S0002", subject_id=""),  # invalid
        ])
        db_path = tmp_path / "samples.db"

        first = run_pipeline(data_dir=data_dir, db_path=db_path)
        second = run_pipeline(data_dir=data_dir, db_path=db_path)

        counts = db_counts(db_path)
        assert counts["samples"] == 1
        assert counts["rejections"] == 1
        assert second.accepted_inserted == 0
        assert second.rejections_inserted == 0
        assert second.skipped_existing >= 1

    def test_targeted_occurrence_dedup_keeps_distinct_raw_identity_same_line(self, tmp_path):
        # If the same source/line had a different raw identity, it's a different occurrence.
        # We simulate by changing row content at same file/line across runs.
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        db_path = tmp_path / "samples.db"

        write_site_a_csv(data_dir / "batch_1_site_A.csv", [sample_row("S0001", subject_id="")])
        run_pipeline(data_dir=data_dir, db_path=db_path)
        # Change the row content but keep same file name and line number; raw identity differs.
        write_site_a_csv(data_dir / "batch_1_site_A.csv", [sample_row("S0001", subject_id="", age="bad")])
        run_pipeline(data_dir=data_dir, db_path=db_path)

        counts = db_counts(db_path)
        assert counts["samples"] == 0
        assert counts["rejections"] == 2  # distinct raw identity => distinct occurrence

    def test_unchanged_rejection_occurrence_not_duplicated(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        db_path = tmp_path / "samples.db"
        write_site_a_csv(data_dir / "batch_1_site_A.csv", [sample_row("S0001", subject_id="")])

        run_pipeline(data_dir=data_dir, db_path=db_path)
        run_pipeline(data_dir=data_dir, db_path=db_path)

        counts = db_counts(db_path)
        assert counts["rejections"] == 1


class TestCorrectedRowsAndHistory:
    def test_corrected_previously_rejected_row_can_be_accepted_history_retained(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        db_path = tmp_path / "samples.db"

        # First run: invalid row (missing subject)
        write_site_a_csv(data_dir / "batch_1_site_A.csv", [sample_row("S0001", subject_id="")])
        run_pipeline(data_dir=data_dir, db_path=db_path)
        assert db_counts(db_path) == {"samples": 0, "rejections": 1}

        # Correct the row at same file/line.
        write_site_a_csv(data_dir / "batch_1_site_A.csv", [sample_row("S0001", subject_id="SUBJ-001")])
        run_pipeline(data_dir=data_dir, db_path=db_path)

        counts = db_counts(db_path)
        assert counts["samples"] == 1
        assert counts["rejections"] == 1  # history retained


class TestDeletedInputsAndAcceptedSkips:
    def test_deleted_input_files_do_not_remove_accepted_samples(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        db_path = tmp_path / "samples.db"

        write_site_a_csv(data_dir / "batch_1_site_A.csv", [sample_row("S0001")])
        run_pipeline(data_dir=data_dir, db_path=db_path)
        assert db_counts(db_path)["samples"] == 1

        # Delete input file and rerun with empty dir.
        (data_dir / "batch_1_site_A.csv").unlink()
        run_pipeline(data_dir=data_dir, db_path=db_path)

        counts = db_counts(db_path)
        assert counts["samples"] == 1
        assert counts["rejections"] == 0

    def test_existing_accepted_id_is_skipped_not_rejected(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        db_path = tmp_path / "samples.db"

        write_site_a_csv(data_dir / "batch_1_site_A.csv", [sample_row("S0001")])
        run_pipeline(data_dir=data_dir, db_path=db_path)

        # Reintroduce same ID with changed invalid values in a new file.
        write_site_a_csv(data_dir / "batch_2_site_A.csv", [sample_row("S0001", subject_id="", age="999")])
        result = run_pipeline(data_dir=data_dir, db_path=db_path)

        counts = db_counts(db_path)
        assert counts["samples"] == 1
        assert counts["rejections"] == 0
        assert result.skipped_existing >= 1


class TestDiagnosticsAndCounts:
    def test_cli_nonzero_sanitized_diagnostic_on_malformed_file(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        bad = data_dir / "bad_site_A.csv"
        bad.write_text(
            "subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            "SUBJ-SECRET,2026-03-14,09:30,50,A,45,M,yes,TOPSECRET\n",
            encoding="utf-8",
        )
        db_path = tmp_path / "samples.db"

        proc = subprocess.run(
            [sys.executable, "load_data.py", "--data-dir", str(data_dir), "--db-path", str(db_path)],
            cwd=Path.cwd(),
            capture_output=True,
            text=True,
        )

        assert proc.returncode != 0
        combined = (proc.stdout or "") + (proc.stderr or "")
        assert "bad_site_A.csv" in combined
        assert "SUBJ-SECRET" not in combined
        assert "TOPSECRET" not in combined
        # No raw traceback/SQL-looking parameter dump required; but must be diagnostic.
        assert "error" in combined.lower() or "malformed" in combined.lower()

    def test_console_reports_aggregate_counts_only(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        write_site_a_csv(data_dir / "batch_1_site_A.csv", [
            sample_row("S0001"),
            sample_row("S0002", subject_id=""),
        ])
        db_path = tmp_path / "samples.db"

        proc = subprocess.run(
            [sys.executable, "load_data.py", "--data-dir", str(data_dir), "--db-path", str(db_path)],
            cwd=Path.cwd(),
            capture_output=True,
            text=True,
        )

        assert proc.returncode == 0
        combined = (proc.stdout or "") + (proc.stderr or "")
        # aggregate counts present
        assert "accepted" in combined.lower()
        assert "rejected" in combined.lower()
        # no row contents / sensitive values
        assert "SUBJ-001" not in combined
        assert "S0001" not in combined


class TestSanitizedUnexpectedErrors:
    def test_cli_unexpected_error_is_generic_no_traceback_no_secrets(self, tmp_path):
        data_dir = tmp_path / "data"
        data_dir.mkdir()
        write_site_a_csv(data_dir / "batch_1_site_A.csv", [sample_row("S0001")])
        db_path = tmp_path / "samples.db"

        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import load_data,sys;"
                    "load_data.run_pipeline=lambda **k: (_ for _ in ()).throw("
                    "RuntimeError(\"boom SECRET=abc123 INSERT INTO samples VALUES('SUBJ-SECRET')\"));"
                    "sys.exit(load_data.main(['--data-dir', sys.argv[1], '--db-path', sys.argv[2]]))"
                ),
                str(data_dir),
                str(db_path),
            ],
            cwd=Path.cwd(),
            capture_output=True,
            text=True,
        )

        assert proc.returncode != 0
        combined = (proc.stdout or "") + (proc.stderr or "")
        assert "Pipeline error:" in combined
        assert "Traceback" not in combined
        assert "SECRET" not in combined
        assert "SUBJ-SECRET" not in combined
        assert "INSERT INTO" not in combined
        assert "boom" not in combined
