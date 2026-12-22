from playwright.sync_api import sync_playwright
import time
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":1440,"height":1000}); errs=[]; native=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("dialog",lambda d:(native.append(d.message),d.dismiss()))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    pg.select_option("#sort","name"); pg.wait_for_timeout(300)
    card=lambda h: pg.locator("article.card").filter(has=pg.locator(f'button[data-remove="{h}"]'))
    strip=lambda h: card(h).locator(".strip")
    def st(h): 
        s=strip(h); return (s.get_attribute("class"), s.inner_text().replace("\n"," | ")) if s.count() else None
    logopen=lambda: pg.evaluate("document.getElementById('log-modal').classList.contains('open')")
    # package update
    pg.click('button[data-host="vm1.lan"][data-action="upgrade"]'); pg.click("#c-ok"); pg.wait_for_timeout(2600)
    print("vm1 running:", st("vm1.lan"), "| log window opened by itself:", logopen())
    card("vm1.lan").screenshot(path="/tmp/t/s_running.png")
    # reboot vm2 + failing update on failvm at the same time
    pg.click('button[data-host="vm2.lan"][data-action="reboot"]'); pg.click("#c-ok")
    pg.click('button[data-host="failvm.lan"][data-action="upgrade"]'); pg.click("#c-ok")
    for _ in range(12):
        pg.wait_for_timeout(1000)
        if st("vm1.lan") and "s-ok" in st("vm1.lan")[0]: break
    print("vm1 done:", st("vm1.lan")); card("vm1.lan").screenshot(path="/tmp/t/s_ok.png")
    print("vm2 waiting:", st("vm2.lan")); card("vm2.lan").screenshot(path="/tmp/t/s_wait.png")
    print("failvm:", st("failvm.lan")); card("failvm.lan").screenshot(path="/tmp/t/s_fail.png")
    pg.wait_for_timeout(8000)
    print("vm1 after 8s (should be gone):", st("vm1.lan"))
    for _ in range(25):
        pg.wait_for_timeout(1000)
        if st("vm2.lan") and "s-ok" in st("vm2.lan")[0]: break
    print("vm2 back:", st("vm2.lan"))
    # failure stays until dismissed; survives reload
    pg.reload(); pg.wait_for_timeout(2000); pg.select_option("#sort","name"); pg.wait_for_timeout(300)
    print("failvm after reload:", st("failvm.lan") is not None)
    card("failvm.lan").locator("[data-dismiss]").click(); pg.wait_for_timeout(300)
    print("failvm after dismiss:", st("failvm.lan"))
    pg.reload(); pg.wait_for_timeout(2000)
    print("failvm dismissed survives reload:", st("failvm.lan") is None)
    # Log button opens the log on demand
    pg.click('button[data-host="vm1.lan"][data-action="refresh"]'); pg.wait_for_timeout(800)
    strip("vm1.lan").locator("[data-job]").click(); pg.wait_for_timeout(800)
    print("Log button opens log:", logopen(), "|", pg.inner_text("#m-title")); pg.keyboard.press("Escape")
    # add a VM -> pending card, no window
    pg.click("#add-vm"); pg.fill("#f-host","newvm.lan"); pg.fill("#f-user","bob"); pg.fill("#f-pass","hunter2"); pg.click("#f-submit")
    pg.wait_for_timeout(700)
    pend=pg.locator("article.card.pending")
    print("pending card:", pend.count(), pend.inner_text().replace("\n"," | ")[:120] if pend.count() else "", "| log opened:", logopen())
    if pend.count(): pend.screenshot(path="/tmp/t/s_pending.png")
    for _ in range(20):
        pg.wait_for_timeout(1000)
        if pg.locator('button[data-remove="newvm.lan"]').count(): break
    print("newvm now a real card:", pg.locator('button[data-remove="newvm.lan"]').count()==1, "| strip:", st("newvm.lan"))
    print("NATIVE dialogs:", native, "| page errors:", errs); b.close()
