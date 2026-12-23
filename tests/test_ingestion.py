import csv
from pathlib import Path

import pytest

from ingestion import (
    MalformedFileError,
    derive_site_from_filename,
    discover_csv_files,
    iter_source_records,
)


class TestDeriveSiteFromFilename:
    def test_derives_site_from_existing_batch_names(self):
        assert derive_site_from_filename("batch_1_site_A.csv") == "A"
        assert derive_site_from_filename("batch_2_site_B.csv") == "B"
        assert derive_site_from_filename("batch_3_site_C.csv") == "C"

    def test_supports_grading_filenames_with_site_marker_and_suffix(self):
        assert derive_site_from_filename("site_A_grading.csv") == "A"
        assert derive_site_from_filename("grading_site_b_extra.csv") == "B"
        assert derive_site_from_filename("Site-C-final.csv") == "C"

    def test_rejects_unknown_site_marker(self):
        with pytest.raises(MalformedFileError) as exc:
            derive_site_from_filename("results.csv")
        msg = str(exc.value)
        assert "results.csv" in msg
        assert "site" in msg.lower()


class TestDiscoverCsvFiles:
    def test_discovers_csv_files_deterministically(self, tmp_path):
        (tmp_path / "b_site_B.csv").write_text("SampleID,Patient,Date Collected,Time,Dose,Cohort,Age,Sex,Response,Notes\n")
        (tmp_path / "a_site_A.csv").write_text("sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n")
        (tmp_path / "notes.txt").write_text("ignore")

        found = discover_csv_files(tmp_path)

        assert [p.name for p in found] == ["a_site_A.csv", "b_site_B.csv"]

    def test_discover_ignores_non_csv(self, tmp_path):
        (tmp_path / "data.json").write_text("{}")
        assert discover_csv_files(tmp_path) == []


class TestIterSourceRecords:
    def test_streams_site_a_rows_with_physical_line_and_raw_identity(self, tmp_path):
        path = tmp_path / "batch_1_site_A.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            "S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,Initial screening\n"
            "S0002,SUBJ-001,2026-03-21,10:15,50,A,45,M,yes,Follow-up visit\n"
        )

        records = list(iter_source_records(path))

        assert len(records) == 2
        first, second = records
        assert first["source_file"] == "batch_1_site_A.csv"
        assert first["row_number"] == 2
        assert first["raw_sample_id"] == "S0001"
        assert first["site"] == "A"
        assert first["headers"] == [
            "sample_id", "subject_id", "collection_date", "collection_time",
            "dose_mg", "cohort", "age", "sex", "response", "site_notes",
        ]
        assert first["raw_row"]["sample_id"] == "S0001"
        assert first["raw_row"]["site_notes"] == "Initial screening"
        assert first["raw_identity"] == tuple(first["raw_row"][h] for h in first["headers"])

        assert second["row_number"] == 3
        assert second["raw_sample_id"] == "S0002"
        assert second["raw_identity"] != first["raw_identity"]

    def test_resolves_site_b_alias_headers_to_canonical_keys(self, tmp_path):
        path = tmp_path / "batch_2_site_B.csv"
        path.write_text(
            "SampleID,Patient,Date Collected,Time,Dose,Cohort,Age,Sex,Response,Notes\n"
            "s-0041,SUBJ-020,03/15/2026,08:30,100mg,B,42,Male,yes,\n"
        )

        [record] = list(iter_source_records(path))

        assert record["site"] == "B"
        assert record["row_number"] == 2
        assert record["raw_sample_id"] == "s-0041"
        assert record["headers"] == [
            "sample_id", "subject_id", "collection_date", "collection_time",
            "dose_mg", "cohort", "age", "sex", "response", "site_notes",
        ]
        assert record["raw_row"]["sample_id"] == "s-0041"
        assert record["raw_row"]["site_notes"] == ""
        assert record["raw_identity"] == tuple(record["raw_row"][h] for h in record["headers"])

    def test_preserves_physical_start_line_for_multiline_csv_record(self, tmp_path):
        path = tmp_path / "site_A_multiline.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            'S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,"Line 1\nLine 2"\n'
            "S0002,SUBJ-001,2026-03-21,10:15,50,A,45,M,yes,Normal\n"
        )

        records = list(iter_source_records(path))

        assert records[0]["row_number"] == 2
        assert records[0]["raw_row"]["site_notes"] == "Line 1\nLine 2"
        assert records[1]["row_number"] == 4

    def test_missing_raw_id_becomes_empty_string(self, tmp_path):
        path = tmp_path / "site_A_missing.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            ",SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,\n"
        )

        [record] = list(iter_source_records(path))
        assert record["raw_sample_id"] == ""

    def test_missing_required_column_raises_malformed_file_error_without_row_data(self, tmp_path):
        path = tmp_path / "site_A_bad.csv"
        # Missing sample_id column
        path.write_text(
            "subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            "SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,\n"
        )

        with pytest.raises(MalformedFileError) as exc:
            list(iter_source_records(path))
        msg = str(exc.value)
        assert "site_A_bad.csv" in msg
        assert "missing required column" in msg.lower() or "missing" in msg.lower()
        assert "SUBJ-001" not in msg

    def test_undecodable_file_raises_malformed_file_error(self, tmp_path):
        path = tmp_path / "site_A_badbytes.csv"
        path.write_bytes(b"sample_id,subject_id\nS0001,\xff\xfe\n")

        with pytest.raises(MalformedFileError) as exc:
            list(iter_source_records(path))
        msg = str(exc.value)
        assert "site_A_badbytes.csv" in msg
        assert "decode" in msg.lower() or "encoding" in msg.lower() or "undecodable" in msg.lower()

    def test_stream_is_lazy_generator(self, tmp_path):
        path = tmp_path / "site_A.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            "S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,\n"
        )
        it = iter_source_records(path)
        # generator/iterator, not a list
        assert iter(it) is it


