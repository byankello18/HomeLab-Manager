from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B + "/"); pg.wait_for_timeout(700)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto(B + "/#servers"); pg.wait_for_timeout(3500)
    print("rows:", pg.locator(".m-row").count(), "| vs row:", pg.locator(".m-vs").count())
    pg.screenshot(path="/tmp/t/m3-servers.png")
    pg.locator(".m-row").first.click(); pg.wait_for_timeout(500); print("opened cards:", pg.locator(".m-open-card").count())
    pg.screenshot(path="/tmp/t/m3-servers-open.png")
    pg.locator(".m-open-card [data-toggle]").first.click(); pg.wait_for_timeout(400); print("after close:", pg.locator(".m-open-card").count())
    pg.click(".m-vs"); pg.wait_for_timeout(500); print("vs open:", pg.locator(".infra").count()); pg.screenshot(path="/tmp/t/m3-vs.png")
    pg.locator("[data-vs-toggle]").first.click(); pg.wait_for_timeout(400); print("vs closed again:", pg.locator(".m-vs").count())
    for n, u in (("home", "/#home"), ("dns", "/#dns")):
        pg.goto(B + u); pg.wait_for_timeout(3000); pg.screenshot(path=f"/tmp/t/m3-{n}.png")
    pg.click("#dn-add"); pg.wait_for_timeout(500); pg.screenshot(path="/tmp/t/m3-modal.png")
    print("errors:", errs); b.close()
