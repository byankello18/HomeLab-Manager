# Network tab: the DNS/Sites switch and the page under it don't move when switching sections, at desktop
# widths, with real scrollbars showing (DNS is long enough to scroll, Sites isn't), and no empty strip kept for
# a scrollbar on the short page. Prints OK or PROBLEM.
from playwright.sync_api import sync_playwright
bad = []
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome", ignore_default_args=["--hide-scrollbars"])
    for w in (1440, 1920, 390):
        pg = b.new_page(viewport={"width": w, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        r = {}
        for s in ("dns", "sites"):
            pg.goto(f"http://127.0.0.1:8099/#network/{s}"); pg.wait_for_timeout(2000)
            r[s] = pg.evaluate("""s => { const seg = document.getElementById("net-seg").getBoundingClientRect();
              const v = document.getElementById(s + "-view").getBoundingClientRect();
              return [Math.round(seg.left), Math.round(v.left), Math.round(v.width)]; }""", s)
            r[s].append(pg.evaluate("innerWidth - document.documentElement.clientWidth"))   # scrollbar room
            pg.screenshot(path=f"/tmp/t/net_{s}_{w}.png")
        if w > 760 and not r["dns"][3]: bad.append(f"{w}px: no scrollbar showing, so this checks nothing")
        if r["dns"][:2] != r["sites"][:2] or (w > 1300 and r["dns"][2] != r["sites"][2]): bad.append(f"{w}px: DNS {r['dns']} vs Sites {r['sites']} (switch left, page left, page width)")
        if r["sites"][3]: bad.append(f"{w}px: an empty scrollbar strip on Sites")
        if errs: bad.append(f"{w}px page errors: {errs}")
        pg.close()
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
