from playwright.sync_api import sync_playwright
import sys; sys.path.insert(0,"/tmp/t"); from apic import call
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page()
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(4000)
    r = pg.request.get("http://127.0.0.1:8099/api/brand/icon?s=badge"); print("badge", r.status, len(r.body()), r.body()[16:24].hex())
    open("/tmp/bd/served-badge.png","wb").write(r.body())
print("icons_from", call("/api/brand").get("icons_from"))
call("/api/alerts/devices/test", {})
