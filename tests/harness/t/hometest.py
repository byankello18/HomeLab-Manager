from playwright.sync_api import sync_playwright
import sys, json
w = int(sys.argv[1]) if len(sys.argv) > 1 else 1400
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": w, "height": 900}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append("console: " + m.text) if m.type == "error" else None)
    pg.goto(B + "/"); pg.wait_for_timeout(700)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    print("tabs:", pg.locator("#tabnav button").all_inner_texts(), "| home visible:", pg.locator("#home-view").is_visible())
    print("empty:", pg.locator(".hm-empty").count()); pg.screenshot(path=f"/tmp/t/hm-empty-{w}.png")
    # first link through the UI, with an uploaded icon
    pg.click("[data-hm-first]"); pg.wait_for_timeout(300)
    print("modal open:", pg.locator("#link-modal.open").count(), "| glyphs:", pg.locator("#lk-glyphs button").count())
    pg.set_input_files("#lk-file", "/tmp/t/test-logo.png"); pg.wait_for_timeout(600)
    print("name from file:", pg.input_value("#lk-name"), "| preview img:", pg.locator("#lk-preview img").count())
    pg.fill("#lk-name", "Media"); pg.fill("#lk-url", "127.0.0.1:8099")
    pg.locator('#lk-colors [data-color="#eef1f5"]').click()
    pg.screenshot(path=f"/tmp/t/hm-modal-{w}.png")
    pg.click("#lk-save"); pg.wait_for_timeout(1200)
    print("after add:", pg.locator("#hm-main [data-link]").count(), "| img:", pg.locator("#hm-main .hm-icon img").count())
    # bad address
    pg.click("#hm-add"); pg.wait_for_timeout(200); pg.fill("#lk-name", "Bad"); pg.fill("#lk-url", "javascript:alert(1)"); pg.click("#lk-save"); pg.wait_for_timeout(500)
    print("bad url toast:", pg.locator("#toast").inner_text()); pg.locator("#link-modal [data-close]").click()
    # the rest through the API
    def post(path, body):
        return pg.evaluate("""async ([p, b]) => (await fetch(p, {method:'POST', headers:{'Content-Type':'application/json','X-Homelabmgr':'1'}, body: JSON.stringify(b)})).json()""", [path, body])
    g1 = post("/api/links/group-save", {"group": {"name": "Media"}})["group"]
    g2 = post("/api/links/group-save", {"group": {"name": "Network"}})["group"]
    g3 = post("/api/links/group-save", {"group": {"name": "Infrastructure"}})["group"]
    L = [("Photos","photo","#d6a336","photos.example.lan",g1),("Music","music","#d9475b","music.example.lan",g1),
         ("Router","network","#2aa3b8","192.168.1.1",g2),("Firewall","shield","#e0703a","https://192.168.1.2",g2),("DNS","globe","#2aa3b8","dns.example.lan",g2),
         ("Hypervisor","server","#3a7bd5","https://esx.example.lan",g3),("NAS","storage","#3a7bd5","nas.example.lan",g3),("Passwords","lock","#e0703a","127.0.0.1:9",g3),
         ("Home Automation","home","#3fb68b","home.example.lan:8123",""),("Cameras","camera","#5d6b7e","192.168.1.50:8080",""),("Wiki","book","#c4527f","wiki.example.lan","")]
    for n, gl, c, u, g in L:
        r = post("/api/links/save", {"link": {"name": n, "glyph": gl, "color": c, "url": u, "group": g, "pinned": n in ("Hypervisor", "NAS")}})
        assert "saved" in r, r
    print("bad glyph falls back:", post("/api/links/save", {"link": {"name": "X", "url": "x.example.lan", "glyph": "<svg>"}})["saved"]["glyph"])
    xid = [l for l in post("/api/links/options", {})["links"] if l["name"] == "X"][0]["id"]; post("/api/links/delete", {"id": xid})
    pg.goto(B + "/"); pg.wait_for_timeout(4500)
    print("icons layout:", pg.locator(".hm-grid > .hm-cell").count(), "| dots:", pg.locator(".hm-dot.up").count(), "up", pg.locator(".hm-dot.down").count(), "down")
    pg.screenshot(path=f"/tmp/t/hm-icons-{w}.png")
    # edit mode, drag Wiki before Media
    pg.click("#hm-edit"); pg.wait_for_timeout(300)
    print("edit: x buttons:", pg.locator(".hm-x:visible").count(), "| add visible:", pg.locator("#hm-add").is_visible())
    pg.screenshot(path=f"/tmp/t/hm-edit-{w}.png")
    names = lambda: [t.strip() for t in pg.locator("#hm-main .hm-label, #hm-main .hm-tt b").all_inner_texts()]
    wiki = pg.locator('.hm-cell', has_text="Wiki"); media = pg.locator('.hm-cell', has_text="Media").first
    wiki.drag_to(media, target_position={"x": 10, "y": 30}); pg.wait_for_timeout(800)
    print("after drag:", names()[:3])
    # click a link in edit mode opens the editor
    pg.locator('.hm-cell', has_text="Router").locator("a").click(); pg.wait_for_timeout(300)
    print("editor:", pg.locator("#lk-title").inner_text(), "| group field:", pg.locator("#lk-group-field").is_visible(), pg.locator("#lk-group option:checked").inner_text())
    pg.locator("#link-modal [data-close]").click()
    # remove one
    pg.locator('.hm-cell', has_text="Cameras").locator(".hm-x").click(); pg.wait_for_timeout(300)
    print("confirm:", pg.locator("#c-title").inner_text()); pg.click("#c-ok"); pg.wait_for_timeout(800)
    print("count after remove:", pg.locator("#hm-main .hm-cell").count())
    pg.click("#hm-edit"); pg.wait_for_timeout(200)
    # settings: switch to groups
    pg.goto(B + "/#settings/home"); pg.wait_for_timeout(1200)
    print("settings layout checked:", pg.locator("input[name=hm-layout]:checked").get_attribute("value"))
    pg.screenshot(path=f"/tmp/t/hm-settings-{w}.png", full_page=True)
    pg.locator(".hm-layouts label", has_text="Groups").click(); pg.wait_for_timeout(700); print("toast:", pg.locator("#toast").inner_text())
    pg.goto(B + "/"); pg.wait_for_timeout(4000)
    print("groups:", pg.locator(".hm-group h2").all_inner_texts())
    pg.screenshot(path=f"/tmp/t/hm-groups-{w}.png", full_page=True)
    pg.click("#hm-edit"); pg.wait_for_timeout(300)
    print("add group visible:", pg.locator("#hm-add-group").is_visible())
    # drag Wiki (Other) into Network's card
    pg.locator('.hm-cell', has_text="Wiki").drag_to(pg.locator('.hm-group', has_text="Network").locator(".hm-grid"), target_position={"x": 300, "y": 40}); pg.wait_for_timeout(800)
    print("network now:", pg.locator('.hm-group', has_text="Network").locator(".hm-label").all_inner_texts())
    # drag Infrastructure card before Media card
    pg.locator('[data-gdrag]', has_text="Infrastructure").drag_to(pg.locator('.hm-group').first); pg.wait_for_timeout(800)
    print("group order:", pg.locator(".hm-group h2").all_inner_texts())
    pg.screenshot(path=f"/tmp/t/hm-groups-edit-{w}.png", full_page=True)
    # rename + delete group
    pg.locator('[data-hm-group]', has_text="Network").click(); pg.wait_for_timeout(200); pg.fill("#gp-name", "Networking"); pg.click("#gp-save"); pg.wait_for_timeout(600)
    pg.locator('[data-hm-group]', has_text="Networking").click(); pg.wait_for_timeout(200); pg.click("#gp-delete"); pg.wait_for_timeout(300)
    print("group delete confirm:", pg.locator("#c-msg").inner_text()); pg.click("#c-ok"); pg.wait_for_timeout(700)
    print("groups after delete:", pg.locator(".hm-group h2").all_inner_texts(), "| other:", pg.locator('.hm-group', has_text="Other").locator(".hm-label").all_inner_texts())
    pg.click("#hm-edit"); pg.wait_for_timeout(200)
    # tiles
    post("/api/links/options", {"layout": "tiles"}); pg.goto(B + "/"); pg.wait_for_timeout(4000)
    print("tiles: pinned", pg.locator(".hm-pinned .hm-cell").count(), "| list", pg.locator(".hm-list .hm-cell").count(), "| badges", pg.locator(".hm-badge").all_inner_texts())
    pg.screenshot(path=f"/tmp/t/hm-tiles-{w}.png", full_page=True)
    pg.fill("#hm-search", "nas"); pg.wait_for_timeout(200); print("search nas:", names())
    pg.fill("#hm-search", "zzz"); pg.wait_for_timeout(200); print("search none:", pg.locator(".empty-state").inner_text())
    pg.fill("#hm-search", "")
    # new tab option + link target
    print("target:", pg.locator(".hm-tile").first.get_attribute("target"))
    post("/api/links/options", {"new_tab": False, "layout": "icons"}); pg.goto(B + "/"); pg.wait_for_timeout(1500)
    print("target off:", pg.locator(".hm-app").first.get_attribute("target"))
    post("/api/links/options", {"new_tab": True})
    # remove an uploaded icon
    mid = [l for l in post("/api/links/options", {})["links"] if l["name"] == "Media"][0]
    print("media has icon:", bool(mid["icon_url"]))
    print("icon fetch:", pg.evaluate("async u => (await fetch(u)).headers.get('content-type')", mid["icon_url"]))
    print("errors:", errs); b.close()