class TestHeaderResolution:
    def test_resolves_known_aliases_independent_of_site(self, tmp_path):
        path = tmp_path / "site_A_mixed_headers.csv"
        path.write_text(
            " SampleID , Patient, Date Collected ,collection_time,Dose,cohort,Age,Sex,Response,site_notes\n"
            " S0001 ,SUBJ-001,2026-03-14,09:30,100 mg,Cohort B,45,Male,Responder, note \n"
        )

        [record] = list(iter_source_records(path))

        assert record["site"] == "A"
        assert record["raw_sample_id"] == " S0001 "
        assert record["headers"] == [
            "sample_id", "subject_id", "collection_date", "collection_time",
            "dose_mg", "cohort", "age", "sex", "response", "site_notes",
        ]
        assert record["raw_row"]["sample_id"] == " S0001 "
        assert record["raw_row"]["collection_date"] == "2026-03-14"
        assert record["raw_row"]["site_notes"] == " note "
        assert record["raw_identity"] == (
            " S0001 ", "SUBJ-001", "2026-03-14", "09:30", "100 mg", "Cohort B", "45", "Male", "Responder", " note ",
        )

    def test_rejects_duplicate_canonical_columns_after_alias_resolution(self, tmp_path):
        path = tmp_path / "site_A_duplicate.csv"
        path.write_text(
            "sample_id,SampleID,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response\n"
            "S0001,S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes\n"
        )

        with pytest.raises(MalformedFileError) as exc:
            list(iter_source_records(path))

        msg = str(exc.value)
        assert "site_A_duplicate.csv" in msg
        assert "duplicate" in msg.lower()
        assert "S0001" not in msg

    def test_rejects_missing_required_columns_after_alias_resolution(self, tmp_path):
        path = tmp_path / "site_C_missing.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response\n".replace("collection_date,", "")
            + "S0001,SUBJ-001,09:30,50,A,45,M,yes\n"
        )

        with pytest.raises(MalformedFileError) as exc:
            list(iter_source_records(path))

        msg = str(exc.value)
        assert "site_C_missing.csv" in msg
        assert "missing required column" in msg.lower()
        assert "collection_date" in msg


