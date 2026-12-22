import sys
from playwright.sync_api import sync_playwright
W=int(sys.argv[1])
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":1000}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(4000)
    pg.screenshot(path=f"/tmp/t/rd-view-{W}.png", full_page=True)
    pg.click("#mo-edit"); pg.wait_for_timeout(400)
    pg.click('[data-add-step="1"]'); pg.wait_for_timeout(300)
    pg.screenshot(path=f"/tmp/t/rd-edit-{W}.png", full_page=True)
    print("errs", errs)
