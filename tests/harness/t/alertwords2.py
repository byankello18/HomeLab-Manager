import sys, time; sys.path.insert(0, "/home/claude/updash2/server")
import monitor
out = []
monitor._tn_issues(out, {"id": "a", "label": "Main NAS", "ok": False, "error": "timed out"})
monitor._tn_issues(out, {"id": "a", "label": "Main NAS", "ok": True,
  "pools": [{"name": "tank", "healthy": False, "status": "DEGRADED", "used": 1, "size": 10}, {"name": "fast", "healthy": True, "used": 85, "size": 100}],
  "disks": [{"name": "sda", "errors": 3}, {"name": "sdb", "errors": 1}, {"name": "sdc", "kind": "HDD", "temp": 58}, {"name": "sdd", "status": "FAULTED"}],
  "tasks": [{"kind": "replication", "name": "tank/media", "state": "bad", "error": "connection lost"}],
  "alerts": [{"level": "warn", "text": "Pool fast has a scrub that found errors."}]})
monitor._bmc_issues(out, {"id": "b", "name": "host1", "ok": False, "error": "no answer"})
monitor._bmc_issues(out, {"id": "b", "name": "host1", "ok": True,
  "temps": [{"name": "CPU1 Temp", "c": 85, "level": "bad", "crit": 80}], "fans": [{"name": "FAN1", "level": "bad", "value": 0, "unit": "RPM"}, {"name": "System Fan 2", "level": "warn", "value": 500, "unit": "RPM"}],
  "psus": [{"name": "PSU1", "level": "bad", "state": "Critical"}]})
monitor._bmc_issues(out, {"id": "b", "name": "host1", "ok": True, "health": "warn"})
for u in ({"configured": True, "ok": False, "error": "connection refused"}, {"configured": True, "ok": True, "status": "battery", "charge": 80.4},
          {"configured": True, "ok": True, "status": "battery", "charge": 18, "overload": True, "replace": True}, {"configured": True, "ok": True, "status": "online", "low": True}):
    out += [i for i in monitor.issues(data={"hosts": []}, ups_state=u, tn_state={"servers": []}, ts_state=[]) if i["cat"] == "ups"]
v = {"ok": True, "vms": [], "hosts": [{"name": "esx1.lab", "connection": "notResponding"}, {"name": "esx2.lab", "connection": "disconnected"}],
     "datastores": [{"name": "ds1", "accessible": False}]}
out += [i for i in monitor.issues(data={"hosts": [], "vsphere": v}, ups_state={}, tn_state={"servers": []}, ts_state=[]) if i["cat"] in ("host", "storage")]
out += [i for i in monitor.issues(data={"hosts": [], "vsphere": {"ok": False, "error": "login failed"}}, ups_state={}, tn_state={"servers": []}, ts_state=[]) if i["cat"] == "host"]
veeam = {"host": "backup01", "log": "old", "joblist": {"error": "access denied"}, "jobs": [{"name": "Nightly", "runs": [{"result": "warn", "detail": "1 VM skipped"}]},
         {"name": "Weekly", "runs": [{"result": "unknown"}], "quiet": True}], "config": {"result": "bad"}}
monitor._veeam_issues(out, veeam, {"backup01": {"ok": False}})
monitor._veeam_issues(out, {"host": "backup02", "log": "none"}, {})
for i in out:
    print(f"{i['level']:4} {i['title']} · {i['text']}")
import tailscale
