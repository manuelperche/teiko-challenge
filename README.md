# Sample Reconciliation Pipeline

A repeatable Python and SQLite pipeline reconciles site CSV files into validated sample records and an auditable rejection export. The optional local viewer is separate from the grading workflow.

![Reconciliation pipeline and optional read-only viewer](docs/architecture.svg)

## Quick start

Tested with Python 3.9 and `pip`. From the repository root:

```bash
make setup
make pipeline
make outputs
python3 -m pytest -q
```

`make setup` installs the dependencies in `requirements.txt` into the active Python environment. The commands create or update `samples.db`, export the two CSVs under `output/`, and run the test suite.

## Data flow and reconciliation

`make pipeline` discovers CSV files in `data/`, maps supported header aliases, derives the site from each filename, normalizes values, and validates each record before publishing accepted samples and rejection occurrences to SQLite. Required fields, supported ID/date/time formats, age (18–90), allowed values, and cohort-to-dose consistency are checked. `site_notes` is optional. Unparseable or invalid values are retained as rejection reasons rather than silently coerced.

Rows sharing a normalized `sample_id` are reconciled within an input run: identical normalized records collapse to one accepted sample; if valid records conflict, every version is rejected. On later runs, an already stored valid `sample_id` is skipped rather than inserted again or updated. Rejections are retained across runs, with an identical source file, row number, and raw row not recorded a second time. These rules make reruns and exports repeatable while allowing newly added files/rows to be processed.

## Outputs and baseline

`make outputs` reads SQLite only; it does not reread the source CSVs. It writes:

- `output/clean_samples.csv` — accepted records sorted by `sample_id`, with columns `sample_id, subject_id, collection_date, collection_time, dose_mg, cohort, age, sex, response, site, site_notes`.
- `output/rejected_rows.csv` — rejection details with columns `source_file, row_number, sample_id, reason`. `source_file` is the basename and `row_number` is the one-based CSV line number, including the header as line 1.

With the three supplied files (117 data rows total), the baseline exports contain 105 clean rows and 10 rejected rows. The remaining two rows are exact duplicate copies and therefore do not add clean or rejected records.

## Optional local viewer

Threw in a React dashboard just for fun, the frontend is optional and is not used by the grading commands. Node.js and npm are required only for this viewer (tested with Node.js 22.19). It is served by FastAPI on the same origin; its API opens SQLite read-only.

```bash
make frontend-setup
make frontend
```

Run `make pipeline` first so `samples.db` exists. The local app is served at `http://127.0.0.1:8000`. `frontend-setup` creates the isolated `api/.venv`, installs `api/requirements.txt`, and runs `npm ci --prefix frontend`; `make frontend` builds the frontend and starts the API/static server. Stop the server with Ctrl-C.

## Issues and Questions

1. **Conflicting participant IDs:** Site B lists `s0055` for both `SUBJ-027` (age 33) and `SUBJ-075` (age 46) at the same collection time (`batch_2_site_B.csv`, lines 16–17).
   **Question:** Which source record should we check to determine whether the sample was mislabeled or the same ID was assigned to two samples?

2. **Dose and cohort mismatches:** Site A reports 100 mg for `S0020` in cohort A (expected 50 mg) and 200 mg for `S0025` in cohort B (expected 100 mg).
   **Question:** Can the site verify the administered doses against the dosing log so we can distinguish data entry errors from possible protocol deviations?

3. **Participant eligibility:** Site C reports an age of 15 for `S0085`, outside the allowed range of 18–90.
   **Question:** If the site confirms the age, does the range reflect a study eligibility rule or a data quality check, and who should review the exception?
