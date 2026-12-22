import os, sys, time
sys.path.insert(0, "/tmp/t"); from apic import call
TOK, SEC = "homelabmgr@pve!dashboard", "11111111-2222-3333-4444-555555555555"
for c in call("/api/proxmox/config").get("servers", []):
    call("/api/proxmox/remove", {"id": c["id"]})
srv = call("/api/proxmox/save", {"url": "https://127.0.0.1:8007", "token_id": TOK, "secret": SEC, "label": "Garage"})["server"]
def acc(): return call("/api/proxmox/test", {"id": srv["id"], "url": srv["url"], "token_id": TOK})
r = acc(); print("full:", r.get("guests"), r["access"]["caps"])
open("/tmp/t/pve-deny", "w").write("VM.PowerMgmt VM.Snapshot.Rollback VM.GuestAgent.Audit Sys.PowerMgmt")
r = acc(); print("auditor-ish:", r["access"]["caps"], r["access"]["missing"])
open("/tmp/t/pve-deny", "w").write("ALL")
r = acc(); print("blind:", r.get("guests"), r["access"]["privs"])
d = call("/api/proxmox/recheck", {})["servers"][0]; print("state:", d["ok"], [(n["name"], n["cpu_pct"]) for n in d["nodes"]], d["access"]["privs"])
time.sleep(35); m = call("/api/monitoring")
print("alerts:", [(x["level"], x["title"], x["text"]) for x in m.get("open", []) if str(x.get("key", "")).startswith("pve:")])
