"""T4 staging: normalized records -> SQLite TEMP staging tables.

No transaction/CLI ownership (T5). Uses SQLAlchemy ORM mapped classes.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any, Dict, Iterable, List, Sequence

from sqlalchemy import Integer, String, Text, func, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from normalization import normalize_row
from validation import validate_normalized_record


SQLITE_INT_MIN = -(2**63)
SQLITE_INT_MAX = 2**63 - 1
SQLITE_IN_CHUNK = 900


class Base(DeclarativeBase):
    pass


class Sample(Base):
    __tablename__ = "samples"

    sample_id: Mapped[str] = mapped_column(String, primary_key=True)
    subject_id: Mapped[str] = mapped_column(String, nullable=False)
    collection_date: Mapped[str] = mapped_column(String, nullable=False)
    collection_time: Mapped[str] = mapped_column(String, nullable=False)
    dose_mg: Mapped[int] = mapped_column(Integer, nullable=False)
    cohort: Mapped[str] = mapped_column(String, nullable=False)
    age: Mapped[int] = mapped_column(Integer, nullable=False)
    sex: Mapped[str] = mapped_column(String, nullable=False)
    response: Mapped[str] = mapped_column(String, nullable=False)
    site: Mapped[str] = mapped_column(String, nullable=False)
    site_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")


class RejectionOccurrence(Base):
    __tablename__ = "rejection_occurrences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_file: Mapped[str] = mapped_column(String, nullable=False)
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    sample_id: Mapped[str] = mapped_column(String, nullable=False, default="")
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    raw_identity: Mapped[str] = mapped_column(Text, nullable=False)


metadata = Base.metadata

TEMP_STAGED_SAMPLES = "temp_staged_samples"
TEMP_STAGED_REJECTIONS = "temp_staged_rejections"
TEMP_INCOMING = "temp_incoming"


@dataclass
class StageResult:
    accepted_candidates: int
    rejected_rows: int
    skipped_existing: int


def create_schema(engine) -> None:
    metadata.create_all(engine)


def stage_source_records(conn: Connection, records: Iterable[Dict[str, Any]], *, batch_size: int = 1000) -> StageResult:
    _create_temp_tables(conn)
    skipped_existing = _load_incoming(conn, records, batch_size=batch_size)
    _reject_invalid_incoming(conn)
    _reject_conflicting_groups(conn)
    accepted_candidates = _stage_accepted(conn)
    rejected_rows = _count_temp(conn, TEMP_STAGED_REJECTIONS)
    return StageResult(
        accepted_candidates=accepted_candidates,
        rejected_rows=rejected_rows,
        skipped_existing=skipped_existing,
    )


def _create_temp_tables(conn: Connection) -> None:
    conn.execute(text(f"DROP TABLE IF EXISTS {TEMP_INCOMING}"))
    conn.execute(text(f"DROP TABLE IF EXISTS {TEMP_STAGED_SAMPLES}"))
    conn.execute(text(f"DROP TABLE IF EXISTS {TEMP_STAGED_REJECTIONS}"))
    conn.execute(text(
        f"""
        CREATE TEMP TABLE {TEMP_INCOMING} (
            source_file TEXT NOT NULL,
            row_number INTEGER NOT NULL,
            raw_sample_id TEXT NOT NULL,
            raw_identity TEXT NOT NULL,
            normalized_sample_id TEXT NOT NULL,
            normalized_payload TEXT NOT NULL,
            sample_id TEXT,
            subject_id TEXT,
            collection_date TEXT,
            collection_time TEXT,
            dose_mg INTEGER,
            cohort TEXT,
            age INTEGER,
            sex TEXT,
            response TEXT,
            site TEXT,
            site_notes TEXT,
            is_valid INTEGER NOT NULL,
            validation_reason TEXT NOT NULL
        )
        """
    ))
    conn.execute(text(
        f"CREATE INDEX tmp_incoming_sid_valid ON {TEMP_INCOMING} (normalized_sample_id, is_valid)"
    ))
    conn.execute(text(
        f"CREATE INDEX tmp_incoming_sid_payload ON {TEMP_INCOMING} (normalized_sample_id, normalized_payload)"
    ))
    conn.execute(text(
        f"""
        CREATE TEMP TABLE {TEMP_STAGED_SAMPLES} (
            sample_id TEXT NOT NULL,
            subject_id TEXT NOT NULL,
            collection_date TEXT NOT NULL,
            collection_time TEXT NOT NULL,
            dose_mg INTEGER NOT NULL,
            cohort TEXT NOT NULL,
            age INTEGER NOT NULL,
            sex TEXT NOT NULL,
            response TEXT NOT NULL,
            site TEXT NOT NULL,
            site_notes TEXT NOT NULL
        )
        """
    ))
    conn.execute(text(
        f"""
        CREATE TEMP TABLE {TEMP_STAGED_REJECTIONS} (
            source_file TEXT NOT NULL,
            row_number INTEGER NOT NULL,
            sample_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            raw_identity TEXT NOT NULL
        )
        """
    ))


def _load_incoming(conn: Connection, records: Iterable[Dict[str, Any]], *, batch_size: int) -> int:
    skipped_existing = 0
    batch: List[Dict[str, Any]] = []
    pending: List[Dict[str, Any]] = []

    def flush_pending() -> None:
        nonlocal skipped_existing
        if not pending:
            return
        existing_ids = _existing_accepted_ids(conn, [p["normalized_sample_id"] for p in pending])
        for item in pending:
            normalized = item["normalized"]
            normalized_sample_id = item["normalized_sample_id"]
            if normalized_sample_id and normalized_sample_id in existing_ids:
                skipped_existing += 1
                continue
            errors = validate_normalized_record(normalized)
            errors = _apply_integer_range_errors(normalized, errors)
            batch.append(_incoming_row(item["record"], normalized, errors))
            if len(batch) >= batch_size:
                _insert_batch(conn, TEMP_INCOMING, batch)
                batch.clear()
        pending.clear()

    for record in records:
        normalized = normalize_row(record["raw_row"], record["site"])
        normalized_sample_id = normalized.get("sample_id", "")
        pending.append(
            {
                "record": record,
                "normalized": normalized,
                "normalized_sample_id": normalized_sample_id,
            }
        )
        if len(pending) >= batch_size:
            flush_pending()

    flush_pending()
    if batch:
        _insert_batch(conn, TEMP_INCOMING, batch)
    return skipped_existing


def _existing_accepted_ids(conn: Connection, sample_ids: Sequence[str]) -> set[str]:
    ids = [sid for sid in sample_ids if sid]
    if not ids:
        return set()
    existing: set[str] = set()
    for i in range(0, len(ids), SQLITE_IN_CHUNK):
        chunk = ids[i : i + SQLITE_IN_CHUNK]
        rows = conn.execute(select(Sample.sample_id).where(Sample.sample_id.in_(chunk))).scalars().all()
        existing.update(rows)
    return existing


def _apply_integer_range_errors(normalized: Dict[str, Any], errors: Sequence[str]) -> List[str]:
    result = list(errors)
    for field in ("dose_mg", "age"):
        value = normalized.get(field)
        if isinstance(value, int) and not isinstance(value, bool) and not (SQLITE_INT_MIN <= value <= SQLITE_INT_MAX):
            msg = f"invalid {field}: integer out of supported range"
            if msg not in result:
                result.append(msg)
    return result


def _incoming_row(record: Dict[str, Any], normalized: Dict[str, Any], errors: Sequence[str]) -> Dict[str, Any]:
    payload = _normalized_payload(normalized)
    is_valid = 1 if not errors else 0
    reason = "; ".join(errors) if errors else ""
    return {
        "source_file": record["source_file"],
        "row_number": record["row_number"],
        "raw_sample_id": record.get("raw_sample_id", ""),
        "raw_identity": _raw_identity_text(record),
        "normalized_sample_id": normalized.get("sample_id", ""),
        "normalized_payload": payload,
        "sample_id": normalized.get("sample_id"),
        "subject_id": normalized.get("subject_id"),
        "collection_date": normalized.get("collection_date"),
        "collection_time": normalized.get("collection_time"),
        "dose_mg": _safe_int_for_db(normalized.get("dose_mg")),
        "cohort": normalized.get("cohort"),
        "age": _safe_int_for_db(normalized.get("age")),
        "sex": normalized.get("sex"),
        "response": normalized.get("response"),
        "site": normalized.get("site"),
        "site_notes": normalized.get("site_notes", ""),
        "is_valid": is_valid,
        "validation_reason": reason,
    }


def _safe_int_for_db(value: Any) -> Any:
    if isinstance(value, int) and not isinstance(value, bool) and SQLITE_INT_MIN <= value <= SQLITE_INT_MAX:
        return value
    return None


def _normalized_payload(normalized: Dict[str, Any]) -> str:
    keys = [
        "sample_id", "subject_id", "collection_date", "collection_time", "dose_mg",
        "cohort", "age", "sex", "response", "site", "site_notes",
    ]
    return "\x1f".join(str(normalized.get(k, "")) for k in keys)


def _raw_identity_text(record: Dict[str, Any]) -> str:
    identity = record.get("raw_identity")
    if isinstance(identity, tuple):
        return json.dumps(list(identity), ensure_ascii=False)
    if isinstance(identity, list):
        return json.dumps(identity, ensure_ascii=False)
    return json.dumps(identity, ensure_ascii=False)


def _insert_batch(conn: Connection, table_name: str, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    conn.execute(text(_insert_sql(table_name, rows[0].keys())), rows)


def _insert_sql(table_name: str, columns: Iterable[str]) -> str:
    cols = list(columns)
    col_sql = ", ".join(cols)
    val_sql = ", ".join(f":{c}" for c in cols)
    return f"INSERT INTO {table_name} ({col_sql}) VALUES ({val_sql})"


def _reject_invalid_incoming(conn: Connection) -> None:
    conn.execute(text(
        f"""
        INSERT INTO {TEMP_STAGED_REJECTIONS} (source_file, row_number, sample_id, reason, raw_identity)
        SELECT source_file, row_number, raw_sample_id, validation_reason, raw_identity
        FROM {TEMP_INCOMING}
        WHERE is_valid = 0
        """
    ))


def _reject_conflicting_groups(conn: Connection) -> None:
    conn.execute(text(
        f"""
        INSERT INTO {TEMP_STAGED_REJECTIONS} (source_file, row_number, sample_id, reason, raw_identity)
        SELECT i.source_file, i.row_number, i.raw_sample_id,
               'conflicting valid rows for sample_id ' || i.normalized_sample_id,
               i.raw_identity
        FROM {TEMP_INCOMING} i
        WHERE i.is_valid = 1
          AND i.normalized_sample_id IN (
              SELECT normalized_sample_id
              FROM {TEMP_INCOMING}
              WHERE is_valid = 1
              GROUP BY normalized_sample_id
              HAVING COUNT(DISTINCT normalized_payload) > 1
          )
        """
    ))


def _stage_accepted(conn: Connection) -> int:
    conn.execute(text(
        f"""
        INSERT INTO {TEMP_STAGED_SAMPLES} (
            sample_id, subject_id, collection_date, collection_time, dose_mg,
            cohort, age, sex, response, site, site_notes
        )
        SELECT i.sample_id, i.subject_id, i.collection_date, i.collection_time, i.dose_mg,
               i.cohort, i.age, i.sex, i.response, i.site, i.site_notes
        FROM {TEMP_INCOMING} i
        WHERE i.is_valid = 1
          AND i.normalized_sample_id IN (
              SELECT normalized_sample_id
              FROM {TEMP_INCOMING}
              WHERE is_valid = 1
              GROUP BY normalized_sample_id
              HAVING COUNT(DISTINCT normalized_payload) = 1
          )
        GROUP BY i.normalized_sample_id
        """
    ))
    return _count_temp(conn, TEMP_STAGED_SAMPLES)


def _count_temp(conn: Connection, table_name: str) -> int:
    value = conn.execute(text(f"SELECT COUNT(*) FROM {table_name}")).scalar()
    return int(value or 0)
