from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    pg = b.new_page(viewport={"width": 1400, "height": 700}); pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(500)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1000)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(2500)
    if pg.locator(".infra-body").count(): pg.click("[data-vs-headbar]"); pg.wait_for_timeout(400)
    pg.locator(".infra").screenshot(path="/tmp/t/vsmini.png"); print("folded:", [t.split()[0] for t in pg.locator(".vs-h").all_inner_texts()])
    pg.click(".vs-h >> nth=1"); pg.wait_for_timeout(400); print("open:", [t.split()[0] for t in pg.locator(".htile .ht-head b").all_inner_texts()])
    pg.click("[data-vs-headbar]"); pg.wait_for_timeout(300)
    print("errors:", errs); b.close()
