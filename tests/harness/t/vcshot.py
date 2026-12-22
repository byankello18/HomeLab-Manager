from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":1440,"height":1100})
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(5000)
    box=pg.locator(".mo-stage").first.bounding_box()
    pg.screenshot(path="/tmp/t/vc.png", clip={"x":box["x"],"y":box["y"],"width":box["width"],"height":box["height"]})
    print(pg.locator(".mo-stage .mo-mem-t .sub").all_inner_texts())
