import json, time, sys, os
sys.path.insert(0, "/tmp/t"); from apic import call
TOK, SEC = "homelabmgr@pve!dashboard", "11111111-2222-3333-4444-555555555555"
for c in call("/api/proxmox/config").get("servers", []):
    call("/api/proxmox/remove", {"id": c["id"]})
cl = call("/api/proxmox/save", {"url": "https://127.0.0.1:8006", "token_id": TOK, "secret": SEC})["server"]["id"]
so = call("/api/proxmox/save", {"url": "https://127.0.0.1:8007", "token_id": TOK, "secret": SEC, "label": "Garage"})["server"]["id"]
call("/api/proxmox/recheck", {})
o = call("/api/plan/options")
print("options error:", o.get("error"), "no_vcenter:", o.get("no_vcenter"))
px = o.get("proxmox", {})
print("guests:", [(g["name"], g["sub"], g["status"]) for g in px.get("guests", [])])
print("nodes:", [(n["name"], n["sub"], n["online"], n["via"]) for n in px.get("nodes", [])])
G = {g["name"]: g["id"] for g in px["guests"]}; N = {n["name"]: n["id"] for n in px["nodes"]}
prev = call("/api/plan")["conf"]
plan = {"armed": False, "stages": [
    {"id": "p1", "name": "Proxmox guests", "pct": 70, "mode": "guest_off", "wait_min": 1, "members": [
        {"kind": "pveguest", "id": G["homeassistant"], "name": "homeassistant"}, {"kind": "pveguest", "id": G["nextcloud"], "name": "nextcloud"},
        {"kind": "pveguest", "id": G["windows-test"], "name": "windows-test"}, {"kind": "pveguest", "id": G["pihole"], "name": "pihole"}]},
    {"id": "p2", "name": "Proxmox nodes", "pct": 30, "mode": "guest_off", "wait_min": 1, "members": [
        {"kind": "pvenode", "id": N["pve-a"], "name": "pve-a"}, {"kind": "pvenode", "id": N["pve-b"], "name": "pve-b"}, {"kind": "pvenode", "id": N["pve-solo"], "name": "pve-solo"}]}]}
bad = json.loads(json.dumps(plan)); bad["stages"][0]["members"].append({"kind": "pveguest", "id": "pve99:100", "name": "ghost"})
print("unknown connection:", call("/api/plan/save", {"plan": bad}).get("error"))
bad = json.loads(json.dumps(plan)); bad["stages"][1]["members"].append({"kind": "pvenode", "id": N["pve-a"], "name": "pve-a"})
print("twice:", call("/api/plan/save", {"plan": bad}).get("error"))
# pve-a (the node the dashboard talks to the cluster through) before nextcloud's node pve-b in a later step: flagged
early = json.loads(json.dumps(plan)); early["stages"][0]["members"].append({"kind": "pvenode", "id": N["pve-a"], "name": "pve-a"})
early["stages"][1]["members"] = [m for m in early["stages"][1]["members"] if m["name"] != "pve-a"]
r = call("/api/plan/save", {"plan": early}); print("early via node saved:", r.get("error"))
for c in r.get("checks", []):
    if "Proxmox" in c["text"] or "pve" in c["text"]: print("   ", c["ok"], c["text"], "|", c["hint"])
r = call("/api/plan/save", {"plan": plan}); print("saved:", r.get("error"))
for c in r.get("checks", []):
    if "Proxmox" in c["text"] or "pve" in c["text"]: print("   ", c["ok"], c["text"], "|", c["hint"])
open("/tmp/t/pve-deny", "w").write("Sys.PowerMgmt")
r = call("/api/plan/checks", {}); print("without Sys.PowerMgmt:", [c["text"] for c in r.get("checks", r if isinstance(r, list) else []) if "Proxmox" in c["text"]] if isinstance(r, dict) else r)


def wait(key):
    for _ in range(200):
        p = call("/api/plan")
        if not p[key].get("active"):
            return p
        time.sleep(1)
    return p


r = call("/api/plan/step", {"id": "p2", "dry": True}); print("dry p2 (no Sys.PowerMgmt):", r.get("error"))
p = wait("dry"); print("   ", p["dry"]["stages"].get("p2"))
os.remove("/tmp/t/pve-deny")
for sid in ("p1", "p2"):
    r = call("/api/plan/step", {"id": sid, "dry": True}); print("dry", sid, r.get("error"))
    p = wait("dry")
    for e in p["dry"]["log"]: print("   ", e["level"], e["text"])
open("/tmp/t/pve-actions.log", "w").close()
open("/tmp/t/pve-stubborn-102", "w").close()          # nextcloud ignores shutdown: powered off after the wait
t0 = time.time()
r = call("/api/plan/step", {"id": "p1", "dry": False}); print("real p1:", r.get("error"))
p = wait("hand"); print(f"   took {time.time() - t0:.0f}s", p["hand"]["stages"].get("p1"))
for e in p["hand"]["log"]: print("   ", e["level"], e["text"])
os.remove("/tmp/t/pve-stubborn-102")
r = call("/api/plan/step", {"id": "p2", "dry": False}); print("real p2:", r.get("error"))
p = wait("hand")
for e in p["hand"]["log"]: print("   ", e["level"], e["text"])
print("actions:", open("/tmp/t/pve-actions.log").read().strip().splitlines())
print("history:", [h.get("text") for h in (call("/api/history").get("items") or [])[:3]] if call("/api/history").get("items") else "")
call("/api/plan/save", {"plan": prev})
