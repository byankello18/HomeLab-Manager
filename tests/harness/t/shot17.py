from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":1500,"height":700}); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1800)
    print("chips:", [c.inner_text() for c in pg.locator(".chip").all()])
    print("cards before:", pg.locator("article.card").count())
    pg.locator('[data-chip="reboot"], [data-chip="updates"]').first.click(); pg.wait_for_timeout(300)
    print("cards after chip:", pg.locator("article.card").count(), "| active:", pg.locator(".chip.on").inner_text())
    pg.screenshot(path="/tmp/t/chips.png", clip={"x":0,"y":0,"width":1500,"height":330})
    pg.locator(".chip.on").click(); pg.wait_for_timeout(300); print("after clearing:", pg.locator("article.card").count())
    print("errors:", errs); b.close()
