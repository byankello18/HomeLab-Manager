from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1400, "height": 700}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B + "/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1200)
    post = lambda path, body: pg.evaluate("async ([p, b]) => (await fetch(p, {method:'POST', headers:{'Content-Type':'application/json','X-Homelabmgr':'1'}, body: JSON.stringify(b)})).status", [path, body])
    pg.goto(B + "/#dns"); pg.wait_for_timeout(2000)
    print("linked headers:", pg.locator(".dn-map th").all_inner_texts())
    print("unlink:", post("/api/dns/integrations/unifi", {"remove": True}))
    pg.reload(); pg.wait_for_timeout(2000)
    print("unlinked headers:", pg.locator(".dn-map th").all_inner_texts(), "| cells/row:", pg.locator(".dn-map tbody tr").first.locator("td").count())
    pg.screenshot(path="/tmp/t/dn-nodev.png")
    print("relink:", post("/api/dns/integrations/unifi", {"url": "http://127.0.0.1:8445", "api_key": "testkey", "site": "default"}))
    print("errors:", errs); b.close()
