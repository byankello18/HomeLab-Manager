from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B + "/"); pg.wait_for_timeout(700)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    shots = [("home", "/#home", 2500), ("servers", "/#servers", 3500), ("sites", "/#sites", 2500), ("dns", "/#dns", 3000), ("settings", "/#settings", 1500), ("settings-int", "/#settings/integrations", 1500)]
    for name, url, wait in shots:
        pg.goto(B + url); pg.wait_for_timeout(wait); pg.screenshot(path=f"/tmp/t/m2-{name}.png")
    pg.goto(B + "/#servers"); pg.wait_for_timeout(2500)
    if pg.locator("[data-m-attn]").count(): pg.click("[data-m-attn]"); pg.wait_for_timeout(400)
    pg.screenshot(path="/tmp/t/m2-servers-open.png")
    pg.goto(B + "/#dns"); pg.wait_for_timeout(2500); pg.click("#dn-add"); pg.wait_for_timeout(500); pg.screenshot(path="/tmp/t/m2-modal.png")
    pg.locator("#dn-rec-modal [data-close]").click(); pg.wait_for_timeout(300)
    pg.click("#dn-search-btn"); pg.wait_for_timeout(300); print("search visible:", pg.locator("#dn-search").is_visible())
    pg.goto(B + "/#settings"); pg.wait_for_timeout(1200); pg.locator("[data-stab=dns]").click(); pg.wait_for_timeout(800)
    print("section shown:", pg.locator('section[data-tab="dns"]').is_visible(), "| back:", pg.locator("#settings-back").inner_text(), "| title:", pg.locator("#sp-title").inner_text())
    pg.click("#settings-back"); pg.wait_for_timeout(600); print("hash after back:", pg.evaluate("location.hash"), "| list:", pg.locator("#snav").is_visible())
    pg.click("#settings-back"); pg.wait_for_timeout(600); print("hash after 2nd back:", pg.evaluate("location.hash"))
    # confirm sheet
    pg.goto(B + "/#dns"); pg.wait_for_timeout(2500); pg.locator("tr.dn-row").first.click(); pg.wait_for_timeout(400)
    print("errors:", errs); b.close()
