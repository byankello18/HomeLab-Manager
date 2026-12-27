# Network shares on a VM (NFS/SMB from a NAS): the probe marks them, the weekly email's VM Storage Summary
# counts only the VM's own disks, readings from before (which counted shares) are dropped once, a full share
# isn't a disk alert, and the VM page shows shares grey. Prints OK or PROBLEM.
import os, sys, tempfile, time, json, copy, subprocess
d = tempfile.mkdtemp(); os.environ["HOMELABMGR_STATE"] = d
sys.path.insert(0, "/home/claude/updash2/server"); sys.path.insert(0, "/home/claude/updash2/agent")
import collect; collect.STATE_DIR = d
import weekly, mailer, monitor, probe
G = 1 << 30
bad = []

# ---- the probe: df -PT output with a local disk, an NFS mount, an SMB mount
df = """Filesystem Type 1-blocks Used Available Capacity Mounted on
/dev/sda2 ext4 100000000000 40000000000 60000000000 40% /
nas:/media nfs4 8000000000000 7600000000000 400000000000 95% /mnt/media
//nas/backup cifs 2000000000000 100000000000 1900000000000 5% /mnt/backup
"""
probe.run = lambda cmd, timeout=20: (0, df, "")
ds = {x["mount"]: x for x in probe.disks()}
if ds["/"].get("net") or not ds["/mnt/media"].get("net") or not ds["/mnt/backup"].get("net"): bad.append(f"probe marks: {ds}")

# ---- weekly: an old-style reading (shares counted, no "disk_local" yet), then two local-only readings
now = time.time()
day = lambda t: weekly._day(t)
weekly._write({"days": {day(now - 3 * 86400): {"disk": {"pirate.lan": [5000 * G, 9000 * G], "pool:tn1:tank": [100 * G, 1000 * G]}}},
               "events": [], "seen": {"version": "x"}, "names": {"pirate.lan": "Pirate"}})
def status(root_used, share_used):
    return {"generated": int(now), "hosts": [{"host": "pirate.lan", "name": "Pirate", "ok": True, "disks": [
        {"mount": "/", "fstype": "ext4", "size": 100 * G, "used": root_used, "avail": 100 * G - root_used, "pct": 100 * root_used / (100 * G)},
        {"mount": "/mnt/media", "fstype": "nfs4", "size": 8000 * G, "used": share_used, "avail": 8000 * G - share_used, "pct": 95, "net": True}]}]}
st = status(40 * G, 7000 * G)
collect._read_status = lambda: copy.deepcopy(st)
weekly.sample(now - 2 * 86400)
st = status(42 * G, 7080 * G)
weekly.sample(now)
raw = weekly._read()
old = raw["days"][day(now - 3 * 86400)]["disk"]
if "pirate.lan" in old: bad.append(f"the old reading with shares wasn't dropped: {old}")
if "pool:tn1:tank" not in old: bad.append("a storage reading was dropped")
if raw["days"][day(now)]["disk"].get("pirate.lan") != [42 * G, 100 * G]: bad.append(f"today's reading counts shares: {raw['days'][day(now)]['disk']}")
w = weekly.summary(now)
row = next((r for r in w["disks"] if r["key"] == "pirate.lan"), None)
if not row or row["change"] != 2 * G or row["pct"] != 42: bad.append(f"summary row: {w['disks']}")
# sampling again doesn't drop anything more
weekly.sample(now)
if not weekly._read()["days"][day(now - 2 * 86400)]["disk"].get("pirate.lan"): bad.append("readings dropped a second time")
subject, html, text = mailer.render(w, "auto", "default", "HomeLab Manager")
if "VM Storage Summary" not in html or "VM STORAGE SUMMARY" not in text: bad.append("the section isn't named VM Storage Summary")
if "Where the Disk Space Went" in html or "WHERE THE DISK SPACE WENT" in text: bad.append("the old name is still there")
open("/tmp/t/netshare.html", "w").write(html)

# ---- alerts: a 95% share is no alert; a 92% local disk still is
def disk_alerts(root_used):
    h = status(root_used, 7600 * G)["hosts"][0]
    h.update(checked=int(now), security=0, total=0)
    try:
        return [i for i in monitor.issues({"hosts": [h], "generated": int(now)}, {}, {}, {}) if str(i.get("key", "")).endswith(":disk")]
    except Exception as e:
        return f"error {e}"
if disk_alerts(40 * G) != []: bad.append(f"a full share is a disk alert: {disk_alerts(40 * G)}")
if len(disk_alerts(92 * G) or []) != 1: bad.append(f"a full local disk isn't an alert: {disk_alerts(92 * G)}")

# ---- the VM page: the share is shown grey, the card isn't flagged for disk
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1440, "height": 900}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
    r = pg.evaluate("""() => {
      const h = {host: "x", name: "x", ok: true, mem: {total: 1, available: 1}, docker: {},
        disks: [{mount: "/", size: 100, used: 40, avail: 60, pct: 40}, {mount: "/mnt/media", size: 100, used: 95, avail: 5, pct: 95, net: true}]};
      return {worst: health(h).worstDisk};
    }""")
    if r["worst"] != 40: bad.append(f"the VM's worst disk counts the share: {r}")
    # a real card from the test data: give one VM a full share and look at its tile
    pg.goto("http://127.0.0.1:8099/#vms"); pg.wait_for_timeout(2500)
    tiles = pg.evaluate("""() => { const h = (data.hosts || []).find(h => h.ok && h.disks?.length && h.os_family !== "windows");
      if (!h) return null;
      const badges = () => { const v = document.createElement("div"); v.innerHTML = card(h, "", Date.now() / 1000);
        return [...v.querySelectorAll(".badge")].map(x => x.textContent).join("|"); };
      const before = badges();
      h.disks.push({mount: "/mnt/media", fstype: "nfs4", size: 8e12, used: 7.6e12, avail: 4e11, pct: 95, net: true});
      const div = document.createElement("div"); div.innerHTML = card(h, "", Date.now() / 1000);
      const t = [...div.querySelectorAll(".dk")].find(e => e.title === "/mnt/media");
      return t ? {cls: t.className, kind: t.querySelector(".dk-kind")?.textContent, bar: t.querySelector(".bar").className,
                  warnBadge: badges() !== before} : {missing: true};
    }""")
    if not tiles or tiles.get("missing") or "share" not in tiles["cls"] or tiles["kind"] != "Network share" or "warn" in tiles["bar"] or tiles["warnBadge"]:
        bad.append(f"share tile: {tiles}")
    if errs: bad.append(f"page errors: {errs}")
    b.close()
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
