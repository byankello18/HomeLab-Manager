import json, os, subprocess, sys, time
sys.path.insert(0, "/tmp/t"); from apic import call
TOK, SEC = "homelabmgr@pve!dashboard", "11111111-2222-3333-4444-555555555555"
for c in call("/api/proxmox/config").get("servers", []):
    call("/api/proxmox/remove", {"id": c["id"]})
print("bad other address:", call("/api/proxmox/test", {"url": "127.0.0.1:8006", "alt_urls": ["ftp://x"], "token_id": TOK, "secret": SEC}).get("error"))
print("discover, standalone:", call("/api/proxmox/discover", {"url": "127.0.0.1:8007", "token_id": TOK, "secret": SEC}))
srv = call("/api/proxmox/save", {"url": "https://127.0.0.1:8006", "token_id": TOK, "secret": SEC})["server"]
print("discover, saved (no secret sent):", call("/api/proxmox/discover", {"id": srv["id"], "url": srv["url"], "token_id": TOK}))
r = call("/api/proxmox/save", {"id": srv["id"], "url": srv["url"], "token_id": TOK, "alt_urls": ["127.0.0.2", "https://127.0.0.2:8006", "127.0.0.9"]})
print("saved with others:", r.get("error"), r.get("server", {}).get("alt_urls"))
call("/api/proxmox/save", {"url": "https://127.0.0.1:8007", "token_id": TOK, "secret": SEC, "label": "Garage"})
d = next(s for s in call("/api/proxmox/recheck", {})["servers"] if s["id"] == srv["id"])
print("all up: ok", d["ok"], "via", d["via_url"], d["via_node"], [(a["url"], a["node"], a["ok"], a.get("error", "")[:40], a["using"]) for a in d["addresses"]])


def alerts():
    time.sleep(35)
    m = call("/api/monitoring")
    return [(x.get("level"), x.get("title"), x.get("text")) for x in (m.get("open") or []) if str(x.get("key", "")).startswith("pve:")]


print("alerts:", alerts())
# pve-a goes down: its process stops, and the cluster (through pve-b) sees it offline
subprocess.run(["pkill", "-f", "fakepve.py 8006 cluster$"])
st = json.load(open("/tmp/t/pve-cluster.json")); st["nodes"]["pve-a"] = False
for g in st["guests"]:
    if g["node"] == "pve-a": g["status"] = "unknown"
json.dump(st, open("/tmp/t/pve-cluster.json", "w"))
time.sleep(1)
t0 = time.time()
d = next(s for s in call("/api/proxmox/recheck", {})["servers"] if s["id"] == srv["id"])
print(f"pve-a down ({time.time() - t0:.1f}s): ok", d["ok"], d.get("error"), "via", d.get("via_url"), d.get("via_node"), "nodes", [(n["name"], n["online"]) for n in d.get("nodes", [])])
print("   addresses:", [(a["url"], a["node"], a["ok"], a.get("error", "")[:40], a["using"]) for a in d.get("addresses", [])])
print("alerts:", alerts())
open("/tmp/t/pve-actions.log", "w").close()
print("power nextcloud stop:", call("/api/proxmox/power", {"id": srv["id"], "vmid": 102, "action": "shutdown"}).get("error"))
print("power nextcloud start:", call("/api/proxmox/power", {"id": srv["id"], "vmid": 102, "action": "start"}).get("error"))
print("actions:", open("/tmp/t/pve-actions.log").read().strip().splitlines())
# everything down
subprocess.run(["pkill", "-f", "fakepve.py 8006 cluster 127.0.0.2"])
time.sleep(1)
d = next(s for s in call("/api/proxmox/recheck", {})["servers"] if s["id"] == srv["id"])
print("all down: ok", d.get("ok"), "stale:", d.get("stale"), "error:", d.get("error"))
# back
os.remove("/tmp/t/pve-cluster.json")
subprocess.Popen("cd /tmp/t && nohup python3 fakepve.py 8006 cluster >/dev/null 2>&1 & nohup python3 fakepve.py 8006 cluster 127.0.0.2 >/dev/null 2>&1 &", shell=True)
time.sleep(2)
d = next(s for s in call("/api/proxmox/recheck", {})["servers"] if s["id"] == srv["id"])
print("back: ok", d["ok"], "via", d["via_url"]); time.sleep(1); d = next(s for s in call("/api/proxmox/recheck", {})["servers"] if s["id"] == srv["id"]); print("next check: via", d["via_url"])
