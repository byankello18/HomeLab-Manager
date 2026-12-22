from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1440,"height":1000}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(3500)
    pg.click("#mo-edit"); pg.wait_for_timeout(300)
    n = pg.locator(".mo-stage").count()
    pg.click("#mo-add-stage"); pg.wait_for_timeout(300)
    i = n
    sel = f'select[data-add="{i}:0"]'
    pg.select_option(sel, pg.eval_on_selector(sel, "s => s.querySelectorAll('optgroup')[0].querySelectorAll('option')[0].value")); pg.wait_for_timeout(300)
    pg.click(f'[data-add-step="{i}"]'); pg.wait_for_timeout(300)
    sel = f'select[data-add="{i}:1"]'
    print("step 2 add menu:", pg.locator(sel).count())
    pg.select_option(sel, pg.eval_on_selector(sel, "s => s.querySelectorAll('optgroup')[0].querySelectorAll('option')[0].value")); pg.wait_for_timeout(300)
    pg.click("#mo-plan-save"); pg.wait_for_timeout(2500)
    print("save msg:", pg.inner_text("#mo-plan-msg") or "(none)", "| back in view:", pg.locator("#mo-edit").count() == 1)
    print("errs", errs)
