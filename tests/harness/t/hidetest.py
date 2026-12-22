import json
exec(open("/tmp/t/dnsapi.py").read().split('print(req("/api/login"')[0])
req("/api/login",{"username":"admin","password":"correct horse"})
subs=req("/api/dns")[1]["subnets"]; print([(s["cidr"],s["name"],s["source"],s["hidden"]) for s in subs])
print(req("/api/dns/subnets/hide",{"cidr":subs[-1]["cidr"],"hidden":True}), req("/api/dns/subnets/hide",{"cidr":"junk","hidden":True}))
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    for w,h in ((1400,800),(420,860)):
        pg = b.new_page(viewport={"width": w, "height": h}); pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(500)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1000)
        pg.goto("http://127.0.0.1:8099/#dns"); pg.wait_for_timeout(2000)
        if w > 800:
            print("tabs:", pg.locator("#dn-tabs button").all_inner_texts())
            pg.screenshot(path=f"/tmp/t/hid-tabs.png", clip={"x":0,"y":60,"width":1400,"height":160})
            pg.click("[data-dn-show-hidden]"); pg.wait_for_timeout(200)
            print("shown:", pg.locator("#dn-tabs button").all_inner_texts())
            pg.screenshot(path=f"/tmp/t/hid-tabs2.png", clip={"x":0,"y":60,"width":1400,"height":160})
            pg.click("[data-dn-edit-subnet]") if pg.locator("[data-dn-edit-subnet]").count() else None
            pg.wait_for_timeout(300); pg.screenshot(path="/tmp/t/hid-modal.png")
            pg.keyboard.press("Escape"); pg.locator("#dn-sub-modal [data-close]").click() if pg.locator("#dn-sub-modal.open").count() else None; pg.goto("http://127.0.0.1:8099/#settings/dns"); pg.wait_for_timeout(1200)
            pg.screenshot(path="/tmp/t/hid-settings.png")
            pg.locator("[data-dz-net]").first.uncheck(); pg.wait_for_timeout(500)
        else:
            print("pick:", pg.locator("#dn-pick option").all_inner_texts())
        pg.close()
    print("errors:", errs); b.close()
print([(s["cidr"],s["hidden"]) for s in req("/api/dns")[1]["subnets"]])
