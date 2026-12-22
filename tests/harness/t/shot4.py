from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":1440,"height":900}); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
    msgs=[]; pg.on("dialog", lambda d: (msgs.append(d.message), d.dismiss()))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    pg.screenshot(path="/tmp/t/self.png", clip={"x":0,"y":0,"width":1440,"height":560})
    pg.click("article.card.self button[data-action=reboot]"); pg.wait_for_timeout(300)
    print("reboot confirm:", msgs[-1].replace("\n"," | ") if msgs else None)
    print("errors:", errs); b.close()
