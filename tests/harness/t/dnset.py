from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1400, "height": 1000})
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1200)
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.wait_for_timeout(1500)
    pg.locator("#di-dc-cmd").scroll_into_view_if_needed(); pg.click("#di-dc-test"); pg.wait_for_timeout(200)
    pg.screenshot(path="/tmp/t/dn-dcset.png"); b.close()
