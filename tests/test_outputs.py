from __future__ import annotations

import csv
import sqlite3
import subprocess
import sys
from pathlib import Path

from load_data import run_pipeline
from generate_outputs import write_outputs


def read_csv(path: Path):
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def read_bytes(path: Path) -> bytes:
    return path.read_bytes()


def db_counts(db_path: Path):
    con = sqlite3.connect(db_path)
    try:
        samples = con.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
        rejections = con.execute("SELECT COUNT(*) FROM rejection_occurrences").fetchone()[0]
        return {"samples": samples, "rejections": rejections}
    finally:
        con.close()


def write_csv(path: Path, fieldnames, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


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


SITE_A_FIELDS = [
    "sample_id", "subject_id", "collection_date", "collection_time",
    "dose_mg", "cohort", "age", "sex", "response", "site_notes",
]


def test_exports_from_database_only_with_required_schema(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    write_csv(data_dir / "batch_1_site_A.csv", SITE_A_FIELDS, [
        sample_row("S0002"),
        sample_row("S0001", subject_id=""),  # rejected
    ])
    db_path = tmp_path / "samples.db"
    out_dir = tmp_path / "output"

    run_pipeline(data_dir=data_dir, db_path=db_path)
    # Remove source data to prove exports do not reread CSVs.
    for p in data_dir.glob("*.csv"):
        p.unlink()

    result = write_outputs(db_path=db_path, output_dir=out_dir)

    clean = read_csv(out_dir / "clean_samples.csv")
    rejected = read_csv(out_dir / "rejected_rows.csv")

    assert [r["sample_id"] for r in clean] == ["S0002"]
    assert list(clean[0].keys()) == [
        "sample_id", "subject_id", "collection_date", "collection_time", "dose_mg",
        "cohort", "age", "sex", "response", "site", "site_notes",
    ]
    assert clean[0]["site"] == "A"

    assert list(rejected[0].keys()) == ["source_file", "row_number", "sample_id", "reason"]
    assert rejected[0]["source_file"] == "batch_1_site_A.csv"
    assert rejected[0]["row_number"] == "3"  # header is line 1, first data row line 2
    assert rejected[0]["sample_id"] == "S0001"
    assert "subject_id" in rejected[0]["reason"]
    assert result["clean_rows"] == 1
    assert result["rejected_rows"] == 1


def test_outputs_are_deterministic_bytes(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    # Intentionally unsorted input to ensure export sort/determinism comes from DB query.
    write_csv(data_dir / "batch_1_site_A.csv", SITE_A_FIELDS, [
        sample_row("S0003"),
        sample_row("S0001"),
        sample_row("S0002", subject_id=""),
    ])
    db_path = tmp_path / "samples.db"
    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"

    run_pipeline(data_dir=data_dir, db_path=db_path)
    write_outputs(db_path=db_path, output_dir=out1)
    write_outputs(db_path=db_path, output_dir=out2)

    assert read_bytes(out1 / "clean_samples.csv") == read_bytes(out2 / "clean_samples.csv")
    assert read_bytes(out1 / "rejected_rows.csv") == read_bytes(out2 / "rejected_rows.csv")


def test_grader_sequence_rerun_changed_source_missing_source_and_new_grading_csv(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    db_path = tmp_path / "samples.db"
    out_dir = tmp_path / "output"

    # Initial source: one valid, one invalid.
    write_csv(data_dir / "batch_1_site_A.csv", SITE_A_FIELDS, [
        sample_row("S0001"),
        sample_row("S0002", subject_id=""),
    ])

    run_pipeline(data_dir=data_dir, db_path=db_path)
    write_outputs(db_path=db_path, output_dir=out_dir)
    clean1 = read_csv(out_dir / "clean_samples.csv")
    rej1 = read_csv(out_dir / "rejected_rows.csv")
    clean_bytes_1 = read_bytes(out_dir / "clean_samples.csv")
    rej_bytes_1 = read_bytes(out_dir / "rejected_rows.csv")

    assert [r["sample_id"] for r in clean1] == ["S0001"]
    assert len(rej1) == 1
    assert rej1[0]["sample_id"] == "S0002"

    # Rerun pipeline+outputs: no duplicates, deterministic bytes.
    run_pipeline(data_dir=data_dir, db_path=db_path)
    write_outputs(db_path=db_path, output_dir=out_dir)
    assert db_counts(db_path) == {"samples": 1, "rejections": 1}
    assert read_bytes(out_dir / "clean_samples.csv") == clean_bytes_1
    assert read_bytes(out_dir / "rejected_rows.csv") == rej_bytes_1

    # Changed existing source: S0001 changes but already accepted must be skipped; S0002 corrected.
    write_csv(data_dir / "batch_1_site_A.csv", SITE_A_FIELDS, [
        sample_row("S0001", age="99"),  # changed existing accepted ID -> skip, no replace
        sample_row("S0002", subject_id="SUBJ-002"),  # corrected previously rejected row
    ])
    run_pipeline(data_dir=data_dir, db_path=db_path)
    write_outputs(db_path=db_path, output_dir=out_dir)
    clean2 = read_csv(out_dir / "clean_samples.csv")
    rej2 = read_csv(out_dir / "rejected_rows.csv")
    assert [r["sample_id"] for r in clean2] == ["S0001", "S0002"]
    # Existing accepted S0001 must remain original values.
    s0001 = [r for r in clean2 if r["sample_id"] == "S0001"][0]
    assert s0001["age"] == "45"
    # Historical rejection remains; corrected row is now accepted.
    assert any(r["sample_id"] == "S0002" for r in rej2)
    assert db_counts(db_path)["samples"] == 2

    # Missing source files: delete original source; accepted samples remain.
    (data_dir / "batch_1_site_A.csv").unlink()
    run_pipeline(data_dir=data_dir, db_path=db_path)
    write_outputs(db_path=db_path, output_dir=out_dir)
    clean3 = read_csv(out_dir / "clean_samples.csv")
    assert [r["sample_id"] for r in clean3] == ["S0001", "S0002"]
    assert db_counts(db_path)["samples"] == 2

    # New grading CSV with one valid and one invalid row.
    write_csv(data_dir / "batch_9_site_A.csv", SITE_A_FIELDS, [
        sample_row("S0003"),
        sample_row("S0004", dose_mg="999"),  # invalid dose/cohort
    ])
    run_pipeline(data_dir=data_dir, db_path=db_path)
    write_outputs(db_path=db_path, output_dir=out_dir)
    clean4 = read_csv(out_dir / "clean_samples.csv")
    rej4 = read_csv(out_dir / "rejected_rows.csv")

    assert [r["sample_id"] for r in clean4] == ["S0001", "S0002", "S0003"]
    assert any(r["source_file"] == "batch_9_site_A.csv" and r["sample_id"] == "S0004" for r in rej4)
    # Previously accepted samples still present; no duplicate S0001/S0002.
    assert len([r for r in clean4 if r["sample_id"] in {"S0001", "S0002"}]) == 2
    assert db_counts(db_path)["samples"] == 3


def test_cli_writes_outputs_from_db(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    write_csv(data_dir / "batch_1_site_A.csv", SITE_A_FIELDS, [sample_row("S0001")])
    db_path = tmp_path / "samples.db"
    out_dir = tmp_path / "output"

    run_pipeline(data_dir=data_dir, db_path=db_path)
    # no source files needed for outputs
    for p in data_dir.glob("*.csv"):
        p.unlink()

    proc = subprocess.run(
        [sys.executable, "generate_outputs.py", "--db-path", str(db_path), "--output-dir", str(out_dir)],
        cwd=Path.cwd(),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (out_dir / "clean_samples.csv").exists()
    assert (out_dir / "rejected_rows.csv").exists()
    clean = read_csv(out_dir / "clean_samples.csv")
    assert [r["sample_id"] for r in clean] == ["S0001"]


def test_clean_export_round_trips_site_notes_with_bare_carriage_return(tmp_path):
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    write_csv(data_dir / "batch_1_site_A.csv", SITE_A_FIELDS, [
        sample_row("S0001", site_notes="hello\rcarriage"),
    ])
    db_path = tmp_path / "samples.db"
    out_dir = tmp_path / "output"

    run_pipeline(data_dir=data_dir, db_path=db_path)
    write_outputs(db_path=db_path, output_dir=out_dir)

    with (out_dir / "clean_samples.csv").open("r", newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))

    assert len(rows) == 2  # header + one data record
    assert rows[1][0] == "S0001"
    assert rows[1][10] == "hello\rcarriage"
