from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1400,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(2000)
    pg.locator('.sv-side [data-sv^="esx:"]').first.click(); pg.wait_for_timeout(800)
    pg.locator(".sv-view").screenshot(path="/tmp/t/nics.png")
    pg.locator('.sv-side [data-sv^="cl:"]').first.click(); pg.wait_for_timeout(800)
    pg.locator(".sv-view").screenshot(path="/tmp/t/nics-cl.png")
    print("details left:", pg.locator(".nics details").count(), "nics blocks:", pg.locator(".sv-view .nics").count(), "errs", errs)
