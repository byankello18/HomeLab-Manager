# Settings → Appearance → Tabs: Apps, Network and Rack can be hidden; hiding one keeps what's in it. Server
# defaults (Rack hidden until turned on), then the page: the bar, an old address, quick search and
# "Show in rack". Prints OK or PROBLEM.
import json, os, sys, tempfile
sys.path.insert(0, "/home/claude/updash2/server")
bad = []
import brand, rack
real_conf, real_get = brand._conf, rack.get
brand._conf = lambda: {}
rack.get = lambda: {"rack": None, "devs": []}
if brand.hidden_tabs() != ["rack"]: bad.append(f"fresh default {brand.hidden_tabs()}")
brand._conf = lambda: {"hidden_tabs": ["network", "dashboard"]}
if brand.hidden_tabs() != ["network"]: bad.append(f"saved {brand.hidden_tabs()}")
for v in (["servers"], "rack", [1]):
    try: brand.set_hidden_tabs(v); bad.append(f"took {v!r}")
    except ValueError: pass
brand._conf, rack.get = real_conf, real_get

from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099/"
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1440, "height": 900}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B); pg.wait_for_timeout(1000)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    post = lambda body: pg.evaluate("b => fetch('/api/brand', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Homelabmgr': '1'}, body: JSON.stringify(b)}).then(r => r.json())", body)
    get = lambda p: pg.evaluate("p => fetch(p).then(r => r.json())", p)
    before = get("/api/brand")["hidden_tabs"]
    devs = len(get("/api/rack").get("devs") or [])
    tabs = lambda: pg.eval_on_selector_all("#tabnav [data-apptab]", "e => e.map(x => x.dataset.apptab)")
    post({"hidden_tabs": []}); pg.reload(); pg.wait_for_timeout(2500)
    if "rack" not in tabs() or "network" not in tabs(): bad.append(f"all shown: {tabs()}")
    pg.goto(B + "#servers/ups"); pg.wait_for_timeout(2500)
    had_show = pg.locator("[data-rack-show]").count()
    pg.goto(B + "#settings/appearance"); pg.wait_for_timeout(1200)
    pg.locator("label[for=tab-on-rack]").scroll_into_view_if_needed()
    pg.screenshot(path="/tmp/t/tabs-settings.png")
    pg.click("#tab-on-rack", force=True); pg.wait_for_timeout(1200)
    if get("/api/brand")["hidden_tabs"] != ["rack"]: bad.append(f"saved {get('/api/brand')['hidden_tabs']}")
    if "rack" in tabs(): bad.append("rack still on the bar")
    pg.goto(B + "#rack"); pg.wait_for_timeout(1500)
    if not pg.locator("#rack-view").is_hidden() or pg.locator("#dashboard-view").is_hidden(): bad.append("#rack didn't open the dashboard")
    pg.goto(B + "#servers/ups"); pg.wait_for_timeout(2500)
    if pg.locator("[data-rack-show]").count(): bad.append("Show in rack still there")
    print("Show in rack while shown:", had_show)
    if len(get("/api/rack").get("devs") or []) != devs: bad.append("the rack changed")
    pg.keyboard.press("Control+k"); pg.wait_for_timeout(300); pg.keyboard.type("rack"); pg.wait_for_timeout(500)
    if "Tab" in pg.inner_text(".qs-modal") and "Rack" in pg.inner_text(".qs-modal").split("Tab")[0][-30:]: bad.append("search still finds the Rack tab")
    pg.keyboard.press("Escape")
    pg.goto(B + "#settings/appearance"); pg.wait_for_timeout(1000)
    pg.click("#tab-on-network", force=True); pg.wait_for_timeout(1200)
    if "network" in tabs(): bad.append("network still on the bar")
    pg.click("#tab-on-rack", force=True); pg.click("#tab-on-network", force=True); pg.wait_for_timeout(1500)
    if "rack" not in tabs() or "network" not in tabs(): bad.append(f"didn't come back: {tabs()}")
    pg.goto(B + "#rack"); pg.wait_for_timeout(2500)
    if pg.locator("#rack-view").is_hidden(): bad.append("rack didn't open once shown")
    pg2 = b.new_context(viewport={"width": 390, "height": 844}).new_page(); pg2.goto(B); pg2.wait_for_timeout(1000)
    pg2.fill("#l-user", "admin"); pg2.fill("#l-pass", "correct horse"); pg2.click("#l-submit"); pg2.wait_for_timeout(2500)
    post({"hidden_tabs": ["apps", "rack"]}); pg2.reload(); pg2.wait_for_timeout(3000)
    ph = pg2.eval_on_selector_all("#tabnav [data-apptab]", "e => e.map(x => x.dataset.apptab)")
    if "apps" in ph or "rack" in ph or "servers" not in ph: bad.append(f"phone bar {ph}")
    pg2.screenshot(path="/tmp/t/tabs-phone.png")
    post({"hidden_tabs": before})
    if errs: bad.append(f"errors {errs[:2]}")
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
