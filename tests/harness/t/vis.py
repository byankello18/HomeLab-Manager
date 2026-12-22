import sys
from playwright.sync_api import sync_playwright
W = int(sys.argv[1]) if len(sys.argv) > 1 else 1400
phone = W < 700
out = "/tmp/t/vis/" + ("m" if phone else "d")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": W, "height": 900 if not phone else 844}, device_scale_factor=1 if not phone else 2)
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append("console: " + m.text) if m.type == "error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    def shot(name, full=True):
        pg.wait_for_timeout(700); pg.screenshot(path=f"{out}-{name}.png", full_page=full)
    for tab in ("home", "servers", "sites", "dns"):
        pg.goto(f"http://127.0.0.1:8099/#{tab}"); pg.wait_for_timeout(1800); shot(tab)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(1500)
    keys = pg.evaluate("[...document.querySelectorAll('[data-sv],[data-m-open]')].map(e=>e.dataset.sv ?? e.dataset.mOpen)")
    want = {}
    for k in keys:
        kind = "ups" if k == "ups" else k.split(":")[0] + ":" if ":" in k else "vm"
        if kind not in want and k: want[kind] = k
    for kind, k in want.items():
        pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(1200)
        sel = f'[data-m-open="{k}"]' if phone else f'.sv-side [data-sv="{k}"]'
        if pg.locator(sel).count() == 0: continue
        pg.locator(sel).first.click(); pg.wait_for_timeout(1200)
        shot("sv-" + kind.replace(":", ""))
    for page in ("integrations", "defaults", "appearance", "users", "home", "dns"):
        pg.goto(f"http://127.0.0.1:8099/#settings/{page}"); pg.wait_for_timeout(1200); shot("set-" + page)
    print("errors:", errs[:10])
    b.close()
