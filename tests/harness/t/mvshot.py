import sys
from playwright.sync_api import sync_playwright
W=int(sys.argv[1])
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(3500)
    pg.screenshot(path=f"/tmp/t/mv-view-{W}.png", full_page=True)
    pg.click("#mo-edit"); pg.wait_for_timeout(500)
    pg.screenshot(path=f"/tmp/t/mv-edit-{W}.png", full_page=True)
    # add a move to stage 3 (Apps), then switch stage 2 to "on battery"
    sel = 'select[data-add="2"]'
    opt = pg.eval_on_selector(sel, "s => [...s.querySelectorAll('optgroup')[1].querySelectorAll('option')].map(o=>o.value)")
    print("move options", len(opt))
    pg.select_option(sel, opt[0]); pg.wait_for_timeout(300)
    pg.select_option('select[data-st="1"][data-f="when"]', "batt"); pg.wait_for_timeout(300)
    pg.screenshot(path=f"/tmp/t/mv-edit2-{W}.png", full_page=True)
    pg.click("#mo-plan-save"); pg.wait_for_timeout(2500)
    print("msg:", pg.inner_text("#mo-plan-msg"))
    pg.select_option('select[data-st="1"][data-f="when"]', "pct") if pg.locator("#mo-edit").count()==0 else None
    print("errs", errs)
    pg.goto("http://127.0.0.1:8099/#monitoring"); pg.wait_for_timeout(2500)
    print(pg.inner_text(".mo-view .mo-list >> nth=1") if pg.locator(".mo-view .mo-list").count()>1 else "")
