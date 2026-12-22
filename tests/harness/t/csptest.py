from playwright.sync_api import sync_playwright
TABS = ["dashboard","servers","apps","network","network/dns","network/sites","rack","monitoring","settings/defaults","settings/integrations",
        "settings/tailscale","settings/web","settings/appearance","settings/users","settings/backup","settings/credentials","settings/dns","settings/home","settings/intervals"]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        mob=W<600
        pg=b.new_context(viewport={"width":W,"height":900},has_touch=mob,is_mobile=mob).new_page()
        bad=[]
        pg.on("console", lambda m: bad.append(m.text) if "Content Security Policy" in m.text or "Refused" in m.text else None)
        pg.on("pageerror", lambda e: bad.append("pageerror: "+str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2000)
        hdr = pg.evaluate("fetch('/').then(r=>r.headers.get('content-security-policy'))")
        for t in TABS:
            pg.goto(f"http://127.0.0.1:8099/#{t}"); pg.wait_for_timeout(1300)
        # the inline-handler replacements: power dialog and Add VM button
        pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(1500)
        print(W, "CSP header:", bool(hdr), "| violations/errors:", bad[:5])
    # data-answer: open a snapshots dialog via the page's own function and click Take Snapshot
