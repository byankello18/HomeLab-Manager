from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":390,"height":844})
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    for h in ["#monitoring/plan", "#monitoring", "#monitoring/rules", "#monitoring/devices", "#servers"]:
        pg.goto("http://127.0.0.1:8099/" + h); pg.reload(); pg.wait_for_timeout(2500)
        print(h, pg.evaluate("document.documentElement.scrollWidth"), pg.evaluate("""[...document.querySelectorAll('#app *')].filter(e=>e.getBoundingClientRect().right>392 && e.offsetParent && !e.closest('.mo-side')).slice(0,4).map(e=>e.tagName+'.'+e.className+' '+Math.round(e.getBoundingClientRect().right))"""))
