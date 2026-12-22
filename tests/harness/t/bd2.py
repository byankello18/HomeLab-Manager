from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page()
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    r = pg.request.post("http://127.0.0.1:8099/api/brand/logo", headers={"X-Homelabmgr":"1","Content-Type":"image/png"}, data=open("/tmp/bd/cockatiel.png","rb").read())
    print("logo", r.status)
    pg.reload(); pg.wait_for_timeout(4000)
    print("brand", pg.request.get("http://127.0.0.1:8099/api/brand").json().get("icons_from"))
    r = pg.request.get("http://127.0.0.1:8099/api/brand/icon?s=badge"); open("/tmp/bd/served2.png","wb").write(r.body()); print("badge", r.status)
    # put the default logo back
    print("reset", pg.request.delete("http://127.0.0.1:8099/api/brand/logo", headers={"X-Homelabmgr":"1"}).status)
