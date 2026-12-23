# Sample Reconciliation Requirements

This specification defines the expected behavior for reconciling the supplied site CSVs into SQLite. It is intentionally limited to the README assessment requirements and the concrete formats present in `data/`.

## Processing boundaries

Stream source rows rather than loading complete files into memory. Keep site-specific header/value adaptation separate from pure normalization and validation functions so each transformation can be tested independently. The orchestration layer coordinates these stages, staging, and publication.

## Input contract

Discover CSV files in `data/`; derive the site as A, B, or C from the source filename. Map columns and normalize source values before validation:

| Site | Source format | Required normalization |
|---|---|---|
| A | Target field names; ISO dates (`YYYY-MM-DD`), 24-hour times (`HH:MM`), dose as an integer, cohort `A`/`B`/`C`, sex `M`/`F`, response `yes`/`no` | Preserve field meanings; assign site A from filename. |
| B | `SampleID`, `Patient`, `Date Collected`, `Time`, `Dose`, `Cohort`, `Age`, `Sex`, `Response`, `Notes` | Map to target fields; normalize IDs such as `s-0041`, `S0042 `, and `s 0047` to `S0041`, `S0042`, and `S0047`; parse `MM/DD/YYYY`; remove `mg` and optional spacing from dose; map `Male`/`Female` to `M`/`F`; assign site B. |
| C | Target field names; dates such as `15-Mar-2026`, 12-hour times such as `9:00 AM`, cohort labels such as `Cohort A`, and responses `Responder`/`Non-responder` | Parse dates and times; remove the `Cohort ` prefix; map response to `yes`/`no`; assign site C. |

The normalized record contains `sample_id`, `subject_id`, `collection_date`, `collection_time`, `dose_mg`, `cohort`, `age`, `sex`, `response`, `site`, and optional `site_notes`. Store dates as `YYYY-MM-DD`, times as 24-hour `HH:MM`, integer fields as integers, and categorical fields in the README target format. Preserve notes as free text or empty.

## Row validation and duplicates

Validate each normalized row before comparing it with other normalized, valid rows. Reject a row when any of these rules fail:

- Any required field is absent or a placeholder such as `N/A` or `Unknown`; only `site_notes` may be empty.
- Date or time is invalid or cannot be parsed; dose does not match cohort (A=50 mg, B=100 mg, C=200 mg); age is outside 18–90; or sex/response cannot be mapped to the target format.
- Normalized sample ID does not match `S` plus four digits, subject ID does not match `SUBJ-` plus three digits, cohort/site is not A, B, or C, or another required value cannot be represented in the target format.

Record every applicable validation error for an invalid row in its rejection reason; count the physical row once. Use the raw sample ID as written in the source, or empty if absent. Reject every valid new row belonging to a conflicting in-run sample ID; each such row counts once. For exact copies of the same sample ID and values, retain one copy and create no rejection.

Normalize the sample ID first. If that normalized ID is already accepted in the database, skip the incoming row before validating its changed values; do not reject or replace it. An optional console-only discrepancy count may report changed incoming versions. For IDs not already accepted, validate rows before comparing normalized valid rows for in-run duplicates. Do not remove accepted samples when their source files disappear. Preserve prior rejection history even if a later correction is accepted. Deduplicate unchanged rejection occurrences by source filename, physical CSV start line (header is line 1), and raw row identity—not by whole-file fingerprint.

A malformed file (including a missing required column or undecodable input) aborts the entire run without publishing partial results. Emit a diagnostic naming the source file and cause. A later retry starts from the input files; do not persist checkpoints or partial staging state.

## Persistence and exports

Use SQLAlchemy models and temporary SQLite staging. Load with bounded bulk batches (default 1,000 rows), then publish all accepted samples and new rejection records atomically. On failure, roll back publication and leave the previously published database intact; a subsequent run starts cleanly from the input files. Do not implement checkpointing, file tracking, run tables, locking, persistent metrics, or resumability.

`make pipeline` loads/reconciles the inputs, and `make outputs` generates both CSVs from the database only:

- `output/clean_samples.csv`: all accepted database samples in target format, sorted by `sample_id`.
- `output/rejected_rows.csv`: `source_file,row_number,sample_id,reason`; filename only, 1-based physical CSV line number including the header, and source-written sample ID.

The console summary must report aggregate counts only; do not print row contents or sensitive values.

## Acceptance scenarios

| Scenario | Expected result |
|---|---|
| Run `make setup`, then run `make pipeline` and `make outputs` twice | No duplicate accepted samples or repeated rejection occurrences; exports remain deterministic. |
| After the first pipeline/output pair, add a grading CSV to `data/` and rerun `make pipeline` and `make outputs` | Newly valid samples and rejections appear; prior accepted data remains; existing IDs are skipped even if changed. |
| Two valid new rows share an ID but differ after normalization | Both rows are rejected and counted; neither is accepted. |
| Two rows have the same ID and identical normalized values | One accepted sample; no rejection for the extra copy. |
| An invalid row has multiple validation failures | One rejected row with every applicable reason. |
| Correct a previously rejected raw row at the same file/line | Historical rejection remains and the corrected valid sample can be accepted. |
| A file is malformed or publication fails | No staged changes become visible; the prior published database and exports remain usable. |
| Delete an input file after its samples were accepted | Previously accepted samples remain in the database and clean export. |

## Verification and performance

Use strict TDD with `pytest`; `make test` is the required test entry point. Keep the required Python entry points `load_data.py` and `generate_outputs.py`, invoked through `make pipeline` and `make outputs`. Tests must cover normalization, validation, duplicate rules, the grader sequence above, database-only deterministic exports, and rollback on malformed input or publication failure. The final README must include an `Issues and Questions` section with three observed data issues, each paired with a question for the client. The optional `make benchmark` may process one million input rows (not one million unique samples); the aspirational target is under 512 MB and five minutes on a 2-core, 8-GB GitHub Codespace. This is not a correctness gate.

## Client questions from observed data

1. **Site A, S0003:** `subject_id` is blank. Is this sample associated with a known subject, or should it remain excluded?
2. **Site C, S0085:** the recorded age is 15, below the allowed 18–90 range. Is the age correct, or was it entered incorrectly?
3. **Site C, S0105:** `collection_date` is `399-Mar-2026`. Can the site confirm the intended collection date?
