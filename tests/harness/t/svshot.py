from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    def login(pg):
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(500)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1000)
    pg = b.new_page(viewport={"width": 1440, "height": 1000}); pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg); pg.evaluate("localStorage.removeItem('homelabmgr-sv-sel')")
    pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(3500)
    pg.screenshot(path="/tmp/t/sv-health.png", full_page=True)
    print("units:", pg.locator(".sv-unit").all_inner_texts()[:8])
    print("issues:", pg.locator(".sv-issue").count(), "| vms:", pg.locator(".sv-vm").count())
    for key, fn in (("esx:", "sv-host"), ("cl:", "sv-cluster"), ("tn:", "sv-tn"), ("ups", "sv-ups")):
        loc = pg.locator(f'.sv-unit[data-sv^="{key}"]').first
        if loc.count(): loc.click(); pg.wait_for_timeout(600); pg.screenshot(path=f"/tmp/t/{fn}.png", full_page=True); print(fn, "ok")
    pg.locator(".sv-vm").first.click(); pg.wait_for_timeout(600); pg.screenshot(path="/tmp/t/sv-vm.png", full_page=True)
    pg.click('[data-sv=""]'); pg.wait_for_timeout(400); print("back to health:", pg.locator(".sv-health").count())
    pg.close()
    pg = b.new_page(viewport={"width": 412, "height": 900}, device_scale_factor=2, is_mobile=True, has_touch=True); pg.on("pageerror", lambda e: errs.append(str(e)))
    login(pg); pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(3500)
    pg.screenshot(path="/tmp/t/sv-m.png", full_page=True)
    r = pg.locator('.sv-mrow[data-m-open^="esx:"]').first
    if r.count(): r.click(); pg.wait_for_timeout(900); print("phone page:", pg.inner_text("#mob-title")); pg.screenshot(path="/tmp/t/sv-m-host.png", full_page=True)
    pg.go_back(); pg.wait_for_timeout(700)
    r = pg.locator('.sv-mrow[data-m-open^="tn:"]').first
    if r.count(): r.click(); pg.wait_for_timeout(900); print("phone tn:", pg.inner_text("#mob-title"))
    print("errors:", errs); b.close()
