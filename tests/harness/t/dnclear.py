from playwright.sync_api import sync_playwright
import json
B = "http://127.0.0.1:8099"
dcn = lambda: len(json.load(open("/tmp/t/fakedc.json"))["zones"]["example.home"])
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1400, "height": 1000}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B + "/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1200)
    before = dcn()
    pg.goto(B + "/#settings/integrations"); pg.wait_for_timeout(1500)
    print("disconnect visible:", pg.locator("#di-dc-remove").is_visible())
    pg.click("#di-dc-remove"); pg.wait_for_timeout(300); print("confirm:", pg.locator("#c-title").inner_text()); pg.click("#c-ok"); pg.wait_for_timeout(1000)
    print("msg:", pg.locator("#di-dc-msg").inner_text(), "| select:", repr(pg.input_value("#di-dc")), "| button hidden:", pg.locator("#di-dc-remove").is_hidden())
    pg.goto(B + "/#settings/dns"); pg.wait_for_timeout(1000)
    pg.screenshot(path="/tmp/t/dn-over.png")
    pg.click("#dz-clear"); pg.wait_for_timeout(500); print("clear confirm:", pg.locator("#c-ok").inner_text()); pg.click("#c-ok"); pg.wait_for_timeout(1000)
    print("toast:", pg.locator("#toast").inner_text(), "| list:", len(json.load(open("/tmp/t/state/dns.json"))["records"]), "| DC unchanged:", dcn() == before)
    pg.goto(B + "/#settings/integrations"); pg.wait_for_timeout(1200)
    pg.select_option("#di-dc", "win01.example.home"); pg.click("#di-dc-save"); pg.wait_for_timeout(1000)
    pg.goto(B + "/#dns"); pg.wait_for_timeout(3000)
    print("prompt:", pg.locator(".dn-import").inner_text().replace("\n", " | "))
    print("errors:", errs); b.close()
