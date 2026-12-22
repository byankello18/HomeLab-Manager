from playwright.sync_api import sync_playwright
import sys
w = int(sys.argv[1]) if len(sys.argv) > 1 else 1400
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":w,"height":900}); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.add_init_script('localStorage.setItem("updash-expanded", JSON.stringify(["vm1.lan"]))')
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2000)
    pg.screenshot(path=f"/tmp/t/vs-full-{w}.png", full_page=True)
    print("errors:", errs); b.close()
