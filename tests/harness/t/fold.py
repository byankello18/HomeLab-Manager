from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for w, h in ((1400, 900), (390, 844)):
        pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=2 if w < 500 else 1)
        pg.goto(B + "/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
        pg.goto(B + "/#settings/integrations"); pg.wait_for_timeout(1500)
        pg.locator(".di-setup").scroll_into_view_if_needed()
        print(w, "open:", pg.locator(".di-setup").get_attribute("open"), "| pre visible:", pg.locator("#di-dc-cmd").is_visible())
        pg.screenshot(path=f"/tmp/t/fold-{w}.png")
        pg.locator(".di-setup summary").click(); pg.wait_for_timeout(200); print(" after click:", pg.locator("#di-dc-cmd").is_visible())
        if w < 500:
            pg.goto(B + "/#dns"); pg.wait_for_timeout(2500); print(" tiles:", pg.locator(".dn-tiles").inner_text().replace("\n", " | "))
            pg.screenshot(path="/tmp/t/fold-dns.png")
        pg.close()
    b.close()
