import sys
from playwright.sync_api import sync_playwright
tag = sys.argv[1]
for W in (1440, 390):
  with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.reload(); pg.wait_for_timeout(3000)
    pg.locator("#integ-pve").scroll_into_view_if_needed()
    pg.click("#integ-pve .pve-how summary"); pg.wait_for_timeout(200)
    pg.locator("#integ-pve").screenshot(path=f"/tmp/t/acc-{tag}-set-{W}.png")
    pg.click("[data-pve-edit]"); pg.wait_for_timeout(300); pg.click("#pve-test"); pg.wait_for_timeout(1500)
    pg.locator("#pve-form").screenshot(path=f"/tmp/t/acc-{tag}-test-{W}.png")
    if W == 1440:
        pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(2500)
        sid = pg.evaluate("PVE.servers()[0].id")
        pg.locator(f".sv-side [data-sv='pve:{sid}:n:pve-solo']").first.click(); pg.wait_for_timeout(1000)
        pg.locator(".sv-view").screenshot(path=f"/tmp/t/acc-{tag}-node.png")
    print(W, "errs", errs)
