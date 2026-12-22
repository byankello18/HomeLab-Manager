# Proxmox in the weekly email: two samples with changes between them (node updates installed, Proxmox VE
# upgraded, a node and a guest restarted, a guest added and one removed, storage filling), Proxmox backup runs,
# and a snapshot about to pass the age limit. Checks what summary() and the email make of it. Prints OK or PROBLEM.
import os, sys, tempfile, time, json, copy
d = tempfile.mkdtemp(); os.environ["HOMELABMGR_STATE"] = d
sys.path.insert(0, "/home/claude/updash2/server")
import collect; collect.STATE_DIR = d
import weekly, proxmox, mailer
now = time.time()
G = 1 << 30
base = {"id": "pve1", "ok": True, "cluster": "homelab", "name": "homelab",
        "nodes": [{"name": "pve-a", "online": True, "uptime": 9 * 86400, "pve_version": "8.3.2",
                   "updates": {"count": 3, "pkgs": [{"name": "pve-manager", "new": "8.3.5"}, {"name": "openssl", "new": "3.0.16"}, {"name": "zfsutils-linux", "new": "2.2.7"}]}}],
        "storage": [{"name": "nas-nfs", "node": "pve-a", "shared": True, "status": "available", "used": 500 * G, "total": 1000 * G}],
        "guests": [{"vmid": 100, "name": "homeassistant", "type": "qemu", "node": "pve-a", "status": "running", "uptime": 5 * 86400,
                    "snapshots": [{"name": "before-upgrade", "time": now - 4 * 86400}]},
                   {"vmid": 101, "name": "old-test", "type": "lxc", "node": "pve-a", "status": "running", "uptime": 86400, "disk": 2 * G, "disk_total": 8 * G}],
        "backups": {"jobs": [{"name": "Nightly", "runs": [{"start": now - 2 * 86400, "result": "ok"}, {"start": now - 86400, "result": "failed", "error": "nextcloud: No space left on device"},
                                                          {"start": now - 3600, "result": "ok"}]}]}}
state = {"servers": [base], "snapshot_days": 7}
proxmox.state = lambda: copy.deepcopy(state)
weekly.sample(now - 2 * 86400)            # the first look only records what's there
s2 = copy.deepcopy(base)
s2["nodes"][0].update(uptime=3600, pve_version="8.3.5", updates={"count": 0, "pkgs": []})
s2["storage"][0]["used"] = 600 * G
s2["guests"] = [dict(base["guests"][0], uptime=1800), {"vmid": 102, "name": "nextcloud", "type": "lxc", "node": "pve-a", "status": "running", "uptime": 900}]
state["servers"] = [s2]
weekly.sample(now)
w = weekly.summary(now)
bad = []
ch = [c["title"] for c in w["changed"]]
for want in ("3 Proxmox package updates", "Proxmox VE 8.3.2 → 8.3.5", "New VM: nextcloud", "VM removed: old-test"):
    if want not in ch: bad.append(f"changed is missing {want!r}: {ch}")
hap = [h["title"] for h in w["happened"]]
for want in ("pve-a restarted", "homeassistant restarted", "Nightly failed"):
    if want not in hap: bad.append(f"happened is missing {want!r}: {hap}")
if w["numbers"].get("backups") != 3 or w["numbers"].get("backups_ok") != 2: bad.append(f"backups: {w['numbers']}")
if not any("homeassistant's snapshot turns 7 days old" in c["title"] for c in w["coming"]): bad.append(f"coming: {w['coming']}")
pv = {r["name"]: r for g in w["pve"] for r in g["pools"]}
if "nas-nfs" not in pv or pv["nas-nfs"]["change"] != 100 * G: bad.append(f"Proxmox storage: {w['pve']}")
if any(r["name"] == "nas-nfs" for r in w["disks"]): bad.append("Proxmox storage is counted with the VMs' disks")
if "disk_change" in w["numbers"]: bad.append(f"a VM disk tile from storage alone: {w['numbers']}")
if w["numbers"].get("updates_vms") != 0 or w["numbers"].get("updates_nodes") != 1: bad.append(f"update counts: {w['numbers']}")
subject, html, text = mailer.render(w, "auto", "default", "HomeLab Manager")
for want in ("Proxmox VE 8.3.2", "Proxmox Storage", "nas-nfs", "Nightly failed", "on 1 Proxmox node"):
    if want not in html: bad.append(f"the email doesn't say {want!r}")
open("/tmp/t/pveweek.html", "w").write(html)
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
