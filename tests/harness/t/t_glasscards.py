# Servers page: a TrueNAS card and an ESXi host card draw the same background in both themes (in Frosted
# Glass the TrueNAS card used to get a second glass layer and look lighter). Prints OK or PROBLEM.
from playwright.sync_api import sync_playwright
bad = []
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1440, "height": 900}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(2000)
    for theme in ("", "glass"):
        pg.evaluate(f"document.documentElement.dataset.theme = '{theme}'")
        seen = {}
        for name in ("Main NAS", "esx-a"):
            u = [e for e in pg.query_selector_all(".sv-unit") if name.lower() in e.inner_text().lower()]
            if not u: bad.append(f"no {name} on the Servers page"); continue
            u[0].click(); pg.wait_for_timeout(1200)
            seen[name] = pg.evaluate("""() => { const c = [...document.querySelectorAll('.card.vc2')].find(e => e.getClientRects().length);
              if (!c) return 'no card'; const s = getComputedStyle(c); return s.backgroundColor + ' ' + s.backdropFilter; }""")
        if len(set(seen.values())) != 1: bad.append(f"{theme or 'default'}: {seen}")
    if errs: bad.append(f"page errors: {errs}")
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
