"""Recovery drafts belong to individual pages, including unsaved notes."""
import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.browser

DRAFTS = """() => Object.keys(localStorage).filter(k => k.startsWith('rn-draft:'))
    .map(k => ({key: k, ...JSON.parse(localStorage.getItem(k))}))"""


def test_clean_tab_cannot_clear_another_tabs_draft(page, live):
    note = live.note("Original")
    page.goto(f"/notes/{note}/edit")
    clean = page.context.new_page()
    clean.goto(f"{live.url}/notes/{note}")
    page.route(f"**/notes/{note}/edit", lambda r: r.abort() if r.request.method == "POST" else r.continue_())
    page.fill("#body", "Only recovery copy")
    page.wait_for_function("() => Object.values(localStorage).some(v => v.includes('Only recovery copy'))")
    clean.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    clean.close()
    assert [d["body"] for d in page.evaluate(DRAFTS)] == ["Only recovery copy"]


def test_two_new_notes_have_independent_drafts_and_recovery(page, live):
    page.goto("/notes/new")
    other = page.context.new_page()
    other.goto(f"{live.url}/notes/new")
    page.fill("#body", "First unsaved idea")
    other.fill("#body", "Second unsaved idea")
    page.wait_for_function("() => Object.keys(localStorage).filter(k => k.startsWith('rn-draft:new:')).length === 2")
    assert {d["body"] for d in page.evaluate(DRAFTS)} == {"First unsaved idea", "Second unsaved idea"}
    page.close(run_before_unload=False)
    other.close(run_before_unload=False)
    recovery = other.context.new_page()
    recovery.goto(f"{live.url}/notes/new")
    expect(recovery.locator(".draft-banner")).to_have_count(2)
    recovery.locator(".draft-banner").filter(has_text="First unsaved idea").get_by_role("button", name="Restore").click()
    recovery.keyboard.press("Control+s")
    expect(recovery.locator("#save-status")).to_contain_text("Saved")
    assert [live.body(n) for n in live.note_ids()] == ["First unsaved idea"]
    assert [d["body"] for d in recovery.evaluate(DRAFTS)] == ["Second unsaved idea"]
    recovery.close()


def test_legacy_draft_can_be_restored_without_touching_another_copy(page, live):
    page.goto("/")
    page.evaluate("""() => {
      localStorage.setItem('rn-draft:new', JSON.stringify({body:'Legacy idea', sort_date:'2026-01-01', base:'', at:Date.now()}));
      localStorage.setItem('rn-draft:new:other', JSON.stringify({body:'Other idea', sort_date:'2026-01-01', base:'', at:Date.now()}));
    }""")
    page.goto("/notes/new")
    page.locator(".draft-banner").filter(has_text="Legacy idea").get_by_role("button", name="Restore").click()
    expect(page.locator("#body")).to_have_value("Legacy idea")
    assert page.evaluate("localStorage.getItem('rn-draft:new')") is None
    assert page.evaluate("localStorage.getItem('rn-draft:new:other')") is not None


def test_discard_does_not_remove_a_draft_updated_by_its_owner(page, live):
    page.goto("/")
    page.evaluate("localStorage.setItem('rn-draft:new:owner', JSON.stringify({body:'Older', base:'', at:Date.now()}))")
    page.goto("/notes/new")
    page.evaluate("localStorage.setItem('rn-draft:new:owner', JSON.stringify({body:'Updated elsewhere', base:'', at:Date.now()}))")
    page.locator(".draft-banner").get_by_role("button", name="Discard").click()
    assert "Updated elsewhere" in page.evaluate("localStorage.getItem('rn-draft:new:owner')")


def test_cancelled_new_note_does_not_reappear_as_a_draft(page, live):
    page.goto("/notes/new")
    page.fill("#body", "Discard this")
    page.wait_for_function("() => Object.keys(localStorage).some(k => k.startsWith('rn-draft:new:'))")
    page.on("dialog", lambda d: d.accept())
    page.click("#cancel-btn")
    expect(page).to_have_url(f"{live.url}/")
    assert page.evaluate(DRAFTS) == []
