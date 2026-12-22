from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        pg=b.new_page(viewport={"width":W,"height":1400})
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        pg.goto("http://127.0.0.1:8099/#settings/backup"); pg.reload(); pg.wait_for_timeout(3000)
        if W > 400:
            pg.click("#ab-test"); pg.wait_for_timeout(1500)
        el = pg.locator('section[data-tab="backup"]'); box = el.bounding_box()
        pg.screenshot(path=f"/tmp/t/bk-{W}.png", clip={"x":box["x"],"y":box["y"],"width":box["width"],"height":box["height"]})
        print(W, errs)
