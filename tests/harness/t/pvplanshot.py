import sys, json
sys.path.insert(0, "/tmp/t"); from apic import call
from playwright.sync_api import sync_playwright
call("/api/proxmox/recheck", {})
o = call("/api/plan/options"); px = o["proxmox"]
G = {g["name"]: g["id"] for g in px["guests"]}; N = {n["name"]: n["id"] for n in px["nodes"]}
conf = call("/api/plan")["conf"]
keep = json.loads(json.dumps(conf))
conf["stages"][0]["members"] += [{"kind": "pveguest", "id": G["homeassistant"], "name": "homeassistant", "step": 0}, {"kind": "pveguest", "id": G["pihole"], "name": "pihole", "step": 0}]
conf["stages"][-1]["members"] += [{"kind": "pvenode", "id": N["pve-b"], "name": "pve-b"}, {"kind": "pvenode", "id": N["pve-a"], "name": "pve-a"}]
print("save:", call("/api/plan/save", {"plan": conf}).get("error"))
for W in (1440, 390):
  with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome"); pg=b.new_page(viewport={"width":W,"height":900}); errs=[]
    pg.on("pageerror",lambda e:errs.append(str(e))); pg.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    pg.goto("http://127.0.0.1:8099/#monitoring/plan"); pg.reload(); pg.wait_for_timeout(3500)
    pg.screenshot(path=f"/tmp/t/pvplan-view-{W}.png", full_page=True)
    pg.click("#mo-edit"); pg.wait_for_timeout(500)
    print(W, "groups:", pg.eval_on_selector(".mo-add", "e=>[...e.querySelectorAll('optgroup')].map(g=>g.label+': '+[...g.children].map(o=>o.textContent).join(' | '))"))
    pg.screenshot(path=f"/tmp/t/pvplan-edit-{W}.png", full_page=True)
    print("errs", errs)
call("/api/plan/save", {"plan": keep})
