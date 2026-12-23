from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import create_engine, event, insert, select, text

from ingestion import iter_source_records
from staging import (
    RejectionOccurrence,
    Sample,
    create_schema,
    stage_source_records,
)


def make_engine():
    engine = create_engine("sqlite:///:memory:")
    create_schema(engine)
    return engine


def sample_record(**overrides):
    # Source-shape row for site A
    base = {
        "sample_id": "S0001",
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
    base.update(overrides)
    return base


def source_record(row=None, *, source_file="batch_1_site_A.csv", row_number=2, site="A", headers=None):
    row = sample_record() if row is None else row
    headers = headers or list(row.keys())
    clean_row = {h: ("" if row.get(h) is None else str(row.get(h))) for h in headers}
    return {
        "source_file": source_file,
        "row_number": row_number,
        "raw_sample_id": str(row.get(headers[0], "")),
        "site": site,
        "headers": list(headers),
        "raw_row": clean_row,
        "raw_identity": tuple(clean_row[h] for h in headers),
    }


def fetch_all(conn, table):
    return conn.execute(select(table)).mappings().all()


class TestSchema:
    def test_create_schema_creates_samples_and_rejections(self):
        engine = make_engine()
        with engine.connect() as conn:
            tables = conn.execute(
                text("SELECT name FROM sqlite_master WHERE type='table'")
            ).scalars().all()
        assert "samples" in tables
        assert "rejection_occurrences" in tables


class TestAcceptedIdSkip:
    def test_skips_already_accepted_normalized_id_before_validation(self):
        engine = make_engine()
        with engine.begin() as conn:
            conn.execute(
                insert(Sample),
                [{
                    "sample_id": "S0001",
                    "subject_id": "SUBJ-001",
                    "collection_date": "2026-03-14",
                    "collection_time": "09:30",
                    "dose_mg": 50,
                    "cohort": "A",
                    "age": 45,
                    "sex": "M",
                    "response": "yes",
                    "site": "A",
                    "site_notes": "",
                }],
            )

        # Incoming has same normalized ID but invalid/changed values; should be skipped, no rejection.
        incoming = source_record(sample_record(subject_id="", dose_mg="999", age="15"))
        with engine.begin() as conn:
            result = stage_source_records(conn, [incoming], batch_size=1000)

        assert result.accepted_candidates == 0
        assert result.rejected_rows == 0
        assert result.skipped_existing == 1

        with engine.connect() as conn:
            staged = conn.execute(text("SELECT * FROM temp_staged_samples")).mappings().all()
            rejs = conn.execute(text("SELECT * FROM temp_staged_rejections")).mappings().all()
        assert staged == []
        assert rejs == []


class TestInvalidRows:
    def test_invalid_row_is_aggregated_and_staged(self):
        engine = make_engine()
        bad = source_record(sample_record(subject_id="", collection_date="bad-date", age="15"))
        with engine.begin() as conn:
            result = stage_source_records(conn, [bad], batch_size=1000)

        assert result.accepted_candidates == 0
        assert result.rejected_rows == 1
        with engine.connect() as conn:
            rejs = conn.execute(text("SELECT * FROM temp_staged_rejections")).mappings().all()
        assert len(rejs) == 1
        reason = rejs[0]["reason"]
        assert "subject_id" in reason
        assert "collection_date" in reason
        assert "age" in reason


class TestExactCopies:
    def test_exact_copies_collapse_to_one_accepted_no_rejection(self):
        engine = make_engine()
        row = sample_record()
        records = [
            source_record(row, row_number=2),
            source_record(row, row_number=3),
        ]
        with engine.begin() as conn:
            result = stage_source_records(conn, records, batch_size=1000)

        assert result.accepted_candidates == 1
        assert result.rejected_rows == 0
        with engine.connect() as conn:
            staged = conn.execute(text("SELECT * FROM temp_staged_samples")).mappings().all()
            rejs = conn.execute(text("SELECT * FROM temp_staged_rejections")).mappings().all()
        assert len(staged) == 1
        assert staged[0]["sample_id"] == "S0001"
        assert rejs == []


class TestConflicts:
    def test_conflicting_valid_rows_reject_every_occurrence(self):
        engine = make_engine()
        records = [
            source_record(sample_record(collection_time="09:30"), row_number=2),
            source_record(sample_record(collection_time="10:30"), row_number=3),
        ]
        with engine.begin() as conn:
            result = stage_source_records(conn, records, batch_size=1000)

        assert result.accepted_candidates == 0
        assert result.rejected_rows == 2
        with engine.connect() as conn:
            staged = conn.execute(text("SELECT * FROM temp_staged_samples")).mappings().all()
            rejs = conn.execute(text("SELECT * FROM temp_staged_rejections")).mappings().all()
        assert staged == []
        assert len(rejs) == 2
        assert all("conflict" in r["reason"].lower() for r in rejs)

    def test_mixed_conflict_rejects_every_occurrence_even_exact_copies(self):
        engine = make_engine()
        # Two exact copies and one conflicting value for same sample_id => reject all 3
        records = [
            source_record(sample_record(collection_time="09:30"), row_number=2),
            source_record(sample_record(collection_time="09:30"), row_number=3),
            source_record(sample_record(collection_time="10:30"), row_number=4),
        ]
        with engine.begin() as conn:
            result = stage_source_records(conn, records, batch_size=1000)

        assert result.accepted_candidates == 0
        assert result.rejected_rows == 3
        with engine.connect() as conn:
            staged = conn.execute(text("SELECT * FROM temp_staged_samples")).mappings().all()
            rejs = conn.execute(text("SELECT * FROM temp_staged_rejections")).mappings().all()
        assert staged == []
        assert len(rejs) == 3


class TestBatching:
    def test_batches_insert_in_chunks_of_1000(self):
        engine = make_engine()
        records = []
        for i in range(1005):
            sid = f"S{i:04d}"
            records.append(
                source_record(
                    sample_record(sample_id=sid, subject_id="SUBJ-001"),
                    row_number=i + 2,
                )
            )
        with engine.begin() as conn:
            result = stage_source_records(conn, records, batch_size=1000)

        assert result.accepted_candidates == 1005
        assert result.rejected_rows == 0
        with engine.connect() as conn:
            count = conn.execute(text("SELECT COUNT(*) FROM temp_staged_samples")).scalar()
        assert count == 1005


class TestRealInputSmoke:
    def test_stage_real_data_counts_only(self):
        engine = make_engine()
        # These counts describe only the original batches, not later grading files.
        data_dir = Path(__file__).resolve().parents[1] / "data"
        original_batches = (
            "batch_1_site_A.csv",
            "batch_2_site_B.csv",
            "batch_3_site_C.csv",
        )
        all_records = []
        for filename in original_batches:
            all_records.extend(iter_source_records(data_dir / filename))

        with engine.begin() as conn:
            result = stage_source_records(conn, all_records, batch_size=1000)

        # 117 physical rows total.
        # Invalid rows (8): S0003,S0007,S0015,S0020,S0025,S0085,S0095,S0105.
        # Exact duplicate valid copies collapse (S0001 x2, S0010 x2) => 1 accepted each, no rejection.
        # Conflicting valid ID rejects every occurrence (S0055 x2).
        assert len(all_records) == 117
        assert result.skipped_existing == 0
        assert result.rejected_rows == 10
        assert result.accepted_candidates == 105
import json

from sqlalchemy import event, insert


class TestOrmModels:
    def test_models_are_mapped_orm_classes(self):
        assert isinstance(Sample, type)
        assert isinstance(RejectionOccurrence, type)
        assert hasattr(Sample, "__mapper__")
        assert hasattr(RejectionOccurrence, "__mapper__")
        assert Sample.__tablename__ == "samples"
        assert RejectionOccurrence.__tablename__ == "rejection_occurrences"


class TestBatchedExistingIdLookup:
    def test_existing_id_lookup_is_batched_not_per_row(self):
        engine = make_engine()
        with engine.begin() as conn:
            rows = []
            for i in range(1, 11):
                sid = f"S{i:04d}"
                rows.append({
                    "sample_id": sid,
                    "subject_id": "SUBJ-001",
                    "collection_date": "2026-03-14",
                    "collection_time": "09:30",
                    "dose_mg": 50,
                    "cohort": "A",
                    "age": 45,
                    "sex": "M",
                    "response": "yes",
                    "site": "A",
                    "site_notes": "",
                })
            conn.execute(insert(Sample), rows)

        records = [
            source_record(sample_record(sample_id=f"S{i:04d}"), row_number=i + 1)
            for i in range(1, 11)
        ]
        statements = []

        def before_cursor_execute(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement)

        event.listen(engine, "before_cursor_execute", before_cursor_execute)
        try:
            with engine.begin() as conn:
                result = stage_source_records(conn, records, batch_size=1000)
        finally:
            event.remove(engine, "before_cursor_execute", before_cursor_execute)

        assert result.skipped_existing == 10
        assert result.accepted_candidates == 0
        assert result.rejected_rows == 0
        sample_selects = [
            s for s in statements
            if "select" in s.lower() and "samples" in s.lower() and "temp_" not in s.lower()
        ]
        assert len(sample_selects) <= 1


class TestRawIdentitySerialization:
    def test_raw_identity_serialization_is_collision_free_json(self):
        engine = make_engine()
        row1 = sample_record(sample_id="S0001")
        row2 = sample_record(sample_id="S0002")
        headers = list(row1.keys())
        r1 = source_record(row1, row_number=2, headers=headers)
        r1["raw_identity"] = ("a\x1fb", "c")
        r2 = source_record(row2, row_number=3, headers=headers)
        r2["raw_identity"] = ("a", "b\x1fc")

        with engine.begin() as conn:
            result = stage_source_records(conn, [r1, r2], batch_size=1000)

        assert result.accepted_candidates == 2
        with engine.connect() as conn:
            rows = conn.execute(
                text("SELECT sample_id, raw_identity FROM temp_incoming ORDER BY row_number")
            ).mappings().all()
        assert rows[0]["raw_identity"] != rows[1]["raw_identity"]
        assert json.loads(rows[0]["raw_identity"]) == ["a\x1fb", "c"]
        assert json.loads(rows[1]["raw_identity"]) == ["a", "b\x1fc"]


class TestOutOfRangeIntegers:
    def test_out_of_sqlite_integer_range_dose_is_rejected_not_overflow(self):
        engine = make_engine()
        rec = source_record(sample_record(dose_mg=str(2**63)), row_number=2)
        with engine.begin() as conn:
            result = stage_source_records(conn, [rec], batch_size=1000)
        assert result.accepted_candidates == 0
        assert result.rejected_rows == 1
        with engine.connect() as conn:
            rejs = conn.execute(text("SELECT reason FROM temp_staged_rejections")).mappings().all()
        assert len(rejs) == 1
        assert "dose" in rejs[0]["reason"].lower()

    def test_out_of_sqlite_integer_range_age_is_rejected_not_overflow(self):
        engine = make_engine()
        rec = source_record(sample_record(age=str(2**63)), row_number=2)
        with engine.begin() as conn:
            result = stage_source_records(conn, [rec], batch_size=1000)
        assert result.accepted_candidates == 0
        assert result.rejected_rows == 1
        with engine.connect() as conn:
            rejs = conn.execute(text("SELECT reason FROM temp_staged_rejections")).mappings().all()
        assert len(rejs) == 1
        assert "age" in rejs[0]["reason"].lower()
