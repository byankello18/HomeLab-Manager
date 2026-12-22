from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":1280,"height":820}); errs=[]; native=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("dialog",lambda d:(native.append(d.message),d.dismiss()))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    sel=lambda h,a: f'button[data-host="{h}"][data-action="{a}"]'
    def shot(name): pg.wait_for_timeout(250); pg.screenshot(path=f"/tmp/t/c_{name}.png")
    def is_open(): return pg.evaluate("document.getElementById('confirm-modal').classList.contains('open')")
    jobs=lambda: pg.evaluate("jobs.length")
    # 1 upgrade -> cancel
    n0=jobs(); pg.click(sel("vm1.lan","upgrade")); shot("upgrade"); print("upgrade dialog:", pg.inner_text("#c-title"), "|", pg.inner_text("#c-msg").replace("\n"," "))
    pg.click("#c-cancel"); pg.wait_for_timeout(300); print("  cancel -> closed:", not is_open(), "| job started:", jobs()!=n0)
    # 2 reboot self -> escape
    pg.click(sel("nginx.example.home","reboot")); shot("reboot_self"); print("reboot self:", pg.inner_text("#c-title"), "| button:", pg.inner_text("#c-ok"))
    pg.keyboard.press("Escape"); pg.wait_for_timeout(300); print("  escape -> closed:", not is_open(), "| job started:", jobs()!=n0)
    # 3 refresh -> no dialog, runs
    pg.click(sel("vm2.lan","refresh")); pg.wait_for_timeout(600); print("refresh: dialog shown:", is_open(), "| job started:", jobs()!=n0)
    pg.keyboard.press("Escape"); pg.wait_for_timeout(3000)
    # 4 update all -> OK
    pg.click("#update-all"); shot("updateall"); print("update all:", pg.inner_text("#c-title"))
    n1=jobs(); pg.click("#c-ok"); pg.wait_for_timeout(1000); print("  OK -> jobs started:", jobs()-n1)
    pg.wait_for_timeout(3500)
    # 5 docker update
    pg.click('button[data-dhost="vm1.lan"][data-daction="update"][data-cname="npm-app"]'); shot("docker"); print("docker update:", pg.inner_text("#c-title"))
    pg.click("#c-cancel"); pg.wait_for_timeout(200)
    pg.click('button[data-dhost="vm1.lan"][data-daction="update"][data-cnames]'); shot("docker_all"); print("docker update all:", pg.inner_text("#c-title"), "|", pg.inner_text("#c-msg").replace("\n"," ")[:160])
    pg.click("#c-cancel"); pg.wait_for_timeout(200)
    # 6 remove -> backdrop click cancels
    pg.click('button[data-remove="vm2.lan"]'); shot("remove"); print("remove:", pg.inner_text("#c-title"))
    pg.mouse.click(5,5); pg.wait_for_timeout(300); print("  backdrop -> closed:", not is_open(), "| vm2 still listed:", pg.locator('button[data-remove="vm2.lan"]').count()==1)
    print("NATIVE browser dialogs:", native, "| page errors:", errs); b.close()
