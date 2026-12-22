from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1400, "height": 800}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B + "/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1200)
    post = lambda path, body: pg.evaluate("async ([p, b]) => (await fetch(p, {method:'POST', headers:{'Content-Type':'application/json','X-Homelabmgr':'1'}, body: JSON.stringify(b)})).status", [path, body])
    print("unlink unifi:", post("/api/dns/integrations/unifi", {"remove": True}))
    pg.goto(B + "/#dns"); pg.wait_for_timeout(3000)
    print("prompt:", pg.locator(".dn-import").inner_text().replace("\n", " | "))
    pg.screenshot(path="/tmp/t/dn-import.png")
    print("relink unifi:", post("/api/dns/integrations/unifi", {"url": "http://127.0.0.1:8445", "api_key": "testkey", "site": "default"}))
    pg.reload(); pg.wait_for_timeout(3000)
    print("prompt with unifi:", pg.locator(".dn-import").inner_text().replace("\n", " | "))
    pg.click(".dn-import button"); pg.wait_for_timeout(700)
    print("busy:", pg.locator("#dn-sync").inner_text().replace("\n", " | "))
    pg.wait_for_timeout(1500); print("busy later:", pg.locator(".dn-busy").all_inner_texts())
    pg.screenshot(path="/tmp/t/dn-busy.png")
    pg.wait_for_timeout(6000)
    print("toast:", pg.locator("#toast").inner_text(), "| strip:", pg.locator("#dn-sync").inner_text().replace("\n", " | "), "| records:", pg.locator(".dn-map tr.used").count())
    # push all to DC with progress: change many in list? make DC lose records
    import json
    d = json.load(open("/tmp/t/fakedc.json")); d["zones"]["example.home"] = d["zones"]["example.home"][:5]; json.dump(d, open("/tmp/t/fakedc.json", "w"))
    pg.click("[data-dn-recheck]"); pg.wait_for_timeout(2500)
    pg.locator("[data-dn-diff]").first.click(); pg.wait_for_timeout(400)
    pg.locator('[data-dd-all="dc|push"]').click(); pg.wait_for_timeout(300); pg.click("#c-ok")
    for i in range(4):
        pg.wait_for_timeout(800); print("push progress:", pg.locator(".dn-busy").all_inner_texts())
    pg.wait_for_timeout(5000); print("toast:", pg.locator("#toast").inner_text(), "| strip:", pg.locator("#dn-sync").inner_text().replace("\n", " | "))
    print("errors:", errs); b.close()
