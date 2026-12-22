from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    pg = b.new_page(viewport={"width": 412, "height": 900}, device_scale_factor=2, is_mobile=True, has_touch=True); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(500)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1000)
    pg.goto("http://127.0.0.1:8099/#dns"); pg.wait_for_timeout(2000)
    pg.screenshot(path="/tmp/t/pk-bar.png", clip={"x":0,"y":0,"width":412,"height":300})
    pg.click("#dn-pick"); pg.wait_for_timeout(400); pg.screenshot(path="/tmp/t/pk-sheet.png")
    pg.click("[data-dp-hid]"); pg.wait_for_timeout(300); pg.screenshot(path="/tmp/t/pk-sheet2.png")
    pg.locator(".dp-hid [data-dp]").first.click(); pg.wait_for_timeout(500)
    print("now:", pg.locator("#dn-pick").inner_text())
    pg.click("#dn-pick"); pg.wait_for_timeout(300); print("hidden open:", not pg.locator(".dp-hid").get_attribute("hidden") is not None)
    pg.locator("[data-dp=aliases]").click(); pg.wait_for_timeout(300); print("now:", pg.locator("#dn-pick").inner_text())
    print("errors:", errs); b.close()
