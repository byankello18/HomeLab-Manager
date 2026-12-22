from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":1280,"height":900}); errs=[]; native=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("dialog",lambda d:(native.append(d.message),d.dismiss()))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    print("login page version:", pg.inner_text(".login-ver"))
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    print("header version:", pg.inner_text("#about-btn"))
    pg.click("#about-btn"); pg.wait_for_timeout(800)
    pg.screenshot(path="/tmp/t/about.png")
    pg.set_input_files("#ab-file", "/tmp/t/up/good.tar.gz"); pg.wait_for_timeout(200)
    print("file label:", pg.inner_text("#ab-file-label"), "| install enabled:", pg.is_enabled("#ab-install"))
    pg.fill("#ab-pass","wrong"); pg.click("#ab-install"); pg.wait_for_timeout(800)
    print("wrong pw toast:", pg.inner_text("#toast"))
    pg.fill("#ab-pass","correct horse"); pg.click("#ab-install"); pg.wait_for_timeout(1700)
    print("progress:", pg.inner_text(".up-progress").replace("\n"," | "))
    pg.screenshot(path="/tmp/t/about_progress.png")
    with pg.expect_navigation(timeout=20000):
        pass
    pg.wait_for_timeout(1500)
    print("after reload, header version:", pg.inner_text("#about-btn"), "| still signed in:", pg.is_visible("#app"))
    print("NATIVE dialogs:", native, "| errors:", errs); b.close()
