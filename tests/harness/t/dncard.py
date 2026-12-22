from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for w in (1400, 420):
        pg = b.new_page(viewport={"width": w, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto(B + "/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1200)
        pg.goto(B + "/#dns"); pg.wait_for_timeout(2500)
        pg.locator('tr[data-dn-row="192.0.2.10"] [data-dn-ping]').click(); pg.wait_for_timeout(1500)
        pg.locator('tr[data-dn-row="192.0.2.3"] [data-dn-ping]').click(); pg.wait_for_timeout(1500)
        print(w, "counts:", pg.locator(".dn-counts").inner_text(), "| facts:", pg.locator(".dn-facts").inner_text().replace("\n", " | "))
        xs = pg.evaluate("[...document.querySelectorAll('.dn-ping')].slice(0,14).map(b => Math.round(b.getBoundingClientRect().right))")
        print("ping right edges:", set(xs))
        pg.screenshot(path=f"/tmp/t/dn-card-{w}.png"); print("errors:", errs); pg.close()
    b.close()
