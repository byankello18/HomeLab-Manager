import sys
from playwright.sync_api import sync_playwright
W = int(sys.argv[1]); H = 900
pages = ["home", "servers", "servers/ups", "sites", "dns", "monitoring", "monitoring/rules", "monitoring/devices", "monitoring/plan", "monitoring/history",
         "settings/web", "settings/appearance", "settings/users", "settings/integrations", "settings/backup", "settings/home", "settings/dns",
         "settings/defaults", "settings/intervals", "settings/credentials", "settings/tailscale"]
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":H}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    for n in pages:
        pg.goto("http://127.0.0.1:8099/#" + n); pg.reload(); pg.wait_for_timeout(2800)
        over = pg.evaluate("document.documentElement.scrollWidth > innerWidth + 1")
        pg.screenshot(path=f"/tmp/t/sw-{W}-{n.replace('/','_')}.png", full_page=True)
        if over: print("OVERFLOW", n)
    print("errs", [e for e in errs if "favicon" not in e][:10])
