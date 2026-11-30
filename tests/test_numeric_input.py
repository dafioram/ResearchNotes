"""Numbers pasted into notes or search are text even when not valid ids."""
import pytest

from app import db, markdown as md, search
from app.identifiers import MAX_ID, parse_id

FETCH = {"X-Requested-With": "fetch"}
INVALID_NUMBERS = [str(MAX_ID + 1), "12345678901234567890", "9" * 5000, "²"]


@pytest.mark.parametrize("text", INVALID_NUMBERS)
def test_large_and_nondecimal_numbers_are_searchable_text(app, client, text):
    with app.app_context():
        note = db.create_note("Identifier " + text, "2026-01-01")
        assert search.parse(text).number is None
        assert note in {r["id"] for r in db.search_notes(text)}
        assert db.lookup_notes(text)
    assert client.get("/", query_string={"q": text}).status_code == 200
    response = client.get("/api/notes/lookup", query_string={"q": text})
    assert response.status_code == 200
    assert response.json["notes"][0]["id"] == note


@pytest.mark.parametrize("number", INVALID_NUMBERS[:-1])
def test_invalid_references_save_and_remain_visible_ghosts(app, client, number, monkeypatch):
    body = f"[[{number}]]\n\nKeep all this text #kept"
    monkeypatch.setattr(db, "now_iso", lambda: "2026-01-01T00:00:00+00:00")
    response = client.post("/notes/new", data={"body": body, "sort_date": "2026-01-01"}, headers=FETCH)
    assert response.status_code == 200
    note = response.json["note_id"]
    assert md.extract_note_refs(body) == set()
    assert "note-ref-ghost" in response.json["view_html"]
    assert f"[[{number}]]" in response.json["view_html"]
    with app.app_context():
        assert db.get_note(note)["body"] == body
        target = db.create_note("Target", "2026-01-01")
        db.update_note(note, body + f"\n[[{target}]]", "2026-01-01")
    # Titles in history, graphs and backlinks must not reconvert the
    # invalid number that metadata extraction has already rejected.
    for path in ["/", "/history", f"/notes/{note}", f"/notes/{note}/preview",
                 f"/notes/{note}/fragment", f"/notes/{target}", f"/api/graph/{note}"]:
        assert client.get(path).status_code == 200, path
    monkeypatch.setattr(db, "now_iso", lambda: "2026-01-02T00:00:00+00:00")
    with app.app_context():
        saved = db.update_note(note, "Later text", "2026-01-01")
        [version] = db.note_versions(note)
    assert client.get(f"/notes/{note}/versions/{version['id']}").status_code == 200
    with app.app_context():
        assert db.restore_version(note, version["id"])
        assert db.get_note(note)["body"].startswith(f"[[{number}]]")


@pytest.mark.parametrize("text, expected", [
    (str(MAX_ID), MAX_ID), ("0", 0), ("00012", 12), ("0" * 5000 + "12", 12),
    ("١٢", 12), ("²", None), ("", None), ("-1", None), (str(MAX_ID + 1), None),
])
def test_bounded_id_parsing(text, expected):
    assert parse_id(text) == expected


@pytest.mark.parametrize("suffix", ["", "/edit", "/preview", "/fragment", "/versions"])
def test_out_of_range_note_urls_are_not_found(client, suffix):
    assert client.get(f"/notes/{MAX_ID + 1}{suffix}").status_code == 404


def test_valid_references_and_numeric_id_search_still_work(app, client):
    with app.app_context():
        target = db.create_note("Target", "2026-01-01")
        source = db.create_note(f"See [[{target}]] [[{MAX_ID}]]", "2026-01-01")
        assert md.extract_note_refs(db.get_note(source)["body"]) == {target, MAX_ID}
        assert db.search_notes(str(target))[0]["id"] == target
    assert client.get(f"/notes/{source}").status_code == 200
