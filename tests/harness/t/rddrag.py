from playwright.sync_api import sync_playwright
import sys; sys.path.insert(0, "/tmp/t"); from apic import call
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1440,"height":1200}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(3500)
    pg.click("#mo-edit"); pg.wait_for_timeout(400)
    pg.drag_and_drop('[data-chip="1:1"]', '[data-drop="1:0"]'); pg.wait_for_timeout(400)
    pg.click("#mo-plan-save"); pg.wait_for_timeout(2500)
    print("errs", errs)
st = call("/api/plan")["conf"]["stages"][1]; print([(m["name"], m["step"]) for m in st["members"]])
