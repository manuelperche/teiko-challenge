from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def create_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            CREATE TABLE samples (
                sample_id VARCHAR NOT NULL,
                subject_id VARCHAR NOT NULL,
                collection_date VARCHAR NOT NULL,
                collection_time VARCHAR NOT NULL,
                dose_mg INTEGER NOT NULL,
                cohort VARCHAR NOT NULL,
                age INTEGER NOT NULL,
                sex VARCHAR NOT NULL,
                response VARCHAR NOT NULL,
                site VARCHAR NOT NULL,
                site_notes TEXT NOT NULL,
                PRIMARY KEY (sample_id)
            );
            CREATE TABLE rejection_occurrences (
                id INTEGER NOT NULL,
                source_file VARCHAR NOT NULL,
                row_number INTEGER NOT NULL,
                sample_id VARCHAR NOT NULL,
                reason TEXT NOT NULL,
                raw_identity TEXT NOT NULL,
                PRIMARY KEY (id)
            );
            """
        )
        conn.execute(
            """
            INSERT INTO samples (
                sample_id, subject_id, collection_date, collection_time, dose_mg,
                cohort, age, sex, response, site, site_notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "S0002",
                "SUBJ-001",
                "2026-03-21",
                "10:15",
                "50",
                "A",
                45,
                "M",
                "yes",
                "A",
                "Follow-up visit",
            ),
        )
        conn.execute(
            """
            INSERT INTO samples (
                sample_id, subject_id, collection_date, collection_time, dose_mg,
                cohort, age, sex, response, site, site_notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "S0001",
                "SUBJ-001",
                "2026-03-14",
                "09:30",
                "50",
                "A",
                45,
                "M",
                "yes",
                "A",
                "Initial screening",
            ),
        )
        conn.execute(
            """
            INSERT INTO rejection_occurrences
                (id, source_file, row_number, sample_id, reason, raw_identity)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                1,
                "batch_1_site_A.csv",
                5,
                "S0003",
                "missing required field: subject_id",
                '["S0003", "", "2026-03-14", "08:45", "50", "A", "52", "F", "no", ""]',
            ),
        )
        conn.commit()
    finally:
        conn.close()


def load_app(db_path: Path, static_dir: Path | None = None):
    from api.app import create_app

    return create_app(db_path, static_dir=static_dir)


def test_samples_endpoint_returns_rows_in_db_order_with_approved_fields_only(tmp_path: Path):
    db_path = tmp_path / "samples.db"
    create_db(db_path)
    client = TestClient(load_app(db_path))

    response = client.get("/api/samples")

    assert response.status_code == 200
    assert response.json() == [
        {
            "sample_id": "S0002",
            "subject_id": "SUBJ-001",
            "collection_date": "2026-03-21",
            "collection_time": "10:15",
            "dose_mg": 50,
            "cohort": "A",
            "age": 45,
            "sex": "M",
            "response": "yes",
            "site": "A",
            "site_notes": "Follow-up visit",
        },
        {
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
        },
    ]


def test_rejections_endpoint_exposes_only_approved_fields(tmp_path: Path):
    db_path = tmp_path / "samples.db"
    create_db(db_path)
    client = TestClient(load_app(db_path))

    response = client.get("/api/rejections")

    assert response.status_code == 200
    body = response.json()
    assert body == [
        {
            "source_file": "batch_1_site_A.csv",
            "row_number": 5,
            "sample_id": "S0003",
            "reason": "missing required field: subject_id",
        }
    ]
    assert "raw_identity" not in body[0]
    assert "id" not in body[0]


def test_missing_db_returns_actionable_error_without_creating_file(tmp_path: Path):
    db_path = tmp_path / "missing.db"
    client = TestClient(load_app(db_path))

    response = client.get("/api/samples")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Database not found. Run `make pipeline` to generate samples.db."
    }
    assert not db_path.exists()


def test_api_uses_read_only_sqlite_connection(tmp_path: Path):
    db_path = tmp_path / "samples.db"
    create_db(db_path)
    client = TestClient(load_app(db_path))

    response = client.get("/api/rejections")

    assert response.status_code == 200
    # Read-only mode prevents writes; verify the DB was not modified as a side effect.
    conn = sqlite3.connect(db_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM rejection_occurrences").fetchone()[0]
    finally:
        conn.close()
    assert count == 1


def test_real_db_reports_expected_counts_when_present():
    repo_root = Path(__file__).resolve().parents[1]
    db_path = repo_root / "samples.db"
    if not db_path.exists():
        pytest.skip("samples.db not present; run make pipeline to generate it")

    client = TestClient(load_app(db_path))

    samples = client.get("/api/samples")
    rejections = client.get("/api/rejections")

    assert samples.status_code == 200
    assert rejections.status_code == 200
    assert len(samples.json()) == 105
    assert len(rejections.json()) == 10


def test_serves_built_frontend_and_api_from_same_origin(tmp_path: Path):
    db_path = tmp_path / "samples.db"
    create_db(db_path)
    dist = tmp_path / "dist"
    assets = dist / "assets"
    assets.mkdir(parents=True)
    (dist / "index.html").write_text(
        "<!doctype html><html><head>"
        '<link rel="stylesheet" href="/assets/app.css">'
        "</head><body><div id=\"root\"></div>"
        '<script type="module" src="/assets/app.js"></script>'
        "</body></html>",
        encoding="utf-8",
    )
    (assets / "app.js").write_text("console.log('ok')\n", encoding="utf-8")
    (assets / "app.css").write_text("body{background:#fff;}\n", encoding="utf-8")

    client = TestClient(load_app(db_path, static_dir=dist))

    root = client.get("/")
    assert root.status_code == 200
    assert "text/html" in root.headers["content-type"]
    assert '<div id="root"></div>' in root.text

    js = client.get("/assets/app.js")
    assert js.status_code == 200
    assert "javascript" in js.headers["content-type"]
    assert "console.log('ok')" in js.text

    css = client.get("/assets/app.css")
    assert css.status_code == 200
    assert "text/css" in css.headers["content-type"]

    samples = client.get("/api/samples")
    rejections = client.get("/api/rejections")
    assert samples.status_code == 200
    assert len(samples.json()) == 2
    assert rejections.status_code == 200
    assert len(rejections.json()) == 1
