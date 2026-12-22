from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    pg = b.new_page(viewport={"width": 1400, "height": 900}); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(500)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1000)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(2000)
    print("bar:", pg.inner_text(".ups-name b"))
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.wait_for_timeout(1500)
    print("field:", pg.input_value("#ups-label"), "| placeholder:", pg.get_attribute("#ups-label","placeholder"))
    pg.fill("#ups-label", ""); pg.click("#ups-save"); pg.wait_for_timeout(1500)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(2000); print("bar after clearing:", pg.inner_text(".ups-name b"))
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.wait_for_timeout(1200)
    pg.locator("#ups-label").scroll_into_view_if_needed(); pg.screenshot(path="/tmp/t/ups-label.png")
    print("errors:", errs); b.close()
