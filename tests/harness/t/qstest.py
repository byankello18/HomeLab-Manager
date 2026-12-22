# Quick search: Ctrl+K and "/" open it, typing finds a VM, a Proxmox node, a setting and an app, Enter opens the
# pick; "/" in a text box doesn't open it; on a phone the button opens it. Prints OK or PROBLEM.
from playwright.sync_api import sync_playwright
bad = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        pg = b.new_page(viewport={"width": W, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(3000)
        isopen = lambda: pg.evaluate("document.getElementById('qs-modal').classList.contains('open')")
        def search(q, how="key"):
            if how == "key": pg.keyboard.press("Control+k")
            else: pg.click("#qs-btn")
            pg.wait_for_timeout(500)
            pg.fill("#qs-input", q); pg.wait_for_timeout(200)
            return pg.eval_on_selector_all(".qs-row", "e => e.map(r => r.querySelector('b').textContent + '|' + r.querySelector('.qs-kind').textContent)")
        r = search("nextc", "key" if W == 1440 else "btn")
        if not r or not r[0].startswith("nextcloud|"): bad.append(f"{W} nextc: {r[:3]}")
        if W == 1440: pg.screenshot(path="/tmp/t/qs-1440.png")
        pg.keyboard.press("Enter"); pg.wait_for_timeout(1200)
        if isopen(): bad.append(f"{W}: still open after Enter")
        shown = pg.evaluate("location.hash + ' ' + (document.querySelector('.sv-view .host, .sv-view h2, .card-head .host')?.textContent || document.body.innerText.includes('nextcloud'))")
        if "nextcloud" not in shown and "true" not in shown: bad.append(f"{W}: Enter didn't open nextcloud ({shown})")
        if W == 390: pg.screenshot(path="/tmp/t/qs-390-after.png")
        for q, want in (("pve-b", "pve-b|Server"), ("weekly", "Weekly Summary|Tab"), ("integr", "Integrations|Settings"), ("nas", None)):
            r = search(q, "key" if W == 1440 else "btn")
            if want and want not in r[:3]: bad.append(f"{W} {q}: {r[:4]}")
            if q == "nas" and not any(x.endswith("|App") or x.endswith("|Server") for x in r): bad.append(f"{W} nas: {r[:5]}")
            if W == 390 and q == "weekly": pg.screenshot(path="/tmp/t/qs-390.png")
            pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
            if isopen(): bad.append(f"{W}: Esc didn't close it")
        if W == 1440:
            pg.keyboard.press("/"); pg.wait_for_timeout(400)
            if not isopen(): bad.append("/ didn't open it")
            pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
            pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(1500)
            box = pg.locator("#filter")
            box.click(); pg.keyboard.type("a/b"); pg.wait_for_timeout(300)
            if isopen(): bad.append("/ in a text box opened it")
        if errs: bad.append(f"{W} errors: {errs}")
        pg.close()
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
