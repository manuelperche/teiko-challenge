"""Pure normalization for site A/B/C CSV rows.

No file I/O. Retains invalid/unparseable fields for later aggregate validation.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict


CANONICAL_FIELDS = (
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
)

_SITE_B_COLUMN_MAP = {
    "SampleID": "sample_id",
    "Patient": "subject_id",
    "Date Collected": "collection_date",
    "Time": "collection_time",
    "Dose": "dose_mg",
    "Cohort": "cohort",
    "Age": "age",
    "Sex": "sex",
    "Response": "response",
    "Notes": "site_notes",
}


def normalize_row(row: Dict[str, Any], site: str) -> Dict[str, Any]:
    """Normalize a raw CSV row from site A, B, or C into canonical fields.

    Pure function: no file I/O, no mutation of input row.
    Invalid values are retained (not raised) so later validation can report them.
    """
    site = (site or "").strip().upper()
    if site == "A":
        normalized = _normalize_site_a(row)
    elif site == "B":
        normalized = _normalize_site_b(row)
    elif site == "C":
        normalized = _normalize_site_c(row)
    else:
        raise ValueError(f"Unsupported site: {site!r}")

    normalized["site"] = site
    # Ensure canonical key order/presence.
    return {key: normalized.get(key, "") for key in CANONICAL_FIELDS}


def _normalize_site_a(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sample_id": _normalize_sample_id(_get(row, "sample_id")),
        "subject_id": _clean_text(_get(row, "subject_id")),
        "collection_date": _normalize_iso_date(_get(row, "collection_date")),
        "collection_time": _normalize_24h_time(_get(row, "collection_time")),
        "dose_mg": _normalize_int(_get(row, "dose_mg")),
        "cohort": _normalize_cohort(_get(row, "cohort")),
        "age": _normalize_int(_get(row, "age")),
        "sex": _normalize_sex(_get(row, "sex")),
        "response": _normalize_response(_get(row, "response")),
        "site_notes": _preserve_notes(_get(row, "site_notes")),
    }


def _normalize_site_b(row: Dict[str, Any]) -> Dict[str, Any]:
    mapped = {_SITE_B_COLUMN_MAP.get(k, k): v for k, v in row.items()}
    return {
        "sample_id": _normalize_sample_id(_get(mapped, "sample_id")),
        "subject_id": _clean_text(_get(mapped, "subject_id")),
        "collection_date": _normalize_mdy_date(_get(mapped, "collection_date")),
        "collection_time": _normalize_24h_time(_get(mapped, "collection_time")),
        "dose_mg": _normalize_dose(_get(mapped, "dose_mg")),
        "cohort": _normalize_cohort(_get(mapped, "cohort")),
        "age": _normalize_int(_get(mapped, "age")),
        "sex": _normalize_sex(_get(mapped, "sex")),
        "response": _normalize_response(_get(mapped, "response")),
        "site_notes": _preserve_notes(_get(mapped, "site_notes")),
    }


def _normalize_site_c(row: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "sample_id": _normalize_sample_id(_get(row, "sample_id")),
        "subject_id": _clean_text(_get(row, "subject_id")),
        "collection_date": _normalize_dmy_mon_date(_get(row, "collection_date")),
        "collection_time": _normalize_12h_time(_get(row, "collection_time")),
        "dose_mg": _normalize_int(_get(row, "dose_mg")),
        "cohort": _normalize_cohort(_get(row, "cohort")),
        "age": _normalize_int(_get(row, "age")),
        "sex": _normalize_sex(_get(row, "sex")),
        "response": _normalize_response(_get(row, "response")),
        "site_notes": _preserve_notes(_get(row, "site_notes")),
    }


def _get(row: Dict[str, Any], key: str) -> Any:
    # Be tolerant of missing keys; keep empty string for absent values.
    return row.get(key, "")


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _preserve_notes(value: Any) -> str:
    # Notes are free text or empty; preserve content but normalize None.
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)


def _normalize_sample_id(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    # Remove spaces and dashes, then normalize leading 's' to 'S'.
    compact = raw.replace(" ", "").replace("-", "")
    if compact.upper().startswith("S"):
        return "S" + compact[1:]
    return compact.upper()


def _normalize_iso_date(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    try:
        dt = datetime.strptime(raw, "%Y-%m-%d")
    except ValueError:
        return raw
    return dt.strftime("%Y-%m-%d")


def _normalize_mdy_date(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    try:
        dt = datetime.strptime(raw, "%m/%d/%Y")
    except ValueError:
        return raw
    return dt.strftime("%Y-%m-%d")


def _normalize_dmy_mon_date(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    try:
        dt = datetime.strptime(raw, "%d-%b-%Y")
    except ValueError:
        return raw
    return dt.strftime("%Y-%m-%d")


def _normalize_24h_time(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    try:
        dt = datetime.strptime(raw, "%H:%M")
    except ValueError:
        return raw
    return dt.strftime("%H:%M")


def _normalize_12h_time(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    # Accept single- or double-digit hour (e.g. 9:00 AM).
    for fmt in ("%I:%M %p", "%H:%M"):
        try:
            dt = datetime.strptime(raw.upper(), fmt)
        except ValueError:
            continue
        return dt.strftime("%H:%M")
    return raw


def _normalize_dose(value: Any) -> Any:
    raw = _clean_text(value)
    if not raw:
        return raw
    # Remove 'mg' (case-insensitive) and spaces.
    cleaned = raw.lower().replace("mg", "").strip()
    cleaned = cleaned.replace(" ", "")
    return _normalize_int(cleaned)


def _normalize_int(value: Any) -> Any:
    if isinstance(value, int):
        return value
    raw = _clean_text(value)
    if raw == "":
        return raw
    # Reject floats/strings with decimal points or non-digit signs except leading '-'.
    if raw.startswith("-"):
        sign = "-"
        digits = raw[1:]
    else:
        sign = ""
        digits = raw
    if digits.isdigit():
        try:
            return int(sign + digits)
        except ValueError:
            return raw
    return raw


def _normalize_cohort(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    upper = raw.upper()
    if upper.startswith("COHORT "):
        upper = upper[len("COHORT ") :].strip()
    return upper


def _normalize_sex(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    upper = raw.upper()
    mapping = {
        "M": "M",
        "MALE": "M",
        "F": "F",
        "FEMALE": "F",
    }
    return mapping.get(upper, raw)


def _normalize_response(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    upper = raw.upper()
    mapping = {
        "YES": "yes",
        "NO": "no",
        "RESPONDER": "yes",
        "NON-RESPONDER": "no",
        "NONRESPONDER": "no",
    }
    return mapping.get(upper, raw)
