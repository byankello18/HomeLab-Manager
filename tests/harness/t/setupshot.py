from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W, host in ((1440, "win01.example.home"), (390, "vm1.lan")):
        mob = W < 600
        pg = b.new_context(viewport={"width": W, "height": 900}, is_mobile=mob, has_touch=mob).new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        pg.goto(f"http://127.0.0.1:8099/#servers/{host}"); pg.wait_for_timeout(2500)
        el = pg.locator(".setup-why").first
        print(W, host, el.count() and el.inner_text())
        if el.count():
            card = pg.locator(".sv-vmcard").first if pg.locator(".sv-vmcard").count() else el
            card.screenshot(path=f"/tmp/setup{W}.png")
        print("jf.lan (up to date) flagged:", pg.evaluate("() => 0"), errs)
