from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    pg = b.new_page(viewport={"width": 1400, "height": 900}); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(500)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1000)
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.wait_for_timeout(1500)
    print("host field:", pg.input_value("#ups-host"), "| name:", pg.input_value("#ups-name"), "| remove shown:", pg.is_visible("#ups-remove"))
    pg.click("#ups-test"); pg.wait_for_timeout(1200); print("test:", pg.inner_text("#ups-msg"))
    pg.locator("#ups-host").scroll_into_view_if_needed(); pg.screenshot(path="/tmp/t/ups-set.png")
    print("errors:", errs); b.close()
