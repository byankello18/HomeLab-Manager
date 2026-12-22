from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1440,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(3500)
    pg.screenshot(path="/tmp/t/v2.png", clip={"x":360,"y":190,"width":650,"height":700})
    print("badges", pg.eval_on_selector_all(".mo-stage-h .badge", "e=>e.map(x=>x.textContent+' | '+x.title)"), errs)
