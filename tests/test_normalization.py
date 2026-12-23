import pytest

from normalization import normalize_row


class TestSiteA:
    def test_normalizes_site_a_canonical_fields(self):
        row = {
            "sample_id": "S0001",
            "subject_id": "SUBJ-001",
            "collection_date": "2026-03-14",
            "collection_time": "09:30",
            "dose_mg": "50",
            "cohort": "A",
            "age": "45",
            "sex": "M",
            "response": "yes",
            "site_notes": "Initial screening",
        }

        out = normalize_row(row, "A")

        assert out == {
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
            "site_notes": "Initial screening",
        }

    def test_site_a_preserves_empty_optional_note(self):
        row = {
            "sample_id": "S0003",
            "subject_id": "",
            "collection_date": "2026-03-14",
            "collection_time": "08:45",
            "dose_mg": "50",
            "cohort": "A",
            "age": "52",
            "sex": "F",
            "response": "no",
            "site_notes": "",
        }

        out = normalize_row(row, "A")
        assert out["site_notes"] == ""
        assert out["site"] == "A"
        assert out["subject_id"] == ""


class TestSiteB:
    def test_normalizes_site_b_columns_and_values(self):
        row = {
            "SampleID": "s-0041",
            "Patient": "SUBJ-020",
            "Date Collected": "03/15/2026",
            "Time": "08:30",
            "Dose": "100mg",
            "Cohort": "B",
            "Age": "42",
            "Sex": "Male",
            "Response": "yes",
            "Notes": "",
        }

        out = normalize_row(row, "B")

        assert out == {
            "sample_id": "S0041",
            "subject_id": "SUBJ-020",
            "collection_date": "2026-03-15",
            "collection_time": "08:30",
            "dose_mg": 100,
            "cohort": "B",
            "age": 42,
            "sex": "M",
            "response": "yes",
            "site": "B",
            "site_notes": "",
        }

    def test_normalizes_site_b_id_whitespace_and_dose_spacing(self):
        row = {
            "SampleID": "S0042 ",
            "Patient": "SUBJ-020",
            "Date Collected": "03/22/2026",
            "Time": "10:00",
            "Dose": "100 mg",
            "Cohort": "B",
            "Age": "42",
            "Sex": "Male",
            "Response": "yes",
            "Notes": "Stable",
        }

        out = normalize_row(row, "B")
        assert out["sample_id"] == "S0042"
        assert out["dose_mg"] == 100
        assert out["site_notes"] == "Stable"

    def test_normalizes_site_b_space_in_id(self):
        row = {
            "SampleID": "s 0047",
            "Patient": "SUBJ-023",
            "Date Collected": "03/17/2026",
            "Time": "13:15",
            "Dose": "200mg",
            "Cohort": "B",
            "Age": "61",
            "Sex": "Female",
            "Response": "no",
            "Notes": "",
        }

        out = normalize_row(row, "B")
        assert out["sample_id"] == "S0047"
        assert out["sex"] == "F"
        assert out["response"] == "no"


class TestSiteC:
    def test_normalizes_site_c_date_time_cohort_and_response(self):
        row = {
            "sample_id": "S0079",
            "subject_id": "SUBJ-039",
            "collection_date": "15-Mar-2026",
            "collection_time": "9:00 AM",
            "dose_mg": "50",
            "cohort": "Cohort A",
            "age": "52",
            "sex": "M",
            "response": "Responder",
            "site_notes": "",
        }

        out = normalize_row(row, "C")

        assert out == {
            "sample_id": "S0079",
            "subject_id": "SUBJ-039",
            "collection_date": "2026-03-15",
            "collection_time": "09:00",
            "dose_mg": 50,
            "cohort": "A",
            "age": 52,
            "sex": "M",
            "response": "yes",
            "site": "C",
            "site_notes": "",
        }

    def test_normalizes_site_c_pm_time_and_non_responder(self):
        row = {
            "sample_id": "S0081",
            "subject_id": "SUBJ-040",
            "collection_date": "16-Mar-2026",
            "collection_time": "2:15 PM",
            "dose_mg": "50",
            "cohort": "Cohort A",
            "age": "45",
            "sex": "F",
            "response": "Non-responder",
            "site_notes": "",
        }

        out = normalize_row(row, "C")
        assert out["collection_time"] == "14:15"
        assert out["response"] == "no"
        assert out["cohort"] == "A"


class TestInvalidValuesRetained:
    def test_retains_unparseable_date_for_later_validation(self):
        row = {
            "sample_id": "S0105",
            "subject_id": "SUBJ-052",
            "collection_date": "399-Mar-2026",
            "collection_time": "9:00 AM",
            "dose_mg": "200",
            "cohort": "Cohort C",
            "age": "53",
            "sex": "M",
            "response": "Responder",
            "site_notes": "",
        }

        out = normalize_row(row, "C")
        assert out["collection_date"] == "399-Mar-2026"
        assert out["sample_id"] == "S0105"
        assert out["site"] == "C"

    def test_retains_unparseable_dose_for_later_validation(self):
        row = {
            "sample_id": "S0001",
            "subject_id": "SUBJ-001",
            "collection_date": "2026-03-14",
            "collection_time": "09:30",
            "dose_mg": "fifty",
            "cohort": "A",
            "age": "45",
            "sex": "M",
            "response": "yes",
            "site_notes": "",
        }

        out = normalize_row(row, "A")
        assert out["dose_mg"] == "fifty"
        assert out["age"] == 45

    def test_retains_unknown_category_for_later_validation(self):
        row = {
            "sample_id": "S0001",
            "subject_id": "SUBJ-001",
            "collection_date": "2026-03-14",
            "collection_time": "09:30",
            "dose_mg": "50",
            "cohort": "A",
            "age": "45",
            "sex": "X",
            "response": "maybe",
            "site_notes": "",
        }

        out = normalize_row(row, "A")
        assert out["sex"] == "X"
        assert out["response"] == "maybe"
