from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1440,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(3500)
    pg.screenshot(path="/tmp/t/mo-live.png", full_page=True)
    pg.goto("http://127.0.0.1:8099/#monitoring"); pg.wait_for_timeout(2000)
    pg.screenshot(path="/tmp/t/mo-live-ov.png")
    pg.set_viewport_size({"width":390,"height":844}); pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(3000)
    pg.screenshot(path="/tmp/t/mo-live-phone.png", full_page=True)
    print("errs", errs)
