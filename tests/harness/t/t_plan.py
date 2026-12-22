import json, time, sys
sys.path.insert(0, "/tmp/t"); from apic import call
o = call("/api/plan/options"); print("self:", o.get("self_vm"), "vms:", [v["name"] for v in o.get("vms", [])], "hosts:", [(h["name"], [d["name"] for d in h["datastores"]]) for h in o.get("hosts", [])], o.get("error"))
vm = {v["name"]: v["id"] for v in o["vms"]}; hs = {h["name"].split(".")[0]: h["id"] for h in o["hosts"]}
plan = {"armed": True, "move": {"on": True, "host": hs["esx-c"], "host_name": "esx-c.example.home", "datastore": "datastore-24", "ds_name": "ESX-C-SSD", "when": "battery"},
  "stages": [
    {"id": "s1", "name": "Media and extras", "pct": 80, "mode": "guest_off", "wait_min": 1, "members": [{"kind": "vm", "id": vm["jellyfin"], "name": "jellyfin"}, {"kind": "vm", "id": vm["Media Server"], "name": "Media Server"}]},
    {"id": "s2", "name": "Apps", "pct": 50, "mode": "guest_off", "wait_min": 1, "members": [{"kind": "vm", "id": vm["Home Assistant"], "name": "Home Assistant"}, {"kind": "vm", "id": vm["WIN01"], "name": "WIN01"}]},
    {"id": "s3", "name": "Hosts", "pct": 20, "mode": "guest_off", "wait_min": 1, "members": [{"kind": "host", "id": hs["esx-b"], "name": "esx-b.example.home", "maint": True, "maint_wait_min": 1, "fallback": "force"},
                                                                                         {"kind": "host", "id": hs["esx-a"], "name": "esx-a.example.home", "maint": False}]}],
  "logins": {"esx-b.example.home": {"username": "root", "password": "pw"}}}
bad = json.loads(json.dumps(plan)); bad["stages"][1]["pct"] = 90
print("order check:", call("/api/plan/save", {"plan": bad}).get("error"))
bad = json.loads(json.dumps(plan)); bad["stages"][0]["members"].append({"kind": "vm", "id": o["self_vm"], "name": "nginx"})
print("self check:", call("/api/plan/save", {"plan": bad}).get("error"))
r = call("/api/plan/save", {"plan": plan}); print("saved:", r.get("error"), "armed:", r.get("conf", {}).get("armed"), "logins:", r.get("conf", {}).get("logins"))
for c in r.get("checks", []): print("  ", c["ok"], c["text"], "|", c["hint"])
