import sys
from playwright.sync_api import sync_playwright
W = int(sys.argv[1]) if len(sys.argv) > 1 else 1440
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    for page in ["", "rules", "devices", "plan", "history"]:
        pg.goto("http://127.0.0.1:8099/#monitoring" + ("/" + page if page else "")); pg.reload(); pg.wait_for_timeout(2500)
        pg.screenshot(path=f"/tmp/t/mo-{page or 'ov'}-{W}.png", full_page=True)
    print("errs", errs)
