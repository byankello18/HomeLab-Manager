from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    errs=[]
    pg=b.new_page(viewport={"width":1440,"height":900}); pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8098/"); pg.wait_for_timeout(1200); pg.screenshot(path="/tmp/t/empty.png")
    pg.click("#add-vm"); pg.wait_for_timeout(300); pg.screenshot(path="/tmp/t/add.png")
    pg=b.new_page(viewport={"width":1440,"height":900}); pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(1500); pg.screenshot(path="/tmp/t/full.png", full_page=True)
    pg=b.new_page(viewport={"width":390,"height":844}); pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(1500); pg.screenshot(path="/tmp/t/mobile.png")
    print("page errors:", errs); b.close()
