from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":1440,"height":1000}); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    card=lambda h: pg.locator("article.card").filter(has=pg.locator(f'button[data-remove="{h}"]'))
    for h in ("vm1.lan","vm2.lan"):
        c=card(h); c.locator('details[data-key^="pk:"] summary').click(); pg.wait_for_timeout(200)
        sec=c.locator(".section").filter(has_text="Packages")
        print(h, "| badges:", c.locator(".badges").inner_text().replace("\n"," "), "| summary:", c.locator('details[data-key^="pk:"] summary').inner_text(),
              "| Update enabled:", c.locator('button[data-action="upgrade"]').is_enabled())
        sec.screenshot(path=f"/tmp/t/held_{h}.png")
    print("errors:", errs); b.close()
