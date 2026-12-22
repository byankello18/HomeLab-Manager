from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1400,"height":1000}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.reload(); pg.wait_for_timeout(1500)
    pg.click("#v-howto-link"); pg.click(".v-perms summary"); pg.wait_for_timeout(300)
    pg.locator("#integ-vcenter").screenshot(path="/tmp/t/vperm.png"); print("errs", errs)
