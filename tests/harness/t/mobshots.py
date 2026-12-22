from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2); errs = []
    pg.goto(B + "/"); pg.wait_for_timeout(700)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    for name, url, wait in [("home", "/#home", 2500), ("servers", "/#servers", 3500), ("sites", "/#sites", 2500), ("dns", "/#dns", 3000), ("settings", "/#settings/integrations", 1500)]:
        pg.goto(B + url); pg.wait_for_timeout(wait); pg.screenshot(path=f"/tmp/t/mob-{name}.png")
    pg.goto(B + "/#dns"); pg.wait_for_timeout(2500); pg.click("#dn-add"); pg.wait_for_timeout(400); pg.screenshot(path="/tmp/t/mob-modal.png")
    print("ok"); b.close()
