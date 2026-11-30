import re

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser


def test_stale_tab_keeps_its_text_and_draft(page, live):
    note = live.note("Original")
    page.goto(f"/notes/{note}/edit")
    other = page.context.new_page()
    other.goto(f"{live.url}/notes/{note}/edit")
    page.fill("#body", "Saved by first tab")
    page.keyboard.press("Control+s")
    expect(page.locator("#save-status")).to_have_text(re.compile(r"^Saved"))
    other.fill("#body", "Keep this conflicting text")
    other.click("#done-btn")
    expect(other.locator("#save-status")).to_contain_text("changed in another tab")
    expect(other.locator("body")).to_have_class(re.compile(r"\bmode-edit\b"))
    expect(other.locator("#body")).to_have_value("Keep this conflicting text")
    assert live.body(note) == "Saved by first tab"
    assert "Keep this conflicting text" in other.evaluate("JSON.stringify(localStorage)")
    other.fill("#body", "Keep editing without losing the conflict explanation")
    expect(other.locator("#save-status")).to_contain_text("changed in another tab")
    other.close()
