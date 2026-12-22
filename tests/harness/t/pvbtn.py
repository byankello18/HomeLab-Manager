import sys; sys.path.insert(0, "/tmp/t"); from apic import call
from playwright.sync_api import sync_playwright
for deny in ("", "VM.PowerMgmt VM.Snapshot"):
    open("/tmp/t/pve-deny", "w").write(deny); call("/api/proxmox/recheck", {})
    with sync_playwright() as p:
        b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1440,"height":900})
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(2500)
        pg.locator(".sv-side [data-sv='pve:pve1:100']").first.click(); pg.wait_for_timeout(800)
        print(repr(deny), "power buttons:", pg.locator(".sv-view [data-pve-power]").count(), "snapshot buttons:", pg.locator(".sv-view [data-pve-snaps]").count())
