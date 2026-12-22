import sys
from playwright.sync_api import sync_playwright
tag=sys.argv[1] if len(sys.argv)>1 else "a"
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    for w,h in ((1400,1000),(390,844)):
        pg=b.new_page(viewport={"width":w,"height":h}, device_scale_factor=1 if w>500 else 2); pg.on("pageerror",lambda e:errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        if w>760: pg.click('[data-apptab="servers"]'); pg.wait_for_timeout(1500); pg.locator('.sv-side [data-sv="ups"]').click()
        else: pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(1500); pg.locator('.sv-m [data-m-open="ups"]').first.click()
        pg.wait_for_timeout(1200)
        pg.locator(".ups-events").screenshot(path=f"/tmp/t/ev-{tag}-{w}.png")
        if w>760: pg.locator(".ups-chartbox").screenshot(path=f"/tmp/t/evchart-{tag}.png")
    print("errors:", errs); b.close()
