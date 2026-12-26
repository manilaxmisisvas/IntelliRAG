"""Run against the local dev servers with a fresh browser profile, without cloud calls."""

from pathlib import Path

from playwright.sync_api import expect, sync_playwright

out = Path(".local")
out.mkdir(exist_ok=True)
with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.set_default_timeout(7000)
    page.on("pageerror", lambda e: print("BROWSER ERROR", e))
    page.on("response", lambda r: print(r.status, r.url) if r.status >= 400 else None)
    page.goto("http://localhost:5173", wait_until="networkidle")
    page.screenshot(path=str(out / "desktop.png"))
    page.get_by_text("Summarize", exact=True).click()
    expect(page.locator("textarea")).to_have_value(
        "Summarize the key takeaways from my documents."
    )
    page.get_by_label("Send question").click()
    expect(page.get_by_role("alert")).to_contain_text("Upload a document first")
    page.locator(".themes button").nth(1).click()
    page.wait_for_timeout(500)
    page.reload(wait_until="networkidle")
    expect(page.locator("html")).to_have_class("dark")
    page.get_by_label("Options for", exact=False).first.click()
    page.get_by_text("Rename", exact=True).click()
    page.locator(".rename").fill("Research notes")
    page.get_by_text("Save", exact=True).click()
    expect(page.locator(".chatrow")).to_contain_text("Research notes")
    page.get_by_label("Options for Research notes").click()
    page.get_by_text("Pin", exact=True).click()
    expect(page.get_by_text("Pinned", exact=True)).to_be_visible()
    page.get_by_text("Document library", exact=False).first.click()
    expect(page.get_by_text("Your library is empty")).to_be_visible()
    page.keyboard.press("Escape")
    page.get_by_label("Options for Research notes").click()
    page.get_by_text("Delete", exact=True).click()
    page.get_by_text("Delete permanently").click()
    expect(page.get_by_text("Ask your documents", exact=True)).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="networkidle")
    page.screenshot(path=str(out / "mobile.png"))
    assert page.evaluate("document.body.scrollWidth<=innerWidth")
    page.get_by_label("Open sidebar").click()
    page.locator(".themes button").first.click()
    browser.close()
    print("Browser checks passed")
