import sys
from playwright.sync_api import sync_playwright
W = int(sys.argv[1]) if len(sys.argv) > 1 else 1440
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(3000)
    print("view: disabled inputs", pg.eval_on_selector_all(".mo-edit input, .mo-edit select", "e=>e.filter(x=>x.disabled).length+'/'+e.length"), "stepbars", pg.locator(".mo-stepbar").count(), "draggable", pg.eval_on_selector(".mo-chip", "e=>e.draggable"))
    pg.screenshot(path=f"/tmp/t/ed-view-{W}.png", full_page=True)
    pg.click("#mo-edit"); pg.wait_for_timeout(500)
    print("edit: disabled", pg.eval_on_selector_all(".mo-edit input, .mo-edit select", "e=>e.filter(x=>x.disabled).length"), "stepbars", pg.locator(".mo-stepbar").count(), "save disabled", pg.eval_on_selector("#mo-plan-save","e=>e.disabled"))
    pg.screenshot(path=f"/tmp/t/ed-edit-{W}.png", full_page=True)
    pg.fill('input[data-st="0"][data-f="pct"]', "85"); pg.dispatch_event('input[data-st="0"][data-f="pct"]', "input"); pg.wait_for_timeout(300)
    print("after change save disabled", pg.eval_on_selector("#mo-plan-save","e=>e.disabled"))
    pg.click("#mo-cancel"); pg.wait_for_timeout(400); pg.screenshot(path=f"/tmp/t/ed-cancel-{W}.png")
    pg.click("#c-ok"); pg.wait_for_timeout(500)
    print("after discard pct", pg.eval_on_selector('input[data-st="0"][data-f="pct"]',"e=>e.value"), "edit btn", pg.locator("#mo-edit").count())
    pg.click("#mo-edit"); pg.wait_for_timeout(300); pg.fill('input[data-st="0"][data-f="name"]', "Media and extras"); pg.dispatch_event('input[data-st="0"][data-f="name"]', "input")
    pg.click("#mo-plan-save"); pg.wait_for_timeout(2500)
    print("after save: edit btn", pg.locator("#mo-edit").count())
    print("errs", errs)
