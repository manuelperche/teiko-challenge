"""FastAPI app for read-only reconciliation data access."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles


SAMPLE_FIELDS = (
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

REJECTION_FIELDS = (
    "source_file",
    "row_number",
    "sample_id",
    "reason",
)

MISSING_DB_MESSAGE = "Database not found. Run `make pipeline` to generate samples.db."


def create_app(db_path: str | Path, static_dir: str | Path | None = None) -> FastAPI:
    """Create the API app bound to a SQLite database path."""
    database_path = Path(db_path)
    app = FastAPI(title="Teiko Reconciliation API", version="0.1.0")

    @app.get("/api/samples")
    def list_samples() -> list[dict[str, Any]]:
        rows = _read_rows(
            database_path,
            """
            SELECT sample_id, subject_id, collection_date, collection_time, dose_mg,
                   cohort, age, sex, response, site, site_notes
            FROM samples
            ORDER BY rowid
            """,
            SAMPLE_FIELDS,
        )
        return rows

    @app.get("/api/rejections")
    def list_rejections() -> list[dict[str, Any]]:
        rows = _read_rows(
            database_path,
            """
            SELECT source_file, row_number, sample_id, reason
            FROM rejection_occurrences
            ORDER BY rowid
            """,
            REJECTION_FIELDS,
        )
        return rows

    if static_dir is not None:
        dist_path = Path(static_dir)
        if dist_path.is_dir():
            # Mount static files after API routes so /api/* remains API-owned.
            app.mount("/", StaticFiles(directory=dist_path, html=True), name="frontend")

    return app


def _read_rows(
    database_path: Path,
    query: str,
    fields: tuple[str, ...],
) -> list[dict[str, Any]]:
    connection = _open_read_only_connection(database_path)
    try:
        cursor = connection.execute(query)
        records = cursor.fetchall()
    except sqlite3.OperationalError as err:
        raise HTTPException(status_code=503, detail=_db_error_message(err)) from err
    finally:
        connection.close()

    return [dict(zip(fields, record)) for record in records]


def _open_read_only_connection(database_path: Path) -> sqlite3.Connection:
    if not database_path.exists():
        raise HTTPException(status_code=503, detail=MISSING_DB_MESSAGE)

    db_uri = f"{database_path.resolve().as_uri()}?mode=ro"
    try:
        return sqlite3.connect(db_uri, uri=True)
    except sqlite3.OperationalError as err:
        if not database_path.exists():
            raise HTTPException(status_code=503, detail=MISSING_DB_MESSAGE) from err
        raise HTTPException(status_code=503, detail=_db_error_message(err)) from err


def _db_error_message(err: sqlite3.OperationalError) -> str:
    message = str(err).lower()
    if "unable to open database file" in message:
        return MISSING_DB_MESSAGE
    if "no such table" in message:
        return "Database schema is not ready. Run `make pipeline` to generate samples.db."
    return "Database is unavailable."
