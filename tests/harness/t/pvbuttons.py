# every button on the Proxmox and vCenter VM pages does something: Connect OS opens Add VM (filled in), Power and
# Snapshots open their dialogs; desktop and phone
from playwright.sync_api import sync_playwright
ok = True
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        pg = b.new_page(viewport={"width": W, "height": 1000}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        for key, conn in (("vc:vm-105", "[data-vs-connect]"), ("pve:pve1:100", "[data-pve-connect]"), ("pve:pve1:101", "[data-pve-connect]")):
            def open_page():
                pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(2500)
                pg.locator(f".sv-side [data-sv='{key}']" if W == 1440 else f"[data-m-open='{key}']").first.click(); pg.wait_for_timeout(900)
            open_page()
            pg.locator(conn).first.click(); pg.wait_for_timeout(700)
            vis, host = pg.locator("#add-form").is_visible(), pg.evaluate("document.querySelector('#f-host')?.value")
            print(W, key, "Connect OS ->", vis, host); ok &= vis and (bool(host) or key.startswith("vc:"))   # the fake vCenter VM has no hostname or IP
            if not key.startswith("pve"): continue
            for btn, what in (("[data-pve-power]", "Start"), ("[data-pve-snaps]", "Take Snapshot")):
                open_page()
                pg.locator(btn).first.click(); pg.wait_for_timeout(700)
                txt = pg.evaluate("[...document.querySelectorAll('.modal.open, dialog[open]')].map(m => m.innerText).join(' ')")
                got = what.lower() in txt.lower() or (what == "Start" and "shut down" in txt.lower())
                print(W, key, btn, "->", got); ok &= got
        print(W, "errs", errs); ok &= not errs
        pg.close()
print("ALL OK" if ok else "PROBLEM")
