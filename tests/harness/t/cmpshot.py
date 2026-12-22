import sys; sys.path.insert(0, "/tmp/t"); from apic import call
from playwright.sync_api import sync_playwright
TOK, SEC = "homelabmgr@pve!dashboard", "11111111-2222-3333-4444-555555555555"
if not call("/api/proxmox/config").get("servers"):
    call("/api/proxmox/save", {"url": "https://127.0.0.1:8006", "token_id": TOK, "secret": SEC, "alt_urls": ["127.0.0.2"]})
    call("/api/proxmox/save", {"url": "https://127.0.0.1:8007", "token_id": TOK, "secret": SEC, "label": "Garage"})
call("/api/proxmox/recheck", {})
tag = sys.argv[1] if len(sys.argv) > 1 else "old"
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":1440,"height":1000}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(3500)
    keys = pg.eval_on_selector_all(".sv-side [data-sv]", "e=>e.map(x=>x.dataset.sv)")
    print(keys)
    want = [k for k in keys if k.startswith("cl:")][:1] + [k for k in keys if k.startswith("esx:")][:1] + [k for k in keys if k.startswith("vc:")][:1] + ["pve:pve1", "pve:pve1:n:pve-a", "pve:pve1:100", "pve:pve2:n:pve-solo"]
    for k in want:
        pg.locator(f".sv-side [data-sv='{k}']").first.click(); pg.wait_for_timeout(1200)
        pg.locator(".sv-view").screenshot(path=f"/tmp/t/cmp-{tag}-{k.replace(':','_')}.png")
    print("errs", errs)
