import json, os, sys, time
sys.path.insert(0, "/home/claude/updash2/server")
import collect
now = int(time.time()); day = 86400
base = now - now % day + 7 * 3600          # 2 AM-ish local each day (UTC 7)
if base > now: base -= day
ev = []
def add(t, i, m): ev.append({"t": int(t), "id": i, "msg": m})
for d in range(9, -1, -1):
    t0 = base - d * day
    add(t0, 110, "Backup job 'Daily Backup' has been started.")
    vms = ["homeassistant", "Jellyfin"] + (["Media Server"] if d >= 4 else [])
    res = "Success"
    for k, vm in enumerate(vms):
        tt = t0 + 60 + k * 90
        r = "Success"
        if d == 3 and vm == "Jellyfin": r = "Warning"
        if d == 0 and vm == "Jellyfin": r = "Failed"
        if r != "Failed": add(tt, 10010, f"VM '{vm}' restore point has been created.")
        add(tt + 1, 150, f"VM {vm} task has finished with '{r}' state.")
        if r == "Warning" and res == "Success": res = "Warning"
        if r == "Failed": res = "Failed"
    detail = {"Success": "All objects have been backed up successfully.", "Warning": "1 of 2 VMs processed with warnings: Changed block tracking was reset.",
              "Failed": "Error: Failed to create VM snapshot. The operation is not allowed in the current state."}[res]
    add(t0 + 60 + len(vms) * 90 + 20, 190, f"Backup job 'Daily Backup' finished with {res}.\n{detail}")
for d in (8, 1):
    t0 = base - d * day + 3600
    add(t0, 110, "Backup job 'Weekly Backup (Plex)' has been started.")
    add(t0 + 400, 10010, "VM 'plex' restore point has been created.")
    add(t0 + 401, 150, "VM plex task has finished with 'Success' state.")
    add(t0 + 420, 190, "Backup job 'Weekly Backup (Plex)' finished with Success.\nAll objects have been backed up successfully.")
add(now - 200, 110, "Backup job 'Hourly Backup (DC)' has been started by user example.home\\labadmin.")
add(now - 2 * day, 40700, "Configuration backup has been completed. Result: Success.")
st = json.load(open(collect.OUT_FILE))
h = next(x for x in st["hosts"] if x["host"].lower().startswith("win01"))
h = dict(h); h["veeam"] = ev
if "--jobs" in sys.argv:
    h["veeam_jobs"] = {"t": now - 300, "ok": True, "jobs": [
        {"name": "Weekly Backup", "id": "1", "type": "Backup", "scheduled": True, "next": now + 3 * day, "objects": [{"name": "fileserver", "type": "Virtual Machine"}, {"name": "Backup - Weekly", "type": "Tag"}]},
        {"name": "Daily Backup", "id": "2", "type": "Backup", "scheduled": True, "next": base + day, "objects": [{"name": "Backup - Daily", "type": "Tag"}]},
        {"name": "Weekly Backup (Plex)", "id": "3", "type": "Backup", "scheduled": False, "next": None, "objects": {"name": "Backup - Plex", "type": ""}}], "version": "13.0.2.193", "points": [{"job": "Daily Backup", "vm": "homeassistant", "n": 14, "size": 16020000000}, {"job": "Daily Backup", "vm": "Jellyfin", "n": 9, "size": 48800000000}, {"job": "Weekly Backup (Plex)", "vm": "plex", "n": 3, "size": 48820000000}]}
elif "--joberr" in sys.argv:
    h["veeam_jobs"] = {"t": now, "ok": False, "error": "The term 'Get-VBRJob' is not recognized"}
elif "--pending" in sys.argv:
    h["veeam_jobs"] = {"pending": True}
collect._write_status([h], full=False)
print("ok", len(ev), list(json.load(open(collect.OUT_FILE)).get("veeam", {}).keys()))
