from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_context(viewport={"width": 1440, "height": 900}).new_page()
    errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#servers/vm1.lan"); pg.wait_for_timeout(2500)
    print("platform/ntp:", pg.evaluate("() => [...document.querySelectorAll('.sv-vmcard dt')].filter(d => /Platform|NTP/.test(d.textContent)).map(d => d.textContent + ': ' + d.nextElementSibling.textContent.trim())"))
    pg.locator(".sv-vmcard").first.screenshot(path="/tmp/lxc-card.png")
    pg.click("#about-btn"); pg.wait_for_timeout(1500)
    print("about:", pg.inner_text("#about-modal .modal-body .sub"))
    print("errors:", errs)
