from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        pg=b.new_page(viewport={"width":W,"height":1100})
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(5000)
        el=pg.locator(".mo-flow.mo-edit"); box=el.bounding_box()
        pg.screenshot(path=f"/tmp/t/est-{W}.png", clip={"x":box["x"],"y":box["y"]-90,"width":box["width"],"height":min(box["height"]+90, 900 if W>400 else 1000)})
        print(pg.locator(".mo-est").all_inner_texts())
