"""Write the two output CSVs from the database."""

from __future__ import annotations

import argparse
import csv
from pathlib import Path
from typing import Dict, Optional

from sqlalchemy import MetaData, Table, create_engine, select


CLEAN_COLUMNS = [
    "sample_id",
    "subject_id",
    "collection_date",
    "collection_time",
    "dose_mg",
    "cohort",
    "age",
    "sex",
    "response",
    "site",
    "site_notes",
]
REJECTION_COLUMNS = ["source_file", "row_number", "sample_id", "reason"]
DEFAULT_FETCH_SIZE = 1000


def write_outputs(
    *,
    db_path: Path | str = "samples.db",
    output_dir: Path | str = "output",
    fetch_size: int = DEFAULT_FETCH_SIZE,
) -> Dict[str, int]:
    db_path = Path(db_path)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    engine = create_engine(f"sqlite:///{db_path}")
    try:
        metadata = MetaData()
        samples = Table("samples", metadata, autoload_with=engine)
        rejections = Table("rejection_occurrences", metadata, autoload_with=engine)

        with engine.connect() as conn:
            clean_rows = _export_query(
                conn,
                select(*(samples.c[name] for name in CLEAN_COLUMNS)).order_by(samples.c.sample_id.asc()),
                output_dir / "clean_samples.csv",
                CLEAN_COLUMNS,
                fetch_size=fetch_size,
            )
            rejected_rows = _export_query(
                conn,
                select(
                    rejections.c.source_file,
                    rejections.c.row_number,
                    rejections.c.sample_id,
                    rejections.c.reason,
                ).order_by(
                    rejections.c.source_file.asc(),
                    rejections.c.row_number.asc(),
                    rejections.c.id.asc(),
                ),
                output_dir / "rejected_rows.csv",
                REJECTION_COLUMNS,
                fetch_size=fetch_size,
            )
        return {"clean_rows": clean_rows, "rejected_rows": rejected_rows}
    finally:
        engine.dispose()


def _export_query(conn, query, path: Path, columns: list[str], *, fetch_size: int) -> int:
    count = 0
    result = conn.execution_options(stream_results=True, yield_per=fetch_size).execute(query)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for partition in result.partitions(fetch_size):
            for row in partition:
                writer.writerow(_row_to_csv(columns, row))
                count += 1
    return count


def _row_to_csv(columns: list[str], row) -> Dict[str, object]:
    mapping = row._mapping
    out: Dict[str, object] = {}
    for name in columns:
        value = mapping[name]
        if value is None:
            out[name] = ""
        else:
            out[name] = value
    return out


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Export clean_samples.csv and rejected_rows.csv from SQLite.")
    parser.add_argument("--db-path", default="samples.db")
    parser.add_argument("--output-dir", default="output")
    parser.add_argument("--fetch-size", type=int, default=DEFAULT_FETCH_SIZE)
    args = parser.parse_args(argv)

    write_outputs(db_path=args.db_path, output_dir=args.output_dir, fetch_size=args.fetch_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
