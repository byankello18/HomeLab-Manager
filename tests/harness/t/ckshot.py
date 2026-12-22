from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        pg=b.new_page(viewport={"width":W,"height":900})
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(4000)
        el = pg.locator(".mo-ck-h"); el.scroll_into_view_if_needed()
        box = el.bounding_box(); pg.screenshot(path=f"/tmp/t/ck-{W}.png", clip={"x": box["x"]-10, "y": box["y"]-10, "width": box["width"]+20, "height": 170})
