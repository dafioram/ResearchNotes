"""Finish editing only after every outstanding save has settled."""
import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


@pytest.mark.parametrize("action", ["done", "view", "cancel"])
def test_finishing_waits_for_pending_save(page, live, action):
    note = live.note("Original")
    held = []

    def hold_first_post(route):
        if route.request.method == "POST" and not held:
            held.append(route)
        else:
            route.continue_()

    page.route(f"**/notes/{note}/edit", hold_first_post)
    page.goto(f"/notes/{note}/edit")
    page.fill("#body", "First save")
    page.keyboard.press("Control+s")
    expect(page.locator("#save-status")).to_have_text("Saving…")
    page.fill("#body", "Latest text")
    page.fill("#sort_date", "2026-02-03")
    page.on("dialog", lambda d: d.accept())
    if action == "view":
        page.click('.mode-switch label:has(input[value="view"])')
    else:
        page.click(f"#{action}-btn")
    expect(page.locator("#body")).to_have_attribute("readonly", "")
    # The original request reaches the server only after Done/Cancel.
    held[0].fulfill(response=held[0].fetch())
    expect(page.locator("body")).to_have_class(re.compile(r"\bmode-view\b"))
    expected = "Original" if action == "cancel" else "Latest text"
    assert live.body(note) == expected
    expect(page.locator("#view-pane")).to_contain_text(expected)
    with live.app.app_context():
        from app import db
        assert db.get_note(note)["sort_date"] == ("2026-01-01" if action == "cancel" else "2026-02-03")


def test_done_during_first_save_keeps_latest_text_without_duplicate(page, live):
    held = []
    page.route("**/notes/new", lambda r: held.append(r) if r.request.method == "POST" else r.continue_())
    page.goto("/notes/new")
    page.fill("#body", "First save")
    page.keyboard.press("Control+s")
    expect(page.locator("#save-status")).to_have_text("Saving…")
    page.fill("#body", "Latest text")
    page.click("#done-btn")
    held[0].fulfill(response=held[0].fetch())
    expect(page).to_have_url(re.compile(r"/$"))
    [note] = live.note_ids()
    assert live.body(note) == "Latest text"


def test_failed_pending_save_does_not_discard_text_on_cancel(page, live):
    note = live.note("Original")
    held = []
    page.route(f"**/notes/{note}/edit", lambda r: held.append(r) if r.request.method == "POST" else r.continue_())
    page.goto(f"/notes/{note}/edit")
    page.fill("#body", "Keep if the request fails")
    page.keyboard.press("Control+s")
    expect(page.locator("#save-status")).to_have_text("Saving…")
    page.on("dialog", lambda d: d.accept())
    page.click("#cancel-btn")
    held[0].abort()
    expect(page.locator("#save-status")).to_contain_text("Couldn’t reach the app")
    expect(page.locator("body")).to_have_class(re.compile(r"\bmode-edit\b"))
    expect(page.locator("#body")).to_have_value("Keep if the request fails")
    expect(page.locator("#body")).not_to_have_attribute("readonly", "")
    assert live.body(note) == "Original"
