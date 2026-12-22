import sys
from playwright.sync_api import sync_playwright
W = int(sys.argv[1])
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":1000}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    for host in ("jf.lan", "win01.example.home", "vm1.lan"):
        pg.goto(f"http://127.0.0.1:8099/#servers/{host}"); pg.reload(); pg.wait_for_timeout(3000)
        sec = pg.locator(".section", has=pg.locator("h2", has_text="Scheduled"))
        if sec.count():
            sec.first.scroll_into_view_if_needed(); bb = sec.first.bounding_box()
            pg.screenshot(path=f"/tmp/t/sch-{host}-{W}.png", clip={"x": bb["x"]-6, "y": bb["y"]-6, "width": bb["width"]+12, "height": bb["height"]+12})
        else: print("no section on", host)
    # edit the Linux schedule
    pg.goto("http://127.0.0.1:8099/#servers/jf.lan"); pg.reload(); pg.wait_for_timeout(3000)
    pg.click("[data-au-edit]"); pg.wait_for_timeout(400)
    sec = pg.locator(".sch-edit").first; sec.scroll_into_view_if_needed(); bb = sec.bounding_box()
    pg.screenshot(path=f"/tmp/t/sch-edit-{W}.png", clip={"x": bb["x"]-6, "y": bb["y"]-6, "width": bb["width"]+12, "height": bb["height"]+12})
    pg.click("[data-sch-cancel]")
    # edit a Windows task
    pg.goto("http://127.0.0.1:8099/#servers/win01.example.home"); pg.reload(); pg.wait_for_timeout(3000)
    pg.click('[data-wt="0"][data-wt-do="edit"]'); pg.wait_for_timeout(400)
    t = pg.locator(".sch-task").first; t.scroll_into_view_if_needed(); bb = t.bounding_box()
    pg.screenshot(path=f"/tmp/t/sch-wedit-{W}.png", clip={"x": bb["x"]-6, "y": bb["y"]-6, "width": bb["width"]+12, "height": bb["height"]+12})
    print("errs", errs)
