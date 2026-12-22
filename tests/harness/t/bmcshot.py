import sys
from playwright.sync_api import sync_playwright
W = int(sys.argv[1]); mob = W < 600
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    ctx = b.new_context(viewport={"width": W, "height": 844 if mob else 900}, is_mobile=mob, has_touch=mob); pg = ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append(m.text) if "Content Security Policy" in m.text else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1800)
    for key, out in [("esx:esx-a.example.home", "host"), ("bmc:bmc2", "own")]:
        pg.goto(f"http://127.0.0.1:8099/#servers/{key}"); pg.reload(); pg.wait_for_timeout(3500)
        pg.screenshot(path=f"/tmp/B{W}_{out}.png", full_page=not mob)
        if mob:
            pg.evaluate("() => document.querySelector('.hw-sec') && document.querySelector('.hw-sec').scrollIntoView({block: 'start'})"); pg.wait_for_timeout(500)
            pg.screenshot(path=f"/tmp/B{W}_{out}_hw.png")
    if not mob:
        pg.goto("http://127.0.0.1:8099/#servers/bmc:bmc2"); pg.reload(); pg.wait_for_timeout(3000)
        pg.click("[data-bmc-power='off']"); pg.wait_for_timeout(500)
        box = pg.locator("#confirm-modal .modal-box").bounding_box()
        pg.screenshot(path=f"/tmp/B{W}_ask.png", clip=box); pg.click("#c-cancel")
        pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.reload(); pg.wait_for_timeout(2000)
        pg.click("[data-bmc-edit='bmc1']"); pg.wait_for_timeout(400)
        pg.locator("#integ-bmc").screenshot(path=f"/tmp/B{W}_set.png")
        pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(3000)
        pg.screenshot(path=f"/tmp/B{W}_list.png")
    print(errs)
