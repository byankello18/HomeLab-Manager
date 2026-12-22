from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1400,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.reload(); pg.wait_for_timeout(2000)
    print("early errs", errs, pg.url, pg.locator("#login-view").is_visible()); print([pg.locator(f"#integ-st-{k}").inner_text(timeout=3000) for k in ("vcenter","dc","unifi","ups","truenas","veeam")])
    pg.screenshot(path="/tmp/t/integ1.png", full_page=True)
    pg.click("#tn-add"); pg.wait_for_timeout(300); pg.locator("#integ-truenas").screenshot(path="/tmp/t/integ-tn.png")
    pg.set_viewport_size({"width":390,"height":844}); pg.wait_for_timeout(500)
    pg.locator("#integ-ups").screenshot(path="/tmp/t/integ-phone.png")
    print("errs", errs)
