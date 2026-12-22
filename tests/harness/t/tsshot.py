import os, subprocess, time
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1400,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#settings/tailscale"); pg.reload(); pg.wait_for_timeout(2000)
    pg.locator("#ts-main").screenshot(path="/tmp/t/ts-1.png")
    os.symlink("/tmp/t/ts-fake", "/tmp/t/bin/tailscale")
    pg.reload(); pg.wait_for_timeout(2000); pg.locator("#ts-main").screenshot(path="/tmp/t/ts-2.png")
    pg.check("#ts-adv"); pg.click("#ts-connect"); pg.wait_for_timeout(3000)
    pg.locator("#ts-main").screenshot(path="/tmp/t/ts-3.png")
    pg.locator(".ts-qr").screenshot(path="/tmp/t/ts-qr.png")
    open("/tmp/t/ts.login","w").write("1"); open("/tmp/t/ts.approved","w").write("1"); pg.wait_for_timeout(5000)
    pg.locator("#ts-main").screenshot(path="/tmp/t/ts-4.png")
    print("uplog", open("/tmp/t/ts.uplog").read())
    print("errs", errs)
