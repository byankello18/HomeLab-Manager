from playwright.sync_api import sync_playwright
for W in (1440, 390):
  with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.reload(); pg.wait_for_timeout(3000)
    pg.locator("#integ-pve").scroll_into_view_if_needed(); pg.wait_for_timeout(300)
    pg.locator("#integ-pve").screenshot(path=f"/tmp/t/pvalt-list-{W}.png")
    pg.click("[data-pve-edit]"); pg.wait_for_timeout(300)
    pg.fill("#pve-alt", ""); pg.click("#pve-find"); pg.wait_for_timeout(1500)
    print(W, "alt after find:", pg.input_value("#pve-alt"), "|", pg.inner_text("#pve-msg"))
    pg.locator("#integ-pve").screenshot(path=f"/tmp/t/pvalt-form-{W}.png")
    print("errs", errs)
