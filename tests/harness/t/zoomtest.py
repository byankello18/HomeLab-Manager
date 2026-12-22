from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    pg.goto(B + "/"); pg.wait_for_timeout(700)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2000)
    pg.goto(B + "/#dns"); pg.wait_for_timeout(2500)
    pg.add_style_tag(content="html { zoom: .88; }"); pg.wait_for_timeout(300)
    print(pg.evaluate("[innerWidth, document.documentElement.clientWidth, matchMedia('(max-width: 760px)').matches]"))
    pg.screenshot(path="/tmp/t/z-dns.png")
    pg.click("#dn-add"); pg.wait_for_timeout(500); pg.screenshot(path="/tmp/t/z-modal.png")
    print(pg.evaluate("JSON.stringify(document.querySelector('.appnav').getBoundingClientRect())"))
    b.close()
