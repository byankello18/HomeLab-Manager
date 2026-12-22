from playwright.sync_api import sync_playwright
import sys
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    for w,h,name in ((1400,1000,"d"),(1000,1100,"m2"),(390,844,"m")):
        pg=b.new_page(viewport={"width":w,"height":h}, device_scale_factor=1 if w>500 else 2); pg.on("pageerror",lambda e:errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2000)
        pg.click('[data-apptab="servers"]') if w>760 else pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(1500)
        if w>760: pg.locator('.sv-side [data-sv="ups"]').first.click()
        else: pg.locator('.sv-m [data-m-open="ups"], .sv-m [data-sv="ups"]').first.click()
        pg.wait_for_timeout(1200)
        if w>760:
            bx=pg.locator(".ups-c24").bounding_box(); pg.mouse.move(bx["x"]+bx["width"]*.6, bx["y"]+60); pg.wait_for_timeout(300)
        pg.screenshot(path=f"/tmp/t/ups-{name}.png", full_page=True)
    print("errors:", errs); b.close()
