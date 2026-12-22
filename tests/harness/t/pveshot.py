from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        mob = W < 600
        pg = b.new_context(viewport={"width": W, "height": 1000}, is_mobile=mob, has_touch=mob).new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: m.type == "error" and "401" not in m.text and errs.append(m.text))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(3000)
        pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(2500)
        if not mob:
            pg.locator(".sv-side").screenshot(path="/tmp/pve-side.png")
            for key, f in (("pve:pve1", "cluster"), ("pve:pve1:n:pve-b", "node"), ("pve:pve1:104", "guest"), ("pve:pve1:101", "linked"), ("pve:pve2:n:pve-solo", "solo"), ("", "health")):
                sel = f"[data-sv='{key}']" if key != "pve:pve1:101" else "[data-sv='jf.lan']"
                pg.locator(".sv-side " + sel).first.click(); pg.wait_for_timeout(1200)
                pg.locator(".sv-view").screenshot(path=f"/tmp/pve-{f}.png")
                print(f, "→", pg.evaluate("() => document.querySelector('.sv-view .host')?.textContent?.trim() || document.querySelector('.sv-view h1, .sv-view b')?.textContent"))
            pg.goto("http://127.0.0.1:8099/#dashboard"); pg.wait_for_timeout(3000)
            el = pg.locator(".db-pve"); print("dash card:", el.count())
            if el.count(): el.screenshot(path="/tmp/pve-dash.png")
            pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.wait_for_timeout(2000)
            c = pg.locator("#integ-pve"); c.scroll_into_view_if_needed(); c.screenshot(path="/tmp/pve-set.png")
        else:
            pg.screenshot(path="/tmp/pve-phone-list.png", full_page=True)
            pg.locator("[data-m-open='pve:pve1']").first.click(); pg.wait_for_timeout(1500)
            pg.screenshot(path="/tmp/pve-phone-cluster.png", full_page=False)
        print(W, "errors:", errs)
