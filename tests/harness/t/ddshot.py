from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1440,"height":1000})
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(3500)
    pg.click("#mo-edit"); pg.wait_for_timeout(400)
    print(pg.evaluate("getComputedStyle(document.documentElement).colorScheme"), pg.eval_on_selector("select.mo-add option", "o => getComputedStyle(o).backgroundColor + ' / ' + getComputedStyle(o).color"))
