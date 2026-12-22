from playwright.sync_api import sync_playwright
import json, os
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1200, "height": 800}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B + "/"); pg.wait_for_timeout(800)
    cdp = pg.context.new_cdp_session(pg)
    print("before sign-in:", cdp.send("Page.getInstallabilityErrors"))
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(3000)
    print("icons made:", sorted(f for f in os.listdir("/tmp/t/state") if f.startswith("brand-icon")), open("/tmp/t/state/brand-icons.json").read())
    pg.reload(); pg.wait_for_timeout(2500)
    print("manifest:", json.dumps(pg.evaluate("async () => (await fetch('/api/manifest', {credentials:'omit'})).json()"))[:400])
    print("installability:", cdp.send("Page.getInstallabilityErrors"))
    m = cdp.send("Page.getAppManifest"); print("manifest errors:", m.get("errors"))
    # change the logo: icons are made again
    pg.goto(B + "/#settings/appearance"); pg.wait_for_timeout(800)
    pg.set_input_files("#br-file", "/tmp/t/test-logo.png"); pg.wait_for_timeout(2500)
    print("after new logo:", open("/tmp/t/state/brand-icons.json").read(), json.loads(open("/tmp/t/state/brand-icons.json").read())["from"] == pg.evaluate("brandNow.logo_key"))
    pg.click("#br-reset"); pg.wait_for_timeout(2500); print("after reset:", open("/tmp/t/state/brand-icons.json").read())
    print("bad icon:", pg.evaluate("async () => (await fetch('/api/brand/icon?s=192&from=default', {method:'POST', headers:{'X-Homelabmgr':'1'}, body: new Blob(['x'])})).status"))
    print("errors:", errs); b.close()
