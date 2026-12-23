"""Pure normalization for site CSV rows.

No file I/O. Retains invalid/unparseable fields for later aggregate validation.
"""

from __future__ import annotations

import re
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

_SAMPLE_ID_RE = re.compile(r"^S[ -]?([0-9]{4})$", re.IGNORECASE | re.ASCII)
_DOSE_RE = re.compile(r"^([0-9]+)\s*(?:mg)?$", re.IGNORECASE | re.ASCII)
_COHORT_RE = re.compile(r"^(?:cohort\s+)?([ABC])$", re.IGNORECASE)
_DMY_MON_DATE_RE = re.compile(r"^[0-9]{1,2}-[A-Za-z]{3}-[0-9]{4}$", re.ASCII)
_MDY_DATE_RE = re.compile(r"^[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}$", re.ASCII)
_12H_TIME_RE = re.compile(r"^([0-9]{1,2}):([0-9]{2})\s*([AaPp][Mm])$", re.ASCII)
_SEX_MAP = {"M": "M", "MALE": "M", "F": "F", "FEMALE": "F"}
_RESPONSE_MAP = {
    "YES": "yes",
    "NO": "no",
    "RESPONDER": "yes",
    "NON-RESPONDER": "no",
    "NONRESPONDER": "no",
}


def normalize_row(row: Dict[str, Any], site: str) -> Dict[str, Any]:
    """Normalize a canonical-key raw CSV row into canonical fields.

    Pure function: no file I/O, no mutation of input row.
    Invalid values are retained (not raised) so later validation can report them.
    """
    site = _clean_text(site).upper()
    if site not in {"A", "B", "C"}:
        raise ValueError(f"Unsupported site: {site!r}")

    return {
        "sample_id": _normalize_sample_id(row.get("sample_id", "")),
        "subject_id": _clean_text(row.get("subject_id", "")),
        "collection_date": _normalize_date(row.get("collection_date", ""), site),
        "collection_time": _normalize_time(row.get("collection_time", "")),
        "dose_mg": _normalize_dose(row.get("dose_mg", "")),
        "cohort": _normalize_cohort(row.get("cohort", "")),
        "age": _normalize_int(row.get("age", "")),
        "sex": _normalize_sex(row.get("sex", "")),
        "response": _normalize_response(row.get("response", "")),
        "site": site,
        "site_notes": _preserve_notes(row.get("site_notes", "")),
    }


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
    match = _SAMPLE_ID_RE.fullmatch(raw)
    if match:
        return "S" + match.group(1)
    return raw


def _normalize_date(value: Any, site: str) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    if _DMY_MON_DATE_RE.fullmatch(raw):
        try:
            return datetime.strptime(raw, "%d-%b-%Y").strftime("%Y-%m-%d")
        except ValueError:
            return raw
    if site == "B" and _MDY_DATE_RE.fullmatch(raw):
        try:
            return datetime.strptime(raw, "%m/%d/%Y").strftime("%Y-%m-%d")
        except ValueError:
            return raw
    return raw


def _normalize_time(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    if _12H_TIME_RE.fullmatch(raw):
        try:
            return datetime.strptime(raw.upper(), "%I:%M %p").strftime("%H:%M")
        except ValueError:
            return raw
    return raw


def _normalize_dose(value: Any) -> Any:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raw = _clean_text(value)
    if raw == "":
        return raw
    match = _DOSE_RE.fullmatch(raw)
    if match:
        try:
            return int(match.group(1))
        except ValueError:
            return raw
    return raw


def _normalize_int(value: Any) -> Any:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    raw = _clean_text(value)
    if raw == "":
        return raw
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
    match = _COHORT_RE.fullmatch(raw)
    if match:
        return match.group(1).upper()
    return raw


def _normalize_sex(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    return _SEX_MAP.get(raw.upper(), raw)


def _normalize_response(value: Any) -> str:
    raw = _clean_text(value)
    if not raw:
        return raw
    return _RESPONSE_MAP.get(raw.upper(), raw)
