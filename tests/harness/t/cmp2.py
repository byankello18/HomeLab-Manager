import sys; sys.path.insert(0, "/tmp/t"); from apic import call
from playwright.sync_api import sync_playwright
call("/api/proxmox/recheck", {})
for W in (1440, 390):
  with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":1000}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(3000)
    for k in ("pve:pve1:101", "pve:pve2:n:pve-solo", "pve:pve1:103"):
        if W == 1440:
            pg.locator(f".sv-side [data-sv='{k}']").first.click(); pg.wait_for_timeout(1000)
            pg.locator(".sv-view").screenshot(path=f"/tmp/t/cmp2-{k.replace(':','_')}.png")
    if W == 390:
        pg.locator("[data-m-open='pve:pve1']").first.click(); pg.wait_for_timeout(1500)
        pg.screenshot(path="/tmp/t/cmp2-phone-cluster.png", full_page=True)
        pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(2500)
        pg.locator("[data-m-open='pve:pve1:100']").first.click(); pg.wait_for_timeout(1500)
        pg.screenshot(path="/tmp/t/cmp2-phone-guest.png", full_page=True)
    print(W, "errs", errs)
