# The weekly email's TrueNAS section: each pool's last scrub (fine, found errors, none in weeks, a resilver
# running), and sent/received with no disk read/write tiles. Prints OK or PROBLEM.
import os, sys, tempfile, time
d = tempfile.mkdtemp(); os.environ["HOMELABMGR_STATE"] = d
sys.path.insert(0, "/home/claude/updash2/server")
import collect; collect.STATE_DIR = d
import weekly, truenas, mailer
now = time.time()
pools = [{"name": "tank", "used": 400e9, "size": 1e12, "scan": {"function": "SCRUB", "state": "FINISHED", "end": now - 3 * 86400, "errors": 0}},
         {"name": "fast", "used": 100e9, "size": 500e9, "scan": {"function": "SCRUB", "state": "FINISHED", "end": now - 5 * 86400, "errors": 2}},
         {"name": "old", "used": 50e9, "size": 500e9, "scan": {"function": "SCRUB", "state": "FINISHED", "end": now - 50 * 86400, "errors": 0}},
         {"name": "busy", "used": 50e9, "size": 500e9, "scan": {"function": "RESILVER", "state": "SCANNING", "end": None, "errors": 0, "pct": 42.5}}]
truenas.state = lambda: {"servers": [{"id": "nas1", "ok": True, "label": "Main NAS", "host": "nas", "pools": pools}]}
truenas.load_conf = lambda: [{"id": "nas1", "host": "nas", "label": "Main NAS"}]
truenas.week_totals = lambda s, days=7: {"sent": 1.2e12, "received": 2.08e11}
weekly.sample(now - 86400); weekly.sample(now)
w = weekly.summary(now)
subject, html, text = mailer.render(w, "auto", "default", "HomeLab Manager")
bad = []
for want in ("last scrub", "no errors", "found 2 errors", "no scrub in 7 weeks", "resilvering, 42% done", "1.2 TB", "sent", "received"):
    if want not in html: bad.append(f"the email doesn't say {want!r}")
for gone in ("read from disks", "written to disks"):
    if gone in html: bad.append(f"the email still says {gone!r}")
if "found 2 errors" not in text: bad.append("the plain-text email has no scrub line")
open("/tmp/t/tnweek.html", "w").write(html)
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
