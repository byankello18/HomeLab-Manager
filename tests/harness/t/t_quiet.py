# quiet hours: held alerts go out after a fresh check, and only if they're still a problem
import os, sys, tempfile, time
d = tempfile.mkdtemp(); os.environ["HOMELABMGR_STATE"] = d
sys.path.insert(0, "/home/claude/updash2/server")
import monitor
monitor.STATE_FILE = os.path.join(d, "alerts-state.json"); monitor.HIST_FILE = os.path.join(d, "alerts-history.json")
conf = {"rules": {"vm": "all", "web": "all"}, "wait_min": 0, "remind_h": 0, "resolved": True,
        "quiet": {"on": True, "from": "22:00", "to": "07:00", "red": True}}
monitor.load_conf = lambda: conf
sent = []
monitor._deliver = lambda kind, a, title, body, level, url, urgent=False, cat=None: sent.append((kind, title, body))
monitor._hist_add = lambda e: None
fresh = {"v": False}
monitor._fresh_since = lambda t: fresh["v"]
base = time.mktime((2026, 12, 13, 0, 0, 0, 0, 0, -1))
at = lambda h, m=0: base + h * 3600 + m * 60
A = {"key": "vm:a:updates", "cat": "vm", "level": "warn", "title": "web01", "text": "5 updates available", "url": ""}
B = {"key": "web:b", "cat": "web", "level": "warn", "title": "Photos", "text": "Site down", "url": ""}
C = {"key": "vm:c:disk", "cat": "vm", "level": "warn", "title": "db01", "text": "Disk 85% full", "url": ""}
R = {"key": "vm:r:down", "cat": "vm", "level": "warn", "title": "app01", "text": "Not responding", "url": ""}
def run(label, steps):
    global sent
    for f in os.listdir(d): os.remove(os.path.join(d, f))
    sent = []; fresh["v"] = False
    out = []
    for t, found, fr in steps:
        fresh["v"] = fr
        n = len(sent); monitor.tick(now=t, found=found)
        out.append([s[1] + " · " + s[2] if s[0] != "digest" else f"digest: {s[1]}" for s in sent[n:]])
    print(label, out)
    return out
monitor.tick(now=at(21), found=[])   # (state exists: these aren't first-run baselines)
ok = True
# 1. B fixes itself overnight, A is fixed by the first morning check: nothing goes out
r = run("1", [(at(21, 59), [], False), (at(2), [A, B], False), (at(6, 30), [A], False), (at(7, 0), [A], False), (at(7, 10), [], True), (at(7, 12), [], True)])
ok &= r == [[], [], [], [], [], []]
# 2. A is still there after the fresh check: it goes out then, not at 7:00
r = run("2", [(at(21, 59), [], False), (at(2), [A, B], False), (at(6, 30), [A], False), (at(7, 0), [A], False), (at(7, 10), [A], True), (at(7, 12), [A], True)])
ok &= r[3] == [] and r[4] == ["web01 · 5 updates available"] and r[5] == []
# 3. no fresh check comes: sent after 20 minutes anyway
r = run("3", [(at(21, 59), [], False), (at(2), [A, B], False), (at(7, 0), [A, B], False), (at(7, 15), [A, B], False), (at(7, 21), [A, B], False)])
ok &= r[2] == [] and r[3] == [] and r[4] == ["digest: 2 alerts during quiet hours"]
# 4. red still comes through during quiet hours, even after being held as orange
r = run("4", [(at(21, 59), [], False), (at(2), [R], False), (at(3), [dict(R, level="bad")], False), (at(7, 0), [dict(R, level="bad")], False), (at(7, 10), [dict(R, level="bad")], True)])
ok &= r[1] == [] and r[2] == ["app01 · Not responding"] and r[3] == [] and r[4] == []
# 5. a new problem after quiet hours isn't held back by the wait
r = run("5", [(at(21, 59), [], False), (at(2), [A], False), (at(7, 0), [A], False), (at(7, 2), [A, C], False), (at(7, 10), [A, C], True)])
ok &= r[3] == ["db01 · Disk 85% full"] and r[4] == ["web01 · 5 updates available"]
print("PASS" if ok else "FAIL")
