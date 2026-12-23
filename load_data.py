"""Load CSV files from data/ into the SQLite database."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys
from typing import Iterable, Optional

from sqlalchemy import create_engine, text

from ingestion import MalformedFileError, discover_csv_files, iter_source_records
from staging import create_schema, stage_source_records


@dataclass
class PipelineResult:
    accepted_inserted: int
    rejections_inserted: int
    skipped_existing: int
    rejected_rows: int
    source_files: int


def run_pipeline(*, data_dir: Path | str, db_path: Path | str, batch_size: int = 1000) -> PipelineResult:
    data_path = Path(data_dir)
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        create_schema(engine)

        csv_files = discover_csv_files(data_path)
        with engine.begin() as conn:
            conn.execute(text("PRAGMA foreign_keys = ON"))

            def _records() -> Iterable[dict]:
                for csv_file in csv_files:
                    yield from iter_source_records(csv_file)

            stage_result = stage_source_records(conn, _records(), batch_size=batch_size)
            accepted_inserted = _publish_accepted(conn)
            rejections_inserted = _publish_rejections(conn)

        return PipelineResult(
            accepted_inserted=accepted_inserted,
            rejections_inserted=rejections_inserted,
            skipped_existing=stage_result.skipped_existing,
            rejected_rows=stage_result.rejected_rows,
            source_files=len(csv_files),
        )
    finally:
        engine.dispose()


def _publish_accepted(conn) -> int:
    result = conn.execute(text(
        """
        INSERT INTO samples (
            sample_id, subject_id, collection_date, collection_time, dose_mg,
            cohort, age, sex, response, site, site_notes
        )
        SELECT s.sample_id, s.subject_id, s.collection_date, s.collection_time, s.dose_mg,
               s.cohort, s.age, s.sex, s.response, s.site, s.site_notes
        FROM temp_staged_samples s
        WHERE NOT EXISTS (
            SELECT 1 FROM samples existing WHERE existing.sample_id = s.sample_id
        )
        """
    ))
    return int(result.rowcount or 0)


def _publish_rejections(conn) -> int:
    result = conn.execute(text(
        """
        INSERT INTO rejection_occurrences (source_file, row_number, sample_id, reason, raw_identity)
        SELECT r.source_file, r.row_number, r.sample_id, r.reason, r.raw_identity
        FROM temp_staged_rejections r
        WHERE NOT EXISTS (
            SELECT 1
            FROM rejection_occurrences existing
            WHERE existing.source_file = r.source_file
              AND existing.row_number = r.row_number
              AND existing.raw_identity = r.raw_identity
        )
        """
    ))
    return int(result.rowcount or 0)


def _sanitize_error(err: Exception) -> str:
    name = type(err).__name__
    if isinstance(err, MalformedFileError):
        safe_filename, safe_cause = _safe_malformed_parts(str(err))
        if safe_filename:
            return f"{name}: Malformed file '{safe_filename}': {safe_cause}"
        return f"{name}: malformed input file"
    return f"{name}: processing failed"


def _safe_malformed_parts(message: str) -> tuple[Optional[str], str]:
    prefix = "Malformed file '"
    sep = "': "
    if not message.startswith(prefix) or sep not in message:
        return None, "malformed input file"
    rest = message[len(prefix):]
    filename, cause = rest.split(sep, 1)
    filename = Path(filename).name
    if not filename or "/" in filename or "\\" in filename or not filename.endswith(".csv"):
        return None, "malformed input file"
    return filename, _safe_malformed_cause(cause)


def _safe_malformed_cause(cause: str) -> str:
    allowed_exact = {
        "cannot derive site marker from filename",
        "missing header row",
        "malformed header row",
        "duplicate header column",
        "invalid CSV row width",
    }
    if cause in allowed_exact:
        return cause
    if cause.startswith("missing required column(s): "):
        cols = cause[len("missing required column(s): "):]
        if cols and "\n" not in cols and "\r" not in cols:
            return "missing required column(s): " + cols
    if cause.startswith("invalid CSV ("):
        return "invalid CSV"
    if cause.startswith("undecodable input ("):
        return "undecodable input"
    return "malformed input file"


def _format_aggregate_counts(result: PipelineResult) -> str:
    return (
        "Pipeline complete. "
        f"source_files={result.source_files} "
        f"accepted_inserted={result.accepted_inserted} "
        f"rejections_inserted={result.rejections_inserted} "
        f"skipped_existing={result.skipped_existing} "
        f"rejected_rows={result.rejected_rows}"
    )


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Load and reconcile source CSV files into SQLite.")
    parser.add_argument("--data-dir", default="data")
    parser.add_argument("--db-path", default="samples.db")
    parser.add_argument("--batch-size", type=int, default=1000)
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir)
    db_path = Path(args.db_path)
    try:
        result = run_pipeline(data_dir=data_dir, db_path=db_path, batch_size=args.batch_size)
    except Exception as err:
        safe = _sanitize_error(err)
        print(f"Pipeline error: {safe}", file=sys.stderr)
        return 1

    print(_format_aggregate_counts(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
