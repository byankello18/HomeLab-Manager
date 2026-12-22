from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":1280,"height":900}); errs=[]; blocked=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    # behave like an ad/tracker blocker
    pg.route("**/*collect*", lambda r: (blocked.append(r.request.url), r.abort("blockedbyclient")))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    pg.locator('button[data-recheck]').first.click(); pg.wait_for_timeout(600)
    print("recheck one:", pg.inner_text("#toast"))
    pg.wait_for_timeout(5000)
    pg.click("#recheck-all"); pg.wait_for_timeout(600)
    print("recheck all:", pg.inner_text("#toast"))
    print("blocked requests:", blocked, "| version shown:", pg.inner_text("#about-btn"), "| errors:", errs); b.close()
