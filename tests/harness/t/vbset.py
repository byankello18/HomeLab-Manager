from playwright.sync_api import sync_playwright
import subprocess
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1400,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.wait_for_timeout(1500)
    print("options:", pg.locator("#vb-host option").all_inner_texts())
    pg.click("#vb-save"); pg.wait_for_timeout(800); print("save unlinked:", pg.inner_text("#vb-msg"))
    pg.fill("#vb-user","admin"); pg.click("#vb-test"); pg.wait_for_timeout(800); print("no vm:", pg.inner_text("#vb-msg"))
    pg.select_option("#vb-host","win01.example.home"); print("placeholder:", pg.get_attribute("#vb-url","placeholder"))
    pg.fill("#vb-url","https://127.0.0.1:9419"); pg.fill("#vb-pass","bad"); pg.click("#vb-test"); pg.wait_for_timeout(1500); print("bad pw:", pg.inner_text("#vb-msg"))
    pg.check("#vb-verify"); pg.fill("#vb-pass","pw"); pg.click("#vb-test"); pg.wait_for_timeout(1500); print("verify:", pg.inner_text("#vb-msg"))
    pg.uncheck("#vb-verify"); pg.click("#vb-test"); pg.wait_for_timeout(1500); print("good:", pg.inner_text("#vb-msg"))
    pg.click("#vb-save"); pg.wait_for_timeout(2000); print("saved:", pg.inner_text("#vb-msg"), "| pass ph:", pg.get_attribute("#vb-pass","placeholder"))
    pg.locator("#vb-host").scroll_into_view_if_needed(); pg.wait_for_timeout(300)
    pg.evaluate("document.getElementById(\"vb-host\").closest(\".field\").previousElementSibling.scrollIntoView()"); pg.wait_for_timeout(300)
    pg.screenshot(path="/tmp/t/vb-settings.png")
    print(subprocess.run(["python3","/tmp/t/vbfake.py"],capture_output=True,text=True).stdout)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(2000)
    pg.locator('.sv-side [data-sv^="veeam:"]').first.click(); pg.wait_for_timeout(800)
    pg.screenshot(path="/tmp/t/vb-page.png", full_page=True)
    print("errs:", errs)
