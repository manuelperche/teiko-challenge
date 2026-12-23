import pytest

from validation import validate_normalized_record


def valid_record(**overrides):
    base = {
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
    }
    base.update(overrides)
    return base


class TestValidRecords:
    def test_valid_record_has_no_errors(self):
        assert validate_normalized_record(valid_record()) == []

    def test_empty_site_notes_allowed(self):
        assert validate_normalized_record(valid_record(site_notes="")) == []

    def test_non_empty_site_notes_allowed(self):
        assert validate_normalized_record(valid_record(site_notes="Stable")) == []


class TestRequiredAndPlaceholders:
    def test_missing_required_field_is_error(self):
        errors = validate_normalized_record(valid_record(subject_id=""))
        assert "missing required field: subject_id" in errors

    def test_placeholder_na_is_error(self):
        errors = validate_normalized_record(valid_record(response="N/A"))
        assert any("placeholder" in e and "response" in e for e in errors)

    def test_placeholder_unknown_is_error(self):
        errors = validate_normalized_record(valid_record(sex="Unknown"))
        assert any("placeholder" in e and "sex" in e for e in errors)

    def test_only_site_notes_may_be_empty(self):
        errors = validate_normalized_record(valid_record(site_notes=""))
        assert not any("site_notes" in e for e in errors)

    def test_missing_sample_id_is_error(self):
        errors = validate_normalized_record(valid_record(sample_id=""))
        assert "missing required field: sample_id" in errors


class TestCanonicalDateTime:
    def test_invalid_canonical_date_format_is_error(self):
        errors = validate_normalized_record(valid_record(collection_date="399-Mar-2026"))
        assert any("collection_date" in e and "invalid" in e.lower() for e in errors)

    def test_non_canonical_date_format_is_error(self):
        errors = validate_normalized_record(valid_record(collection_date="03/14/2026"))
        assert any("collection_date" in e for e in errors)

    def test_invalid_calendar_date_is_error(self):
        errors = validate_normalized_record(valid_record(collection_date="2026-02-30"))
        assert any("collection_date" in e for e in errors)

    def test_invalid_time_format_is_error(self):
        errors = validate_normalized_record(valid_record(collection_time="9:00 AM"))
        assert any("collection_time" in e and "invalid" in e.lower() for e in errors)

    def test_invalid_time_value_is_error(self):
        errors = validate_normalized_record(valid_record(collection_time="25:99"))
        assert any("collection_time" in e for e in errors)

    def test_non_fixed_width_date_is_error(self):
        errors = validate_normalized_record(valid_record(collection_date="2026-3-4"))
        assert any("collection_date" in e and "invalid" in e.lower() for e in errors)

    def test_non_fixed_width_time_is_error(self):
        errors = validate_normalized_record(valid_record(collection_time="9:05"))
        assert any("collection_time" in e and "invalid" in e.lower() for e in errors)


class TestRangesFormatsAndCategories:
    def test_dose_must_match_cohort_a(self):
        errors = validate_normalized_record(valid_record(cohort="A", dose_mg=100))
        assert any("dose" in e.lower() and "cohort" in e.lower() for e in errors)

    def test_dose_must_match_cohort_b(self):
        errors = validate_normalized_record(valid_record(cohort="B", dose_mg=50))
        assert any("dose" in e.lower() and "cohort" in e.lower() for e in errors)

    def test_dose_must_match_cohort_c(self):
        errors = validate_normalized_record(valid_record(cohort="C", dose_mg=100))
        assert any("dose" in e.lower() and "cohort" in e.lower() for e in errors)

    def test_age_out_of_range_low(self):
        errors = validate_normalized_record(valid_record(age=17))
        assert any("age" in e.lower() and ("18" in e or "range" in e.lower()) for e in errors)

    def test_age_out_of_range_high(self):
        errors = validate_normalized_record(valid_record(age=91))
        assert any("age" in e.lower() and ("90" in e or "range" in e.lower()) for e in errors)

    def test_age_non_integer_is_error(self):
        errors = validate_normalized_record(valid_record(age="45"))
        assert any("age" in e.lower() for e in errors)

    def test_sex_must_be_canonical(self):
        errors = validate_normalized_record(valid_record(sex="X"))
        assert any("sex" in e.lower() for e in errors)

    def test_response_must_be_canonical(self):
        errors = validate_normalized_record(valid_record(response="maybe"))
        assert any("response" in e.lower() for e in errors)

    def test_sample_id_format(self):
        errors = validate_normalized_record(valid_record(sample_id="S1"))
        assert any("sample_id" in e for e in errors)

    def test_subject_id_format(self):
        errors = validate_normalized_record(valid_record(subject_id="SUBJ1"))
        assert any("subject_id" in e for e in errors)

    def test_sample_id_must_be_ascii_digits(self):
        errors = validate_normalized_record(valid_record(sample_id="Ｓ0001"))  # fullwidth S
        assert any("sample_id" in e for e in errors)

    def test_subject_id_must_be_ascii_digits(self):
        errors = validate_normalized_record(valid_record(subject_id="ＳＵＢＪ-001"))  # fullwidth chars
        assert any("subject_id" in e for e in errors)

    def test_cohort_must_be_abc(self):
        errors = validate_normalized_record(valid_record(cohort="D"))
        assert any("cohort" in e.lower() for e in errors)

    def test_site_must_be_abc(self):
        errors = validate_normalized_record(valid_record(site="D"))
        assert any("site" in e.lower() for e in errors)


class TestAggregateErrors:
    def test_aggregates_multiple_errors(self):
        record = valid_record(
            subject_id="",
            collection_date="399-Mar-2026",
            collection_time="25:99",
            dose_mg=100,  # mismatched for cohort A
            age=15,
            sex="X",
            response="maybe",
        )
        errors = validate_normalized_record(record)
        joined = " | ".join(errors).lower()
        assert "subject_id" in joined
        assert "collection_date" in joined
        assert "collection_time" in joined
        assert "dose" in joined or "cohort" in joined
        assert "age" in joined
        assert "sex" in joined
        assert "response" in joined
        assert len(errors) >= 7

    def test_invalid_cohort_reports_cohort_and_dose_rule_cannot_match(self):
        # cohort invalid means dose cannot match a known cohort; report applicable errors
        record = valid_record(cohort="Z", dose_mg=50)
        errors = validate_normalized_record(record)
        joined = " | ".join(errors).lower()
        assert "cohort" in joined
        assert "dose" in joined

    def test_reports_all_applicable_errors_for_bad_ids_and_values(self):
        record = valid_record(sample_id="bad", subject_id="bad", site="X", cohort="Y", age=200, dose_mg="fifty")
        errors = validate_normalized_record(record)
        joined = " ".join(errors).lower()
        assert "sample_id" in joined
        assert "subject_id" in joined
        assert "site" in joined
        assert "cohort" in joined
        assert "age" in joined
        assert "dose" in joined
