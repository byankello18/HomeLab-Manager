from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for w in (1400, 420):
        pg=b.new_page(viewport={"width":w,"height":900}); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
        pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
        pg.screenshot(path=f"/tmp/t/top-{w}.png", clip={"x":0,"y":0,"width":w,"height":330 if w>500 else 520})
        pg.click("#settings-btn"); pg.wait_for_timeout(1000)
        pg.screenshot(path=f"/tmp/t/set-defaults-{w}.png", full_page=True)
        if w > 500:
            for t in ("credentials","vcenter","web","backup"):
                pg.click(f'[data-stab="{t}"]'); pg.wait_for_timeout(600)
                print(t, pg.evaluate("location.hash"), "| visible sections:", pg.locator(".settings > section.on h4").all_inner_texts())
            pg.screenshot(path="/tmp/t/set-backup.png", full_page=True)
            pg.reload(); pg.wait_for_timeout(1500)
            print("after reload:", pg.evaluate("location.hash"), pg.locator(".settings > section.on h4").all_inner_texts(), "dash hidden:", pg.locator("#dash-view").is_hidden())
            pg.go_back(); pg.wait_for_timeout(600); print("back ->", pg.evaluate("location.hash"), pg.locator(".settings > section.on h4").all_inner_texts())
            pg.click("#settings-back"); pg.wait_for_timeout(500); print("dashboard shown:", pg.locator("#dash-view").is_visible(), pg.evaluate("location.hash"))
        print(w, "errors:", errs)
    b.close()