class TestMalformedStructure:
    def test_extra_column_raises_malformed_file_error(self, tmp_path):
        path = tmp_path / "site_A_extra.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            "S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,ok,EXTRA\n"
        )
        with pytest.raises(MalformedFileError) as exc:
            list(iter_source_records(path))
        msg = str(exc.value)
        assert "site_A_extra.csv" in msg
        assert "S0001" not in msg

    def test_short_row_raises_malformed_file_error(self, tmp_path):
        path = tmp_path / "site_A_short.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            "S0001,SUBJ-001,2026-03-14\n"
        )
        with pytest.raises(MalformedFileError) as exc:
            list(iter_source_records(path))
        msg = str(exc.value)
        assert "site_A_short.csv" in msg
        assert "S0001" not in msg

    def test_unterminated_quote_raises_malformed_file_error(self, tmp_path):
        path = tmp_path / "site_A_quote.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            'S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,"unterminated\n'
        )
        with pytest.raises(MalformedFileError) as exc:
            list(iter_source_records(path))
        msg = str(exc.value)
        assert "site_A_quote.csv" in msg
        assert "unterminated" not in msg

    def test_duplicate_headers_raise_malformed_file_error(self, tmp_path):
        path = tmp_path / "site_A_dup_header.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes,sample_id\n"
            "S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,,S0001\n"
        )
        with pytest.raises(MalformedFileError) as exc:
            list(iter_source_records(path))
        msg = str(exc.value)
        assert "site_A_dup_header.csv" in msg
        assert "S0001" not in msg

    def test_optional_notes_header_may_be_absent(self, tmp_path):
        path = tmp_path / "site_A_no_notes.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response\n"
            "S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes\n"
        )
        [record] = list(iter_source_records(path))
        assert record["raw_sample_id"] == "S0001"
        assert "site_notes" not in record["raw_row"]
        assert record["headers"] == [
            "sample_id", "subject_id", "collection_date", "collection_time",
            "dose_mg", "cohort", "age", "sex", "response",
        ]

    def test_blank_lines_are_skipped_without_breaking_line_numbers(self, tmp_path):
        path = tmp_path / "site_A_blanks.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            "\n"
            "S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,\n"
            "\n"
            "S0002,SUBJ-001,2026-03-21,10:15,50,A,45,M,yes,\n"
        )
        records = list(iter_source_records(path))
        assert [r["row_number"] for r in records] == [3, 5]
        assert [r["raw_sample_id"] for r in records] == ["S0001", "S0002"]

    def test_cr_only_multiline_record_line_numbering(self, tmp_path):
        path = tmp_path / "site_A_cr.csv"
        # Use CR as line separator inside quoted field and as record separator style via real newlines around.
        # Physical lines: 1 header, 2 record start (contains CR inside quotes), 3 continuation, 4 next record.
        content = (
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            'S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,"Line 1\rLine 2"\n'
            "S0002,SUBJ-001,2026-03-21,10:15,50,A,45,M,yes,Normal\n"
        )
        path.write_bytes(content.encode("utf-8"))
        records = list(iter_source_records(path))
        assert records[0]["row_number"] == 2
        assert records[0]["raw_row"]["site_notes"] == "Line 1\rLine 2"
        assert records[1]["row_number"] == 4


class TestEmptyRecords:
    def test_full_width_all_empty_record_is_yielded(self, tmp_path):
        path = tmp_path / "site_A_empty_record.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            ",,,,,,,,,\n"
        )

        records = list(iter_source_records(path))

        assert len(records) == 1
        record = records[0]
        assert record["row_number"] == 2
        assert record["raw_sample_id"] == ""
        assert record["raw_row"] == {
            "sample_id": "",
            "subject_id": "",
            "collection_date": "",
            "collection_time": "",
            "dose_mg": "",
            "cohort": "",
            "age": "",
            "sex": "",
            "response": "",
            "site_notes": "",
        }

    def test_blank_physical_line_skipped_but_full_width_empty_record_yielded(self, tmp_path):
        path = tmp_path / "site_A_blank_vs_empty.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes\n"
            "\n"
            ",,,,,,,,,\n"
        )

        records = list(iter_source_records(path))

        assert len(records) == 1
        assert records[0]["row_number"] == 3
        assert records[0]["raw_sample_id"] == ""
        assert all(value == "" for value in records[0]["raw_row"].values())


class TestF2Correction:
    def test_preserves_named_extra_metadata_column(self, tmp_path):
        path = tmp_path / "site_A_extra_meta.csv"
        path.write_text(
            "sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response,site_notes,lab_note\n"
            "S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes,ok,keep-me\n"
        )

        [record] = list(iter_source_records(path))

        assert record["raw_sample_id"] == "S0001"
        assert record["raw_row"]["sample_id"] == "S0001"
        assert record["raw_row"]["lab_note"] == "keep-me"
        assert record["raw_identity"] == (
            "S0001", "SUBJ-001", "2026-03-14", "09:30", "50", "A", "45", "M", "yes", "ok", "keep-me"
        )

    def test_duplicate_alias_collision_uses_safe_exact_cause(self, tmp_path):
        path = tmp_path / "site_A_duplicate_alias.csv"
        path.write_text(
            "SampleID,sample_id,subject_id,collection_date,collection_time,dose_mg,cohort,age,sex,response\n"
            "S0001,S0001,SUBJ-001,2026-03-14,09:30,50,A,45,M,yes\n"
        )

        with pytest.raises(MalformedFileError) as exc:
            list(iter_source_records(path))

        assert str(exc.value) == "Malformed file 'site_A_duplicate_alias.csv': duplicate header column"
