"""Streaming CSV ingestion/adapters for site A/B/C source files.

No full-file loads. Emits per-row source metadata needed downstream.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence


SITE_A_HEADERS = (
    "sample_id",
    "subject_id",
    "collection_date",
    "collection_time",
    "dose_mg",
    "cohort",
    "age",
    "sex",
    "response",
    "site_notes",
)

SITE_B_HEADERS = (
    "SampleID",
    "Patient",
    "Date Collected",
    "Time",
    "Dose",
    "Cohort",
    "Age",
    "Sex",
    "Response",
    "Notes",
)

SITE_C_HEADERS = SITE_A_HEADERS

EXPECTED_HEADERS = {
    "A": SITE_A_HEADERS,
    "B": SITE_B_HEADERS,
    "C": SITE_C_HEADERS,
}

OPTIONAL_HEADERS = {
    "A": {"site_notes"},
    "B": {"Notes"},
    "C": {"site_notes"},
}

RAW_ID_COLUMN = {
    "A": "sample_id",
    "B": "SampleID",
    "C": "sample_id",
}

_SITE_MARKER_RE = re.compile(r"(?i)(?:^|[^A-Z0-9])site[_-]?([ABC])(?:[^A-Z0-9]|$)")


class MalformedFileError(ValueError):
    """Raised when a source file is malformed and the run must abort."""


def discover_csv_files(data_dir: Path | str) -> List[Path]:
    root = Path(data_dir)
    if not root.exists():
        return []
    return sorted((p for p in root.iterdir() if p.is_file() and p.suffix.lower() == ".csv"), key=lambda p: p.name)


def derive_site_from_filename(filename: str) -> str:
    name = Path(filename).name
    match = _SITE_MARKER_RE.search(name)
    if not match:
        raise MalformedFileError(f"Malformed file '{name}': cannot derive site marker from filename")
    return match.group(1).upper()


def iter_source_records(path: Path | str) -> Iterator[Dict[str, Any]]:
    file_path = Path(path)
    source_file = file_path.name
    site = derive_site_from_filename(source_file)
    expected = EXPECTED_HEADERS[site]
    id_column = RAW_ID_COLUMN[site]
    optional = OPTIONAL_HEADERS[site]

    try:
        with file_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle, strict=True)
            try:
                header_row = next(reader)
            except StopIteration:
                raise MalformedFileError(f"Malformed file '{source_file}': missing header row")
            except csv.Error as exc:
                raise MalformedFileError(f"Malformed file '{source_file}': invalid CSV ({exc})") from exc

            headers = _validate_headers(header_row, expected, optional, source_file)
            next_row_number = reader.line_num + 1

            while True:
                row_number = next_row_number
                try:
                    row = next(reader)
                except StopIteration:
                    break
                except csv.Error as exc:
                    raise MalformedFileError(f"Malformed file '{source_file}': invalid CSV ({exc})") from exc
                next_row_number = reader.line_num + 1

                if _is_blank_row(row):
                    continue

                _validate_row_width(row, headers, source_file)
                raw_row = {header: value for header, value in zip(headers, row)}
                yield _build_record(
                    source_file=source_file,
                    row_number=row_number,
                    raw_sample_id=_raw_sample_id(raw_row, id_column),
                    site=site,
                    headers=headers,
                    raw_row=raw_row,
                )
    except UnicodeDecodeError as exc:
        raise MalformedFileError(f"Malformed file '{source_file}': undecodable input ({exc.reason})") from exc


def _validate_headers(
    fieldnames: Optional[Sequence[str]],
    expected: Sequence[str],
    optional: set[str],
    source_file: str,
) -> List[str]:
    if fieldnames is None:
        raise MalformedFileError(f"Malformed file '{source_file}': missing header row")
    if any(h is None for h in fieldnames):
        raise MalformedFileError(f"Malformed file '{source_file}': malformed header row")
    headers = [str(h) for h in fieldnames]
    if len(set(headers)) != len(headers):
        raise MalformedFileError(f"Malformed file '{source_file}': duplicate header column")
    missing = [col for col in expected if col not in headers and col not in optional]
    if missing:
        raise MalformedFileError(
            f"Malformed file '{source_file}': missing required column(s): {', '.join(missing)}"
        )
    return headers


def _validate_row_width(row: Sequence[Any], headers: Sequence[str], source_file: str) -> None:
    if len(row) != len(headers):
        raise MalformedFileError(f"Malformed file '{source_file}': invalid CSV row width")


def _is_blank_row(row: Sequence[Any]) -> bool:
    return len(row) == 0


def _raw_sample_id(raw_row: Dict[str, Any], id_column: str) -> str:
    value = raw_row.get(id_column)
    if value is None:
        return ""
    return str(value)


def _build_record(
    *,
    source_file: str,
    row_number: int,
    raw_sample_id: str,
    site: str,
    headers: Sequence[str],
    raw_row: Dict[str, Any],
) -> Dict[str, Any]:
    clean_row = {h: ("" if raw_row.get(h) is None else str(raw_row.get(h))) for h in headers}
    return {
        "source_file": source_file,
        "row_number": row_number,
        "raw_sample_id": raw_sample_id,
        "site": site,
        "headers": list(headers),
        "raw_row": clean_row,
        "raw_identity": tuple(clean_row[h] for h in headers),
    }
