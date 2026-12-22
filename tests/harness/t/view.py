from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1400,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.evaluate("localStorage.setItem('homelabmgr-layout','grid')")
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.click('[data-apptab="servers"]'); pg.wait_for_timeout(2000)
    keys=pg.evaluate("[...document.querySelectorAll('.sv-side .sv-vm')].map(e=>e.dataset.sv)")
    vc=[k for k in keys if k.startswith('vc:')][:1]; ssh=[k for k in keys if not k.startswith('vc:')][:1]
    for k,n in [(x,"vc") for x in vc]+[(x,"ssh") for x in ssh]:
        pg.locator(f'.sv-side [data-sv="{k}"]').click(); pg.wait_for_timeout(700)
        print(n, "chev:", pg.locator(".sv-view .chev").count(), "toggle:", pg.locator(".sv-view [data-toggle]").count(), "back:", pg.locator(".sv-view [data-sv='']").count(), "body:", pg.locator(".sv-view .vc-body, .sv-view .chart").count())
        pg.locator(".sv-view").screenshot(path=f"/tmp/t/view-{n}.png")
    pg.locator('.sv-side [data-sv="ups"]').click(); pg.wait_for_timeout(500); print("ups back:", pg.locator(".sv-view [data-sv='']").count())
    print("errors:", errs); b.close()
