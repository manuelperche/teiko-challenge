"""Pure validation for normalized reconciliation records.

No file I/O. Returns every applicable validation error for a row.
"""

from __future__ import annotations

from datetime import datetime
import re
from typing import Any, Dict, List


REQUIRED_FIELDS = (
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
)

PLACEHOLDERS = {"n/a", "na", "unknown", "null", "none"}
ALLOWED_COHORTS = {"A", "B", "C"}
ALLOWED_SITES = {"A", "B", "C"}
ALLOWED_SEX = {"M", "F"}
ALLOWED_RESPONSE = {"yes", "no"}
DOSE_BY_COHORT = {"A": 50, "B": 100, "C": 200}
SAMPLE_ID_RE = re.compile(r"^S\d{4}$")
SUBJECT_ID_RE = re.compile(r"^SUBJ-\d{3}$")
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_24H_RE = re.compile(r"^\d{2}:\d{2}$")


def validate_normalized_record(record: Dict[str, Any]) -> List[str]:
    """Validate a normalized record and return all applicable errors."""
    errors: List[str] = []

    for field in REQUIRED_FIELDS:
        value = record.get(field)
        if _is_missing(value):
            errors.append(f"missing required field: {field}")
        elif _is_placeholder(value):
            errors.append(f"placeholder value not allowed: {field}")

    # Format/range/value checks run on present values so we aggregate all issues.
    _validate_sample_id(record.get("sample_id"), errors)
    _validate_subject_id(record.get("subject_id"), errors)
    _validate_date(record.get("collection_date"), errors)
    _validate_time(record.get("collection_time"), errors)
    _validate_cohort_site_sex_response(record, errors)
    _validate_age(record.get("age"), errors)
    _validate_dose(record, errors)

    return errors


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and value.strip() == "":
        return True
    return False


def _is_placeholder(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    return value.strip().lower() in PLACEHOLDERS


def _is_present_non_placeholder(value: Any) -> bool:
    return not _is_missing(value) and not _is_placeholder(value)


def _is_ascii(value: str) -> bool:
    try:
        value.encode("ascii")
    except UnicodeEncodeError:
        return False
    return True


def _validate_sample_id(value: Any, errors: List[str]) -> None:
    if not _is_present_non_placeholder(value):
        return
    if not (isinstance(value, str) and _is_ascii(value) and SAMPLE_ID_RE.match(value)):
        errors.append("invalid sample_id format: expected S followed by 4 digits")


def _validate_subject_id(value: Any, errors: List[str]) -> None:
    if not _is_present_non_placeholder(value):
        return
    if not (isinstance(value, str) and _is_ascii(value) and SUBJECT_ID_RE.match(value)):
        errors.append("invalid subject_id format: expected SUBJ- followed by 3 digits")


def _validate_date(value: Any, errors: List[str]) -> None:
    if not _is_present_non_placeholder(value):
        return
    if not isinstance(value, str) or not _is_ascii(value) or not ISO_DATE_RE.match(value):
        errors.append("invalid collection_date: expected canonical YYYY-MM-DD")
        return
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        errors.append("invalid collection_date: expected canonical YYYY-MM-DD")


def _validate_time(value: Any, errors: List[str]) -> None:
    if not _is_present_non_placeholder(value):
        return
    if not isinstance(value, str) or not _is_ascii(value) or not TIME_24H_RE.match(value):
        errors.append("invalid collection_time: expected canonical 24-hour HH:MM")
        return
    try:
        datetime.strptime(value, "%H:%M")
    except ValueError:
        errors.append("invalid collection_time: expected canonical 24-hour HH:MM")


def _validate_cohort_site_sex_response(record: Dict[str, Any], errors: List[str]) -> None:
    cohort = record.get("cohort")
    if _is_present_non_placeholder(cohort) and cohort not in ALLOWED_COHORTS:
        errors.append("invalid cohort: expected one of A, B, C")

    site = record.get("site")
    if _is_present_non_placeholder(site) and site not in ALLOWED_SITES:
        errors.append("invalid site: expected one of A, B, C")

    sex = record.get("sex")
    if _is_present_non_placeholder(sex) and sex not in ALLOWED_SEX:
        errors.append("invalid sex: expected M or F")

    response = record.get("response")
    if _is_present_non_placeholder(response) and response not in ALLOWED_RESPONSE:
        errors.append("invalid response: expected yes or no")


def _validate_age(value: Any, errors: List[str]) -> None:
    if not _is_present_non_placeholder(value):
        return
    if not isinstance(value, int) or isinstance(value, bool):
        errors.append("invalid age: expected integer")
        return
    if value < 18 or value > 90:
        errors.append("invalid age: expected value in range 18-90")


def _validate_dose(record: Dict[str, Any], errors: List[str]) -> None:
    dose = record.get("dose_mg")
    cohort = record.get("cohort")
    if not _is_present_non_placeholder(dose):
        return
    if not isinstance(dose, int) or isinstance(dose, bool):
        errors.append("invalid dose_mg: expected integer")
        return
    if not _is_present_non_placeholder(cohort) or cohort not in DOSE_BY_COHORT:
        errors.append("invalid dose_mg: cannot verify dose matches cohort")
        return
    expected = DOSE_BY_COHORT[cohort]
    if dose != expected:
        errors.append(
            f"invalid dose_mg: dose {dose} does not match cohort {cohort} (expected {expected})"
        )
