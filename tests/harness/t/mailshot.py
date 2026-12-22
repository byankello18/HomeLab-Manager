import sys
from playwright.sync_api import sync_playwright
W = int(sys.argv[1]); mob = W < 600
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    ctx = b.new_context(viewport={"width": W, "height": 900 if not mob else 844}, is_mobile=mob, has_touch=mob); pg = ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append(m.text) if "Content Security Policy" in m.text or "Refused" in m.text else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1800)
    pg.goto("http://127.0.0.1:8099/#monitoring/weekly"); pg.reload(); pg.wait_for_timeout(2500)
    pg.click("#wk-preview"); pg.wait_for_timeout(5000)
    print("frame height:", pg.evaluate("() => document.getElementById('wk-frame') && document.getElementById('wk-frame').style.height"))
    pg.screenshot(path=f"/tmp/W{W}_weekly.png", full_page=not mob)
    pg.wait_for_timeout(16000)          # past a 15-second redraw: the preview should still be there
    print("after redraw:", pg.evaluate("() => { const f = document.getElementById('wk-frame'); return f ? (f.srcdoc || '').length : -1; }"))
    if not mob:
        pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.reload(); pg.wait_for_timeout(2000)
        pg.click("#ml-edit"); pg.wait_for_timeout(400)
        pg.locator("#integ-mail").screenshot(path=f"/tmp/W{W}_mailset.png")
    print(errs)
