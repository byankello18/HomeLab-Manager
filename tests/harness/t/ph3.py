from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":390,"height":900})
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    for n in ["monitoring/plan", "settings/intervals", "settings/tailscale"]:
        pg.goto("http://127.0.0.1:8099/#" + n); pg.reload(); pg.wait_for_timeout(3000)
        pg.screenshot(path=f"/tmp/t/p3-{n.replace('/','_')}.png")
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.wait_for_timeout(2000); pg.click("#mo-edit"); pg.wait_for_timeout(500)
    pg.screenshot(path="/tmp/t/p3-edit.png")
