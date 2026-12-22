from playwright.sync_api import sync_playwright
for W in (1440, 390):
  with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":1000})
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(3500)
    pg.click("#mo-edit"); pg.wait_for_timeout(400)
    el = pg.locator("#mo-add-stage"); el.scroll_into_view_if_needed(); bb = el.bounding_box()
    pg.screenshot(path=f"/tmp/t/as-{W}.png", clip={"x": max(0, bb["x"]-20), "y": bb["y"]-130, "width": min(W, bb["width"]+40), "height": 230})
