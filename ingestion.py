"""Streaming CSV ingestion/adapters for site source files.

No full-file loads. Emits per-row source metadata needed downstream.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence


REQUIRED_HEADERS = (
    "sample_id",
    "subject_id",
    "collection_date",
    "collection_time",
    "dose_mg",
    "cohort",
    "age",
    "sex",
    "response",
)
HEADER_ALIASES = {
    "sampleid": "sample_id",
    "subjectid": "subject_id",
    "patient": "subject_id",
    "collectiondate": "collection_date",
    "datecollected": "collection_date",
    "collectiontime": "collection_time",
    "time": "collection_time",
    "dosemg": "dose_mg",
    "dose": "dose_mg",
    "cohort": "cohort",
    "age": "age",
    "sex": "sex",
    "response": "response",
    "sitenotes": "site_notes",
    "notes": "site_notes",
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

    try:
        with file_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle, strict=True)
            try:
                header_row = next(reader)
            except StopIteration:
                raise MalformedFileError(f"Malformed file '{source_file}': missing header row")
            except csv.Error as exc:
                raise MalformedFileError(f"Malformed file '{source_file}': invalid CSV ({exc})") from exc

            headers = _resolve_headers(header_row, source_file)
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

                if len(row) == 0:
                    continue
                if len(row) != len(headers):
                    raise MalformedFileError(f"Malformed file '{source_file}': invalid CSV row width")

                raw_row = dict(zip(headers, row))
                yield {
                    "source_file": source_file,
                    "row_number": row_number,
                    "raw_sample_id": "" if raw_row.get("sample_id") is None else str(raw_row.get("sample_id")),
                    "site": site,
                    "headers": headers,
                    "raw_row": raw_row,
                    "raw_identity": tuple(row),
                }
    except UnicodeDecodeError as exc:
        raise MalformedFileError(f"Malformed file '{source_file}': undecodable input ({exc.reason})") from exc


def _resolve_headers(fieldnames: Optional[Sequence[str]], source_file: str) -> List[str]:
    if fieldnames is None:
        raise MalformedFileError(f"Malformed file '{source_file}': missing header row")
    if any(h is None for h in fieldnames):
        raise MalformedFileError(f"Malformed file '{source_file}': malformed header row")

    resolved: List[str] = []
    seen: set[str] = set()
    for raw in fieldnames:
        header = str(raw)
        key = header.strip().casefold().replace(" ", "").replace("_", "")
        canonical = HEADER_ALIASES.get(key, header)
        if canonical in seen:
            raise MalformedFileError(f"Malformed file '{source_file}': duplicate header column")
        seen.add(canonical)
        resolved.append(canonical)

    missing = [col for col in REQUIRED_HEADERS if col not in seen]
    if missing:
        raise MalformedFileError(
            f"Malformed file '{source_file}': missing required column(s): {', '.join(missing)}"
        )
    return resolved
