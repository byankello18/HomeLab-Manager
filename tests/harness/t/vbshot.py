from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    pg=b.new_page(viewport={"width":1400,"height":1000}); pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(1500)
    pg.locator(".sv-hd").click(); pg.wait_for_timeout(600); pg.screenshot(path="/tmp/t/vb-health.png", full_page=True)
    pg.locator('.sv-side [data-sv^="veeam:"]').click(); pg.wait_for_timeout(800); pg.screenshot(path="/tmp/t/vb-page.png", full_page=True)
    pg.locator('.sv-side .sv-vm', has_text="Jellyfin").first.click(); pg.wait_for_timeout(800); pg.locator(".sv-view").screenshot(path="/tmp/t/vb-vm.png")
    pg.set_viewport_size({"width":390,"height":844}); pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(1500)
    pg.screenshot(path="/tmp/t/vb-m.png", full_page=True)
    pg.locator('[data-m-open^="veeam:"]').first.click(); pg.wait_for_timeout(1000); pg.screenshot(path="/tmp/t/vb-m-page.png", full_page=True)
    print(errs); b.close()
