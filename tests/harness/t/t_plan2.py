import json, time, sys
sys.path.insert(0, "/tmp/t"); from apic import call
o = call("/api/plan/options"); vm = {v["name"]: v["id"] for v in o["vms"]}; hs = {h["name"].split(".")[0]: h["id"] for h in o["hosts"]}
mv = lambda name, host, ds="", dsn="": {"kind": "vm", "id": vm[name], "name": name, "action": "move", "host": hs[host], "host_name": host + ".example.home", "datastore": ds, "ds_name": dsn}
stop = lambda name: {"kind": "vm", "id": vm[name], "name": name}
plan = {"armed": True, "stages": [
    {"id": "move", "name": "Move this dashboard", "on_batt": True, "pct": 100, "mode": "guest_off", "wait_min": 1, "members": [mv("nginx", "esx-c", "datastore-24", "ESX-C-SSD")]},
    {"id": "s1", "name": "Media and extras", "pct": 80, "mode": "guest_off", "wait_min": 1, "members": [mv("jellyfin", "esx-b"), stop("Media Server")]},
    {"id": "s2", "name": "Apps", "pct": 50, "mode": "guest_off", "wait_min": 1, "members": [stop("Home Assistant"), stop("WIN01")]},
    {"id": "s3", "name": "Hosts", "pct": 20, "mode": "guest_off", "wait_min": 1, "members": [
        {"kind": "host", "id": hs["esx-b"], "name": "esx-b.example.home", "maint": True, "maint_wait_min": 1, "fallback": "force"},
        {"kind": "host", "id": hs["esx-a"], "name": "esx-a.example.home", "maint": False}]}],
  "logins": {"esx-b.example.home": {"username": "root", "password": ""}}}
b = json.loads(json.dumps(plan)); b["stages"][1]["on_batt"] = True
print("on_batt after %:", call("/api/plan/save", {"plan": b}).get("error"))
b = json.loads(json.dumps(plan)); b["stages"][2]["members"].append(stop("nginx"))
print("stop self:", call("/api/plan/save", {"plan": b}).get("error"))
b = json.loads(json.dumps(plan)); b["stages"][1]["members"][0]["host"] = ""
print("no host:", call("/api/plan/save", {"plan": b}).get("error"))
r = call("/api/plan/save", {"plan": plan}); print("saved:", r.get("error"))
r = call("/api/plan/checks", {})
for c in r.get("checks", []): print("  ", c["ok"], c["text"], "|", c["hint"])
call("/api/plan/dry", {})
for _ in range(60):
    p = call("/api/plan")
    if not p["dry"].get("active"): break
    time.sleep(1)
for e in p["dry"]["log"]: print("   dry:", e["level"], e["text"])
