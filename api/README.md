# Reconciliation API (T1)

Read-only FastAPI endpoints over `samples.db`.

## Setup (optional, isolated)

```bash
python3 -m venv api/.venv
api/.venv/bin/python -m pip install -r api/requirements.txt
```

## Run

From the repository root (after `make pipeline` creates `samples.db`):

```bash
api/.venv/bin/python -m uvicorn --app-dir . 'api.app:create_app("samples.db")' --factory --host 127.0.0.1 --port 8000
```

## Endpoints

- `GET /api/samples` — returns approved sample fields (`sample_id`, `subject_id`, `collection_date`, `collection_time`, `dose_mg`, `cohort`, `age`, `sex`, `response`, `site`, `site_notes`) in database row order.
- `GET /api/rejections` — returns approved rejection fields (`source_file`, `row_number`, `sample_id`, `reason`). Raw/internal fields are not exposed.

## Behavior

- SQLite is opened in read-only mode (`mode=ro`).
- If `samples.db` is missing, endpoints return HTTP 503 with: `Database not found. Run \`make pipeline\` to generate samples.db.`
- No grading/pipeline files are modified by the API.

## Optional check

```bash
api/.venv/bin/python -m pytest -q api/check_api.py
```
