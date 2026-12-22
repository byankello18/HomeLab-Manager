from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B + "/"); pg.wait_for_timeout(700)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2000)
    print("VT support:", pg.evaluate("!!document.startViewTransition"))
    pg.goto(B + "/#servers"); pg.wait_for_timeout(3000)
    pg.locator(".m-row").nth(1).click(); pg.wait_for_timeout(140); pg.screenshot(path="/tmp/t/vt-mid-forward.png")
    pg.wait_for_timeout(500); print("detail:", pg.locator(".m-detail-card").count(), "| vt attr:", pg.evaluate("document.documentElement.dataset.vt || ''"))
    pg.click("[data-m-back]"); pg.wait_for_timeout(140); pg.screenshot(path="/tmp/t/vt-mid-back.png"); pg.wait_for_timeout(600)
    print("back to list:", pg.locator(".m-row").count())
    pg.click('[data-apptab="dns"]'); pg.wait_for_timeout(140); pg.screenshot(path="/tmp/t/vt-mid-tab.png"); pg.wait_for_timeout(800)
    print("on dns:", pg.evaluate("location.hash"), pg.locator("#dns-view").is_visible())
    pg.click('[data-apptab="home"]'); pg.wait_for_timeout(800); print("home:", pg.locator("#home-view").is_visible(), repr(pg.evaluate("location.hash")))
    pg.click("#settings-btn"); pg.wait_for_timeout(800); print("settings list:", pg.locator("#snav").is_visible())
    pg.locator("[data-stab=users]").click(); pg.wait_for_timeout(800); print("users:", pg.locator('section[data-tab="users"]').is_visible())
    pg.click("#settings-back"); pg.wait_for_timeout(800); pg.click("#settings-back"); pg.wait_for_timeout(800)
    print("left settings:", repr(pg.evaluate("location.hash")), pg.locator("#home-view").is_visible())
    print("errors:", errs); b.close()
