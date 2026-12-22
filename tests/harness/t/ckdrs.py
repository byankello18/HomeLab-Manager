from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        pg=b.new_page(viewport={"width":W,"height":900})
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(5000)
        it = pg.locator("text=DRS on").first; it.scroll_into_view_if_needed()
        box = it.bounding_box(); pg.screenshot(path=f"/tmp/t/drs-{W}.png", clip={"x": 0, "y": max(0,box["y"]-120), "width": W, "height": 260})
