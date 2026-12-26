"""Opt-in direct PDF upload in Chrome using the configured local services."""

import time

from playwright.sync_api import expect, sync_playwright

with sync_playwright() as pw:
    browser = pw.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page()
    page.set_default_timeout(60000)
    page.set_content(
        "<p>The Orion museum has exactly 82 historic cameras in the main gallery.</p>"
    )
    pdf = page.pdf()
    page.goto("http://localhost:5173", wait_until="networkidle")
    headers = {
        "X-Session-ID": page.evaluate("localStorage.getItem('intellirag.session')")
    }
    base = "http://localhost:5173/api/v1/"
    api = page.request
    # This fresh Playwright context owns only the test document and test conversation.
    assert api.get(base + "documents", headers=headers).json() == []
    assert api.get(base + "conversations", headers=headers).json() == []
    try:
        with page.expect_response("**/api/v1/documents/upload") as response:
            page.locator("input[type=file]").set_input_files(
                {"name": "Gallery.pdf", "mimeType": "application/pdf", "buffer": pdf}
            )
        assert response.value.status == 202, response.value.status
        print("Direct PDF upload accepted")
        expect(page.locator(".chips")).to_contain_text("completed", timeout=90000)
        print("Indexing completed")
        page.wait_for_timeout(3500)
        page.get_by_label("Question", exact=True).fill(
            "How many historic cameras are in the main gallery of the Orion museum?"
        )
        page.get_by_label("Send question").click()
        expect(page.locator(".source")).to_contain_text("Gallery.pdf", timeout=90000)
        expect(page.locator(".prose")).to_contain_text("82")
        print("Cited answer verified")
        page.reload(wait_until="networkidle")
        expect(page.locator(".source")).to_contain_text("Gallery.pdf")
        print("Citation restored after reload")
    finally:
        for item in api.get(base + "conversations", headers=headers).json():
            assert api.delete(base + "conversations/" + item["id"], headers=headers).ok
        for item in api.get(base + "documents", headers=headers).json():
            assert api.delete(base + "documents/" + item["id"], headers=headers).ok
        for _ in range(4):
            if api.get(base + "documents", headers=headers).json() == []:
                break
            api.post(base + "jobs/next", headers=headers)
            time.sleep(1)
        assert api.get(base + "documents", headers=headers).json() == []
        print("Test records removed")
        browser.close()
