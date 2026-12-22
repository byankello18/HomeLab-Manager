import sys
from playwright.sync_api import sync_playwright
tag = sys.argv[1]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        pg=b.new_page(viewport={"width":W,"height":1000})
        errs=[]; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(3000)
        if W > 400:
            pg.screenshot(path=f"/tmp/t/ab-top-{tag}.png", clip={"x":0,"y":0,"width":500,"height":60})
            pg.click("#about-btn")
        else:
            pg.evaluate("openAbout()")
        pg.wait_for_timeout(2500)
        for d in pg.locator("#ab-gh details").all(): d.evaluate("e => e.open = true")
        pg.wait_for_timeout(300)
        box = pg.locator("#about-modal .modal-box").bounding_box()
        pg.locator("#about-modal .modal-body").evaluate("e => e.scrollTop = 1e6") if W < 400 else None
        pg.screenshot(path=f"/tmp/t/ab-{tag}-{W}.png", clip={"x":box["x"],"y":box["y"],"width":box["width"],"height":min(box["height"], 1000-box["y"])})
        print(W, errs)
