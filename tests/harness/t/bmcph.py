from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    ctx = b.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True); pg = ctx.new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1800)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(3500)
    rows = pg.evaluate("() => [...document.querySelectorAll('[data-m-open]')].map(e => e.dataset.mOpen)")
    print(rows)
    for key, out in [("esx:esx-a.example.home", "host"), ("bmc:bmc2", "own")]:
        pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(3000)
        el = pg.locator(f'[data-m-open="{key}"]').first
        el.scroll_into_view_if_needed(); el.click(); pg.wait_for_timeout(2500)
        print(key, pg.locator(".hw-sec").count())
        pg.evaluate("() => { const e = document.querySelector('.hw-sec'); if (e) window.scrollTo(0, e.getBoundingClientRect().top + scrollY - 70); }"); pg.wait_for_timeout(500)
        pg.screenshot(path=f"/tmp/D_{out}.png")
    print(errs)
