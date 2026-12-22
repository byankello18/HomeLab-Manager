from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    pg = b.new_page(viewport={"width": 1400, "height": 1000}); pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(500)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1000)
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.wait_for_timeout(1500)
    pg.click("[data-tn-edit=nas1]"); pg.wait_for_timeout(300)
    print(pg.evaluate("[document.getElementById('tn-form').hidden, getComputedStyle(document.getElementById('tn-form')).display, document.getElementById('tn-form').closest('[hidden]')?.id, document.getElementById('tn-form').parentElement.id, document.getElementById('tn-f-title').textContent]"))
    print(errs); b.close()
