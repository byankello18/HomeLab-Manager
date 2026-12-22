from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1400,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#settings/intervals"); pg.reload(); pg.wait_for_timeout(1500)
    pg.select_option("#iv-vms", "5"); pg.select_option("#iv-ups", "10"); pg.click("#iv-save"); pg.wait_for_timeout(800)
    pg.locator('section[data-tab="intervals"]').screenshot(path="/tmp/t/iv.png")
    print("errs", errs)
