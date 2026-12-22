from playwright.sync_api import sync_playwright
import sys
w = int(sys.argv[1]) if len(sys.argv) > 1 else 1400
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": w, "height": 950}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append("console: " + m.text) if m.type == "error" else None)
    pg.goto(B + "/"); pg.wait_for_timeout(700)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    print("tabs:", pg.locator("#tabnav button").all_inner_texts())
    pg.goto(B + "/#dns"); pg.wait_for_timeout(2500)
    print("subnet tabs:", [t.replace("\n", " ") for t in pg.locator("#dn-tabs button").all_inner_texts()])
    print("strip:", pg.locator("#dn-sync").inner_text().replace("\n", " | "))
    print("rows:", pg.locator(".dn-map tbody tr").count(), "| used:", pg.locator(".dn-map tr.used").count(), "| facts:", pg.locator(".dn-facts").inner_text())
    pg.screenshot(path=f"/tmp/t/dn-map-{w}.png")
    pg.click('[data-dn-filter="used"]'); pg.wait_for_timeout(300); print("used rows:", pg.locator(".dn-map tbody tr").count())
    pg.screenshot(path=f"/tmp/t/dn-used-{w}.png", full_page=True)
    pg.click('[data-dn-filter="all"]')
    # add from a free address
    pg.locator('tr.free [data-dn-new]').first.click(force=True); pg.wait_for_timeout(300)
    print("modal ip:", pg.input_value("#dr-ip"), "| ptr shown:", pg.locator("#dr-ptr-row").is_visible(), "| where:", pg.locator("#dr-where").inner_text())
    pg.fill("#dr-name", f"monitor-{w}"); pg.fill("#dr-note", "monitoring")
    pg.screenshot(path=f"/tmp/t/dn-rec-{w}.png")
    pg.click("#dr-save"); pg.wait_for_timeout(1500); print("toast:", pg.locator("#toast").inner_text())
    # ip hint warnings
    pg.click("#dn-add"); pg.wait_for_timeout(200); pg.fill("#dr-ip", "192.0.2.150"); pg.wait_for_timeout(200)
    print("hint:", pg.locator("#dr-ip-hint").inner_text()); pg.locator("#dn-rec-modal [data-close]").click()
    # all records + search
    pg.click('[data-dn-view="all"]'); pg.wait_for_timeout(300); print("all rows:", pg.locator(".dn-table tbody tr").count())
    pg.screenshot(path=f"/tmp/t/dn-all-{w}.png", full_page=True)
    pg.fill("#dn-search", "phone"); pg.wait_for_timeout(300); print("search devices:", pg.locator("#dn-main").inner_text().replace("\n", " | ")[:200])
    pg.fill("#dn-search", ""); pg.wait_for_timeout(200)
    # differences
    pg.click("[data-dn-recheck]"); pg.wait_for_timeout(2000)
    print("strip now:", pg.locator("#dn-sync").inner_text().replace("\n", " | "))
    pg.locator("[data-dn-diff]").first.click(); pg.wait_for_timeout(500)
    print("diff:", pg.locator("#dd-body").inner_text().replace("\n", " | ")[:400])
    pg.screenshot(path=f"/tmp/t/dn-diff-{w}.png")
    pg.wait_for_timeout(10)
    pg.wait_for_timeout(10)
    print("diff after:", pg.locator("#dd-body").inner_text().replace("\n", " | ")[:200])
    pg.locator("#dn-diff-modal [data-close]").click()
    # history + undo
    pg.click("#dn-history"); pg.wait_for_timeout(800); print("history:", pg.locator(".dh-list li").count())
    pg.screenshot(path=f"/tmp/t/dn-hist-{w}.png")
    pg.locator("[data-dh-undo]").first.click(); pg.wait_for_timeout(1500); print("undo toast:", pg.locator("#toast").inner_text())
    pg.locator("#dn-hist-modal [data-close]").click()
    # subnet edit (unifi one)
    pg.locator('[data-dn-view="192.168.30.0/24"]').click(); pg.wait_for_timeout(300)
    pg.click("[data-dn-edit-subnet]"); pg.wait_for_timeout(300); print("unifi subnet locked:", pg.locator("#ds-gw").is_disabled(), pg.locator("#ds-unifi").is_visible())
    pg.locator("#dn-sub-modal [data-close]").click()
    pg.screenshot(path=f"/tmp/t/dn-iot-{w}.png")
    # settings
    pg.goto(B + "/#settings/integrations"); pg.wait_for_timeout(1500)
    print("dc select:", pg.input_value("#di-dc"), "| unifi url:", pg.input_value("#di-u-url"), "| key ph:", pg.get_attribute("#di-u-key", "placeholder"))
    pg.click("#di-dc-test"); pg.wait_for_timeout(1000); print("dc test:", pg.locator("#di-dc-msg").inner_text())
    pg.click("#di-u-test"); pg.wait_for_timeout(1000); print("unifi test:", pg.locator("#di-u-msg").inner_text())
    pg.screenshot(path=f"/tmp/t/dn-integ-{w}.png", full_page=True)
    pg.goto(B + "/#settings/dns"); pg.wait_for_timeout(1000); print("zones:", pg.input_value("#dz-zones"))
    print("menu:", pg.locator("#snav").inner_text().replace("\n", " | "))
    print("errors:", errs); b.close()
