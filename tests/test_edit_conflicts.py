"""Stale saves must never replace a newer revision, even in the same second."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from app import create_app, db

FETCH = {"X-Requested-With": "fetch"}


@pytest.mark.parametrize("headers", [FETCH, {}])
def test_stale_save_preserves_saved_note_and_rejected_text(app, client, headers):
    with app.app_context():
        note = db.create_note("Original", "2026-01-01")
    data = {"body": "First tab #kept", "sort_date": "2026-01-01", "revision": "0"}
    assert client.post(f"/notes/{note}/edit", data=data, headers=headers).status_code in (200, 302)
    data["body"] = "Second tab #rejected"
    response = client.post(f"/notes/{note}/edit", data=data, headers=headers)
    assert response.status_code == 409
    if headers:
        assert response.json["conflict"] is True
    else:
        assert b"Second tab #rejected" in response.data
        assert b'id="revision" name="revision"' in response.data
        assert b'value="0"' in response.data
    with app.app_context():
        assert db.get_note(note)["body"] == "First tab #kept"
        assert db.get_note(note)["revision"] == 1
        assert {r["name"] for r in db.get_labels_with_counts()} == {"kept"}


@pytest.mark.parametrize("revision", [None, "", "bad", "-1", "9" * 100])
def test_missing_or_invalid_revision_cannot_bypass_conflicts(app, client, revision):
    with app.app_context():
        note = db.create_note("Original", "2026-01-01")
    data = {"body": "Unprotected", "sort_date": "2026-01-01"}
    if revision is not None:
        data["revision"] = revision
    assert client.post(f"/notes/{note}/edit", data=data, headers=FETCH).status_code == 409
    with app.app_context():
        assert db.get_note(note)["body"] == "Original"


def test_simultaneous_saves_have_exactly_one_winner(app, monkeypatch):
    monkeypatch.setattr(db, "now_iso", lambda: "2026-01-01T00:00:00+00:00")
    with app.app_context():
        note = db.create_note("Original", "2026-01-01")
    barrier = Barrier(2)

    def save(body):
        with app.app_context():
            barrier.wait(timeout=5)
            return db.update_note(note, body, "2026-01-01", expected_revision=0)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(save, ["First", "Second"]))
    assert sum(result is not None for result in results) == 1
    winner = next(result for result in results if result is not None)
    with app.app_context():
        assert db.get_note(note)["body"] == winner["body"]
        assert db.get_note(note)["revision"] == 1


def test_bad_date_does_not_refresh_a_stale_form_revision(app, client):
    with app.app_context():
        note = db.create_note("Original", "2026-01-01")
        db.update_note(note, "Newer", "2026-01-01")
    response = client.post(f"/notes/{note}/edit", data={"body": "Stale", "sort_date": "", "revision": "0"})
    assert response.status_code == 400
    assert b'value="0"' in response.data


def test_old_database_gets_revision_without_changing_existing_notes(tmp_path):
    path = tmp_path / "notes.db"
    schema = Path(__file__).resolve().parents[1] / "schema.sql"
    old_schema = "\n".join(line for line in schema.read_text().splitlines() if "revision    INTEGER" not in line)
    with sqlite3.connect(path) as conn:
        conn.executescript(old_schema)
        conn.execute("INSERT INTO notes (body, sort_date, created_at, updated_at) VALUES (?, ?, ?, ?)",
                     ("Legacy", "2026-01-01", "2026-01-01T00:00:00+00:00", "2026-01-01T00:00:00+00:00"))
    config = {"TESTING": True, "DATABASE_PATH": str(path), "UPLOAD_DIR": str(tmp_path / "uploads")}
    app = create_app(config)
    with app.app_context():
        assert db.get_note(1)["revision"] == 0
        assert db.search_notes("Legacy")[0]["body"] == "Legacy"
        saved = db.update_note(1, "Updated", "2026-01-01", expected_revision=0)
        assert saved["revision"] == 1
        db.update_note(1, "Again", "2026-01-01", expected_revision=1)
        assert saved["body"] == "Updated" and saved["revision"] == 1
    app = create_app(config)
    with app.app_context():
        assert db.get_note(1)["revision"] == 2
