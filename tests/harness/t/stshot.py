import sys
from playwright.sync_api import sync_playwright
W=int(sys.argv[1])
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(4000)
    pg.screenshot(path=f"/tmp/t/st-view-{W}.png", full_page=True)
    pg.click('.mo-runnow[data-step="s3"]'); pg.wait_for_timeout(500); pg.screenshot(path=f"/tmp/t/st-ask-{W}.png"); pg.click("#c-cancel") if pg.locator("#c-cancel").count() else pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
    pg.click("#mo-edit"); pg.wait_for_timeout(500)
    pg.click('[data-add-step="0"]'); pg.wait_for_timeout(300)
    opt = pg.eval_on_selector('select[data-add="0:1"]', "s => s.querySelectorAll('optgroup')[0].querySelectorAll('option')[0].value")
    pg.select_option('select[data-add="0:1"]', opt); pg.wait_for_timeout(300)
    pg.fill('input[data-sw="0:0"]', "2"); pg.dispatch_event('input[data-sw="0:0"]', "input"); pg.wait_for_timeout(200)
    pg.screenshot(path=f"/tmp/t/st-edit-{W}.png", full_page=True)
    pg.click("#mo-plan-save"); pg.wait_for_timeout(2500)
    print("msg:", pg.inner_text("#mo-plan-msg"), "editing:", pg.locator("#mo-edit").count() == 0)
    print("errs", errs)
