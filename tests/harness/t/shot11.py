from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":1440,"height":1000}); errs=[]; native=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("dialog",lambda d:(native.append(d.message),d.dismiss()))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1800)
    pg.select_option("#sort","name"); pg.wait_for_timeout(300)
    card=lambda h: pg.locator("article.card").filter(has=pg.locator(f'button[data-remove="{h}"]'))
    # named card + time rows
    c=card("jf.lan"); print("jf title:", c.locator(".host").inner_text().replace("\n"," "), "| fqdn line:", c.locator(".host-sub").inner_text())
    c.locator(".section").first.screenshot(path="/tmp/t/time_ok.png")
    c=card("vm1.lan"); print("vm1 time line:", c.locator(".timeline").inner_text().replace("\n"," | "))
    c.locator(".section").first.screenshot(path="/tmp/t/time_differs.png")
    # settings dialog
    pg.click("#settings-btn"); pg.wait_for_timeout(800)
    print("settings:", pg.input_value("#s-tz"), "|", pg.input_value("#s-ntp"), "|", pg.inner_text("#s-differ"))
    pg.locator("#settings-modal .modal-box").screenshot(path="/tmp/t/settings.png")
    pg.keyboard.press("Escape"); pg.wait_for_timeout(200)
    # rename via modal
    card("vm1.lan").locator("[data-rename]").click(); pg.wait_for_timeout(200)
    pg.fill("#r-name","Media Server"); pg.press("#r-name","Enter"); pg.wait_for_timeout(800)
    print("after rename:", card("vm1.lan").locator(".host").inner_text().replace("\n"," "))
    # apply defaults from the card (new agent after re-run setup)
    card("vm1.lan").locator("[data-applydef]").click(); pg.wait_for_timeout(300)
    print("apply dialog:", pg.inner_text("#c-title"), "|", pg.inner_text("#c-msg"))
    pg.click("#c-ok")
    for _ in range(15):
        pg.wait_for_timeout(1000)
        s=card("vm1.lan").locator(".strip")
        if s.count() and "s-ok" in (s.get_attribute("class") or ""): break
    print("strip:", card("vm1.lan").locator(".strip").inner_text().replace("\n"," | ") if card("vm1.lan").locator(".strip").count() else None)
    pg.wait_for_timeout(5000)
    print("vm1 still differs:", card("vm1.lan").locator(".timeline").count())
    # add dialog with saved credentials
    pg.click("#add-vm"); pg.wait_for_timeout(800)
    print("cred options:", [o.inner_text() for o in pg.locator("#f-cred option").all()], "| typed fields hidden:", pg.is_hidden("#cred-new"), "| apply:", pg.inner_text("#f-apply-text"), pg.is_checked("#f-apply"))
    pg.locator("#add-modal .modal-box").screenshot(path="/tmp/t/addvm.png")
    pg.select_option("#f-cred",""); pg.wait_for_timeout(100); print("typed fields shown after choosing 'Type...':", pg.is_visible("#f-user"))
    pg.keyboard.press("Escape")
    # re-run setup dialog
    card("pirate.lan").locator("[data-resetup]").click(); pg.wait_for_timeout(800)
    print("re-run title:", pg.inner_text("#add-title"), "| host fields hidden:", pg.is_hidden("#add-only"), "| button:", pg.inner_text("#f-submit"))
    print("NATIVE:", native, "| errors:", errs); b.close()
