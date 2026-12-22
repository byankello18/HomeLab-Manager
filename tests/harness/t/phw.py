from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":390,"height":900})
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    for n in ["monitoring","monitoring/rules","monitoring/devices","monitoring/plan","monitoring/history"]:
        pg.goto("http://127.0.0.1:8099/#"+n); pg.reload(); pg.wait_for_timeout(2500)
        print(n, pg.evaluate("(()=>{const v=document.querySelector('.mo-view'); const w=v.getBoundingClientRect().width; v.innerHTML='<div>short</div>'; return [w, v.getBoundingClientRect().width, innerWidth]})()"))
