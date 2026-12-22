import sys
from playwright.sync_api import sync_playwright
W = int(sys.argv[1]); mob = W < 600
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    ctx = b.new_context(viewport={"width": W, "height": 844 if mob else 900}, is_mobile=mob, has_touch=mob); pg = ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1800)
    for name, out in [("esx-a", "host"), ("Spare Dell", "own")]:
        pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(3500)
        sel = ".m-row, .sv-mrow" if mob else ".sv-unit"
        pg.locator(sel, has_text=name).first.click(); pg.wait_for_timeout(2500)
        print(name, pg.evaluate("location.hash"), pg.locator(".hw-sec").count())
        pg.evaluate("() => { const e = document.querySelector('.hw-sec'); if (e) e.scrollIntoView({block: 'start'}); }"); pg.wait_for_timeout(500)
        pg.screenshot(path=f"/tmp/C{W}_{out}.png")
    print(errs)
