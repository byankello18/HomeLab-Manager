import json, sys, time
sys.path.insert(0, "/home/claude/updash2/server")
import collect
now = int(time.time()); day = 86400
base = now - now % day + 12 * 3600
if base > now: base -= day
S = []
def sess(job, jid, t0, dur, res, vms, by="NT AUTHORITY\\SYSTEM", state="Stopped", detail=""):
    S.append({"id": f"s{len(S)}", "job": job, "job_id": jid, "start": t0, "end": None if state != "Stopped" else t0 + dur, "result": res, "state": state,
              "by": by, "detail": detail, "tasks": [{"vm": v, "status": st, "reason": rs} for v, st, rs in vms]})
for d in range(13, -1, -1):
    t0 = base - d * day
    ok = [("homeassistant", "Success", ""), ("Jellyfin", "Failed" if d == 0 else "Success", "Failed to create VM snapshot" if d == 0 else "")]
    sess("Daily Backup", "j2", t0, 180, "Failed" if d == 0 else "Success", ok, detail="Error: Failed to create VM snapshot." if d == 0 else "")
for d in (14, 7, 0):
    t0 = base - d * day + 60                     # runs at the same time as the daily one
    sess("Weekly Backup", "j1", t0, 960, "Success", [("pirate", "Success", ""), ("docker", "Success", ""), ("DC", "Success", ""), ("vCenter", "Success", "")],
         by="EXAMPLE.HOME\\labadmin" if d == 0 else "NT AUTHORITY\\SYSTEM")
sess("Weekly Backup (Plex)", "j3", now - 600, 0, "None", [("plex", "InProgress", "")], by="example.home\\labadmin", state="Working")
payload = {"t": now - 60, "ok": True, "version": "13.2.0.193",
  "jobs": [{"name": "Weekly Backup", "id": "j1", "type": "Backup", "scheduled": True, "next": now + 5 * day, "objects": [{"name": "Backup - Weekly", "type": "Tag"}]},
           {"name": "Daily Backup", "id": "j2", "type": "Backup", "scheduled": True, "next": base + day, "objects": [{"name": "Backup - Daily", "type": "Tag"}]},
           {"name": "Weekly Backup (Plex)", "id": "j3", "type": "Backup", "scheduled": True, "next": now + 6 * day, "objects": {"name": "Backup - Plex", "type": "Tag"}}],
  "sessions": S,
  "points": [{"job": "Daily Backup", "job_id": "j2", "vm": "homeassistant", "n": 14, "size": 16020000000, "last": base + 120},
             {"job": "Daily Backup", "job_id": "j2", "vm": "Jellyfin", "n": 13, "size": 48800000000, "last": base - day + 150},
             {"job": "Weekly Backup", "job_id": "j1", "vm": "pirate", "n": 3, "size": 9e9, "last": base + 900},
             {"job": "Weekly Backup", "job_id": "j1", "vm": "docker", "n": 3, "size": 12e9, "last": base + 900},
             {"job": "Weekly Backup", "job_id": "j1", "vm": "DC", "n": 3, "size": 30e9, "last": base + 900},
             {"job": "Weekly Backup", "job_id": "j1", "vm": "vCenter", "n": 3, "size": 60e9, "last": base + 900},
             {"job": "Weekly Backup (Plex)", "job_id": "j3", "vm": "plex", "n": 4, "size": 48e9, "last": base - 6 * day}],
  "config": {"result": "Success", "state": "Stopped"}}
if "--err" in sys.argv: payload = {"t": now, "ok": False, "error": "The term 'Get-VBRJob' is not recognized"}
st = json.load(open(collect.OUT_FILE))
h = dict(next(x for x in st["hosts"] if x["host"].lower().startswith("win01")))
h["veeam_ps"] = payload
collect._write_status([h], full=False)
v = json.load(open(collect.OUT_FILE)).get("veeam", {})
for s in v.values():
    print("log", s["log"], "jobs", [(j["name"], len(j["runs"]), j["cadence"], j["runs"][-1]["result"] if j["runs"] else None, j["runs"][-1]["by"] if j["runs"] else None) for j in s["jobs"]])
    print("vms", [(x["name"], x["job"], x["result"], x["points"]) for x in s["vms"]])
    print("config", s["config"], s["joblist"])
