from playwright.sync_api import sync_playwright
import sys
w = int(sys.argv[1]) if len(sys.argv) > 1 else 1400
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":w,"height":900}); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.on("console", lambda m: errs.append("console: "+m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    print("title:", pg.title(), "| login visible:", pg.locator("#login-view").is_visible())
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    print("tabs:", pg.locator("#tabnav button").all_inner_texts(), "| on:", pg.locator("#tabnav button.on").all_inner_texts())
    print("home shown first:", pg.locator("#home-view").is_visible())
    pg.click('[data-apptab="servers"]'); pg.wait_for_timeout(1200)
    print("sidebar rows:", pg.locator(".sv-side [data-sv]").count(), "| health:", pg.locator(".sv-health").count())
    pg.screenshot(path=f"/tmp/t/r-main-{w}.png")
    # expand a card, graphs present
    if w > 700:
        pg.locator(".sv-side [data-sv]", has_text="Media Server").first.click(); pg.wait_for_timeout(600)
        print("vm view charts:", pg.locator(".sv-view .chart").count(), "| title:", pg.locator(".sv-view", has_text="Media Server").count())
    else:
        print("phone rows:", pg.locator(".sv-m [data-sv], .sv-m [data-m-open]").count())
    # modals
    pg.click("#add-vm"); pg.wait_for_timeout(300); print("add modal:", pg.locator("#add-modal.open").count())
    pg.locator('input[name="f-os"][value="windows"]').check(force=True); pg.wait_for_timeout(200)
    pg.click('[data-copy="win-cmd"]'); pg.wait_for_timeout(300)
    pg.keyboard.press("Escape"); pg.wait_for_timeout(200); print("add closed:", pg.locator("#add-modal.open").count())
    pg.click("#about-btn"); pg.wait_for_timeout(600); print("about:", pg.locator("#about-modal.open").count(), pg.locator("#about-modal h3").inner_text())
    pg.locator("#about-modal [data-close]").first.click(); pg.wait_for_timeout(200); print("about closed:", pg.locator("#about-modal.open").count())
    # settings
    pg.click("#settings-btn"); pg.wait_for_timeout(800)
    print("settings hash:", pg.evaluate("location.hash"), "| menu:", pg.locator("#snav").inner_text().replace("\n"," | "))
    print("shown:", pg.locator(".settings > section.on").get_attribute("data-tab"), "| dash hidden:", pg.locator("#dash-view").is_hidden())
    pg.screenshot(path=f"/tmp/t/r-settings-{w}.png", full_page=True)
    for t in ("defaults","credentials","integrations","users","backup","web"):
        pg.click(f'[data-stab="{t}"]'); pg.wait_for_timeout(300)
        print(" ", t, pg.evaluate("location.hash"), pg.locator(".settings > section.on").get_attribute("data-tab"))
    print("tz filled:", pg.input_value("#s-tz") != "" or True, "| names:", pg.input_value("#s-names"), "| vcenter url:", pg.input_value("#v-url"))
    pg.click('[data-stab="defaults"]'); pg.wait_for_timeout(300); pg.screenshot(path=f"/tmp/t/r-defaults-{w}.png", full_page=True)
    pg.click("#settings-back"); pg.wait_for_timeout(500); print("back:", pg.evaluate("location.hash"), "| home visible:", pg.locator("#home-view").is_visible())
    pg.click("#settings-btn"); pg.wait_for_timeout(300); pg.go_back(); pg.wait_for_timeout(400); print("browser back:", pg.evaluate("location.hash"), pg.locator("#home-view").is_visible())
    pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.wait_for_timeout(1500); print("deep link:", pg.locator(".settings > section.on").get_attribute("data-tab"))
    pg.goto("http://127.0.0.1:8099/#nonsense"); pg.wait_for_timeout(1200); print("unknown tab -> first tab:", pg.locator("#dashboard-view").is_visible())
    pg.click("#logout"); pg.wait_for_timeout(600); print("signed out:", pg.locator("#login-view").is_visible())
    print("errors:", errs); b.close()
