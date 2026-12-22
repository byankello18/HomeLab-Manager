import json, time, sys
sys.path.insert(0, "/tmp/t"); from apic import call
o = call("/api/plan/options"); vm = {v["name"]: v["id"] for v in o["vms"]}; hs = {h["name"].split(".")[0]: h["id"] for h in o["hosts"]}
print("found vcenter vm:", o.get("vc_vm"))
mv = lambda name, host, step=0: {"kind": "vm", "id": vm[name], "name": name, "action": "move", "host": hs[host], "host_name": host + ".example.home", "datastore": "", "ds_name": "", "step": step}
stop = lambda name, step=0: {"kind": "vm", "id": vm[name], "name": name, "step": step}
host = lambda name, step, maint=False: {"kind": "host", "id": hs[name], "name": name + ".example.home", "maint": maint, "maint_wait_min": 1, "fallback": "force", "step": step}
plan = {"armed": True, "vc_vm": vm["TrueNAS"], "stages": [
    {"id": "s1", "name": "Media", "pct": 80, "mode": "guest_off", "wait_min": 1, "members": [mv("jellyfin", "esx-b"), stop("Media Server")]},
    {"id": "s3", "name": "vCenter, then hosts", "pct": 20, "mode": "guest_off", "wait_min": 1, "steps": [{"wait": 1}, {"wait": 0}],
     "members": [stop("TrueNAS", 0), stop("WIN01", 1), host("esx-b", 1, True), host("esx-a", 1)]}],
  "logins": {"esx-b.example.home": {"username": "root", "password": "readonly-pw"}, "esx-a.example.home": {"username": "root", "password": "readonly-pw"}}}
b = json.loads(json.dumps(plan)); b["stages"][1]["members"][0] = mv("TrueNAS", "esx-b")
print("move vcenter:", call("/api/plan/save", {"plan": b}).get("error"))
r = call("/api/plan/save", {"plan": plan}); print("saved:", r.get("error"), [(s["name"], s["steps"], [(m["name"], m["step"]) for m in s["members"]]) for s in r["conf"]["stages"]])
r = call("/api/plan/checks", {})
for c in r.get("checks", []): print("  check:", c["ok"], c["text"], "|", c["hint"])
call("/api/plan/step", {"id": "s3", "dry": True})
for _ in range(60):
    p = call("/api/plan")
    if not p["dry"].get("active"): break
    time.sleep(1)
for e in p["dry"]["log"]: print("   dry:", e["level"], e["text"])
