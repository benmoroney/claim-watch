"""Run the real email lookup in a real browser, with the address from the provider's docs.

Needs: pip install playwright (only for this check), Google Chrome, and a built site on port 8000.
"""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(channel="chrome")
    page = browser.new_page()
    page.on("console", lambda m: print("GOT console", m.text[:200]) if m.type == "error" else None)
    page.goto("http://127.0.0.1:8000/")
    page.wait_for_selector('#count:has-text("open right")')
    page.click('[data-go=states]')
    page.click("#next")
    page.click("#next")
    page.fill("#email", "test@example.com")
    page.click("#email-go")
    page.wait_for_selector("#email-result button, #email-result p:not(:has-text('Checking'))", timeout=30000)
    text = page.inner_text("#email-result")
    print("GOT", text.replace("\n", " "))
    assert text.startswith("Found in"), "the lookup did not return breaches"
    assert "@" not in page.evaluate("localStorage.getItem('claimwatch.v1')"), "the email was saved"
    browser.close()
