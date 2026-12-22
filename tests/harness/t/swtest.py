from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":390,"height":844}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    print("sw:", pg.evaluate("navigator.serviceWorker.register('/sw.js',{scope:'/'}).then(r=>navigator.serviceWorker.ready).then(r=>r.active?.scriptURL).catch(e=>'ERR '+e)"))
    for h in ["", "devices", "rules"]:
        pg.goto("http://127.0.0.1:8099/#monitoring" + ("/" + h if h else "")); pg.reload(); pg.wait_for_timeout(2500)
        pg.screenshot(path=f"/tmp/t/mo-phone-{h or 'ov'}.png")
    print("errs", errs)
