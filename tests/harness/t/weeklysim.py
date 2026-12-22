import os, sys, json, time, tempfile
d = tempfile.mkdtemp(); os.environ["HOMELABMGR_STATE"] = d
sys.path.insert(0, "/home/claude/updash2/server")
import collect; collect.STATE_DIR = d
import weekly; weekly.STATE_FILE = os.path.join(d, "weekly.json")
import ups, webmon, truenas, api_info
T0 = time.time() - 6 * 86400
clock = {"t": T0}
status = {"hosts": [], "vsphere": {"ok": True, "vms": []}}
collect._read_status = lambda: status
upsh = []
ups.state = lambda: {"history": list(upsh)}
web = {"l1": {"hist": []}}
webmon.state = lambda: web
truenas.state = lambda: {"servers": [{"id": "nas1", "ok": True, "name": "Sonic", "host": "sonic", "pools": [{"name": "silver", "used": int(300e9 + (clock["t"] - T0) / 86400 * 2e9), "size": 900e9}]}]}
ver = {"v": "0.68.2"}; api_info.current_version = lambda: ver["v"]
def host(pk, up, used, cons):
    return {"host": "pirate.lan", "name": "pirate", "ok": True, "checked": clock["t"], "uptime": up, "os_family": "linux",
            "disks": [{"size": 100e9, "used": used}], "packages": pk, "docker": {"containers": cons}, "ips": ["10.0.0.5"]}
pk1 = [{"name": "openssl", "new": "3.0.5", "security": True}, {"name": "curl", "new": "8.5", "security": False}, {"name": "vim", "new": "9"}]
# day 0: first look
status["hosts"] = [host(pk1, 1000, 40e9, [{"name": "vault", "image_id": "sha:a"}])]
status["vsphere"]["vms"] = [{"id": "vm-1", "name": "pirate", "hostname": "pirate.lan", "storage": 50e9, "ips": ["10.0.0.5"]}, {"id": "vm-2", "name": "games", "storage": 80e9, "host": "esx-b"}]
weekly.sample(clock["t"])
# day 1: two updates installed (openssl, curl), vim got a newer version (not installed), a restart, container updated, VM added, UPS readings
clock["t"] += 86400
upsh += [[clock["t"] - 3600 + i * 300, 400] for i in range(13)]
web["l1"]["hist"] = [[int(clock["t"] - 7200) // 1800 * 1800, 30, 2], [int(clock["t"] - 3600) // 1800 * 1800, 30, 0]]
status["hosts"] = [host([{"name": "vim", "new": "9.1"}], 200, 44e9, [{"name": "vault", "image_id": "sha:b"}])]
status["vsphere"]["vms"].append({"id": "vm-3", "name": "newbox", "host": "esx-a.example.home", "storage": 20e9})
weekly.sample(clock["t"])
# day 5: VM removed, dashboard updated, disk grew
clock["t"] += 4 * 86400
status["hosts"] = [host([{"name": "vim", "new": "9.1"}], 4 * 86400 + 200, 52e9, [{"name": "vault", "image_id": "sha:b"}])]
status["vsphere"]["vms"] = [v for v in status["vsphere"]["vms"] if v["id"] != "vm-2"]
ver["v"] = "0.69.0"
weekly.sample(clock["t"])
w = json.load(open(weekly.STATE_FILE))
print("events:", [(e["kind"], e.get("n"), e.get("sec"), e.get("name")) for e in w["events"]])
print("wh day1:", [(k, v.get("wh"), v.get("sites")) for k, v in sorted(w["days"].items())])
import monitor; monitor.history = lambda n=300: []
ups.events = lambda: []
truenas.load_conf = lambda: [{"id": "nas1", "host": "sonic", "label": "Sonic"}]
truenas.week_totals = lambda s, days=7: {"sent": 1e12, "received": 2e12, "read": 3e12, "written": 4e11}
sm = weekly.summary(clock["t"] + 60)
print("numbers:", sm["numbers"])
print("disks:", [(r["name"], round(r["change"] / 1e9, 1), r["pct"], r.get("full_in_days")) for r in sm["disks"]])
print("nas:", [(g["name"], [(p["name"], round(p["change"] / 1e9, 1), p["pct"]) for p in g["pools"]], g["traffic"]["sent"]) for g in sm["nas"]])
print("happened:", [h["title"] for h in sm["happened"]])
print("changed:", [x["title"] + " " + x["text"] for x in sm["changed"]])
print("coming:", [x["title"] for x in sm["coming"]])
