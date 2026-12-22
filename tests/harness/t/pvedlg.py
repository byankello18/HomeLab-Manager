from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        mob = W < 600
        pg = b.new_context(viewport={"width": W, "height": 900}, is_mobile=mob, has_touch=mob).new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(3000)
        pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(2500)
        if mob:
            pg.locator("[data-m-open='pve:pve1:100']").first.click(); pg.wait_for_timeout(1200)
        else:
            pg.locator(".sv-side [data-sv='pve:pve1:100']").first.click(); pg.wait_for_timeout(1200)
            pg.locator(".sv-view").screenshot(path="/tmp/pve-guest2.png")
        pg.locator("[data-pve-snaps='pve1:100']").first.click(); pg.wait_for_timeout(800)
        pg.locator(".modal.open .modal-box, #confirm-modal .modal-box").first.screenshot(path=f"/tmp/pve-snapdlg{W}.png")
        pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
        pg.locator("[data-pve-power='pve1:100']").first.click(); pg.wait_for_timeout(800)
        pg.locator(".modal.open .modal-box, #confirm-modal .modal-box").first.screenshot(path=f"/tmp/pve-pwdlg{W}.png")
        pg.locator("[data-answer='reboot']").click(); pg.wait_for_timeout(500)
        pg.locator("#confirm-modal .modal-box").first.screenshot(path=f"/tmp/pve-pwconfirm{W}.png")
        pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
        if not mob:
            pg.locator(".sv-side [data-sv='jf.lan']").first.click(); pg.wait_for_timeout(1200)
            print("linked footer buttons:", pg.locator(".sv-view [data-pve-power]").count(), pg.locator(".sv-view [data-pve-snaps]").count())
        print(W, "errors:", errs)
