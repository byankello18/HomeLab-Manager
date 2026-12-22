from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1400, "height": 900})
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    for n in ("servers", "dns", "settings/integrations"):
        pg.goto("http://127.0.0.1:8099/#" + n); pg.wait_for_timeout(3000); pg.screenshot(path=f"/tmp/t/desk-{n.split('/')[0]}.png")
    pg.goto("http://127.0.0.1:8099/#dns"); pg.wait_for_timeout(2500); pg.click("#dn-add"); pg.wait_for_timeout(400); pg.screenshot(path="/tmp/t/desk-modal.png")
    b.close()
