# Proxmox backups from the fake cluster: the jobs, the guests in no job, and the alerts (a failed backup matched to
# its job through the task log, an overdue one, one a job keeps missing). Prints OK or what's wrong.
import sys, time
sys.path.insert(0, "/tmp/t"); from apic import call
call("/api/proxmox/recheck", {}); time.sleep(3)
d = next(s for s in call("/api/proxmox")["servers"] if s["id"] == "pve1")
bk, bad = d.get("backups") or {}, []
jobs = {j["name"]: j for j in bk.get("jobs", [])}
if set(jobs) != {"Nightly", "Weekly (all)"}: bad.append(f"jobs: {list(jobs)}")
if [g["name"] for g in bk.get("unprotected", [])] != ["frigate"]: bad.append(f"unprotected: {bk.get('unprotected')}")
w = jobs.get("Weekly (all)", {})
if any(time.localtime(r["start"]).tm_wday != 6 for r in w.get("runs", []) if r["result"] in ("ok", "warn")):
    bad.append("the weekly job counts other days' backups as its runs")
if any(r["result"] == "failed" for r in w.get("runs", [])): bad.append("nextcloud's failure was put on the weekly job, which doesn't back it up")
time.sleep(30)
al = {(x["title"], x["text"].split(":")[0]) for x in call("/api/monitoring").get("open", []) if ":backup" in str(x.get("key", ""))}
want = {("Nightly", "Backup failed"), ("nextcloud", "Backup overdue"), ("unifi", "Not backed up")}
if al != want: bad.append(f"alerts: {sorted(al)}")
print("OK" if not bad else "PROBLEM: " + "; ".join(bad))
