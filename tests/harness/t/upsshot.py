import sys, time
from playwright.sync_api import sync_playwright
tag = sys.argv[1] if len(sys.argv) > 1 else "a"
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    for w,h,mob in ((1400,700,False),(412,800,True)):
        pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=2 if mob else 1, is_mobile=mob, has_touch=mob); pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(500)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1000)
        pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(2500)
        if not mob:
            box = pg.locator(".ups-spark").bounding_box()
            if box: pg.mouse.move(box["x"] + box["width"]*0.6, box["y"] + 15); pg.wait_for_timeout(200)
            pg.screenshot(path=f"/tmp/t/ups-{tag}-d.png", clip={"x":0,"y":0,"width":1400,"height":260})
        else:
            pg.screenshot(path=f"/tmp/t/ups-{tag}-m.png", clip={"x":0,"y":0,"width":412,"height":420})
        pg.close()
    print("errors:", errs); b.close()
