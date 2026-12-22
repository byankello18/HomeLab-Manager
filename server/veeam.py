"""Veeam Backup & Replication on the Servers tab, read on the Windows VM it runs on.

You pick that VM in Settings → Integrations → Veeam (veeam-conf.json). Veeam's REST API is mostly
closed to the free Community Edition, but its PowerShell module isn't: the VM's status script
(agent/windows-status.ps1, running as SYSTEM) runs a helper every 5 minutes that asks Veeam for
- its jobs (Get-VBRJob): which exist, their schedule, next run and the VMs they name, and its version
- their runs for the last 30 days (Get-VBRBackupSession): start, end, result, who started it, and
  each VM's own result in that run (Get-VBRTaskSession), so a VM is always tied to the right job,
  even with two jobs running at once
- each VM's restore points and the space they take (Get-VBRRestorePoint), and its newest one
- the configuration backup's last result (Get-VBRConfigurationBackupJob)
This module keeps the latest of that for the picked VM (veeam.json) and works out the page.
"""
import json, os, re, statistics, tempfile, time

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
STATE_FILE = os.path.join(STATE_DIR, "veeam.json")
CONF_FILE = os.path.join(STATE_DIR, "veeam-conf.json")
RUNS_SHOWN = 14                 # recent runs per job on the page
DAILY = 2 * 86400               # a VM in a daily job is overdue after 2 days without a backup
WEEKLY = 8 * 86400              # ... in a weekly one after 8


def _load():
    try:
        with open(STATE_FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, d, mode=0o644):
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".veeam-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, separators=(",", ":"))
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def _save(d):
    _write(STATE_FILE, d)


def _read(path, default):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


# ---------- settings: which VM ----------
def load_conf():
    return _read(CONF_FILE, {})


def server_host():
    """The VM picked as the Veeam server, or ""."""
    c = load_conf()
    return (c.get("host") or "").lower()


def _windows():
    import collect                      # collect imports this module; import it only when needed
    return [{"host": h["host"], "name": h.get("name") or ""} for h in collect.load_hosts() if h.get("os") == "windows"]


def public_conf():
    """For Settings: the picked VM, and the Windows VMs to pick from."""
    return {"host": load_conf().get("host") or "", "windows_servers": _windows()}


def save_conf(body):
    host = (body.get("host") or "").strip()
    wins = {w["host"].lower(): w["host"] for w in _windows()}
    if host and host.lower() not in wins:
        raise ValueError("Pick one of your Windows VMs (add it with Add VM or Connect OS first)")
    c = {"host": wins.get(host.lower(), "")}
    if c["host"] != load_conf().get("host"):        # another server: its history starts fresh
        _save({})
    _write(CONF_FILE, c, 0o600)
    return c


def remove():
    for p in (CONF_FILE, STATE_FILE):
        try:
            os.remove(p)
        except OSError:
            pass


# ---------- what the helper sends ----------
def _arr(x):
    """A list, however PowerShell wrote it ({"value": [...]}, a lone object, or nothing)."""
    if isinstance(x, list):
        return x
    if isinstance(x, dict):
        return x.get("value") or [] if "value" in x and "Count" in x else [x]
    return []


def _num(x):
    return int(x) if isinstance(x, (int, float)) and x > 0 else 0


def _str(x, n=200):
    return str(x if x is not None else "")[:n]


_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def _sched(x):
    """A job's schedule from the helper (helper version 11+), checked: {kind, ...} or None."""
    if not isinstance(x, dict):
        return None
    tm = lambda v: v if isinstance(v, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v) else None
    k = x.get("kind")
    if k == "daily" and tm(x.get("time")):
        days = [d for d in _arr(x.get("on")) if d in _DAYS]
        kind = x.get("days") if x.get("days") in ("Everyday", "WeekDays", "SelectedDays") else "Everyday"
        return {"kind": "daily", "time": x["time"], "days": kind, "on": [d for d in _DAYS if d in days]}
    if k == "monthly" and tm(x.get("time")):
        week = x.get("week") if x.get("week") in ("First", "Second", "Third", "Fourth", "Last", "OnDay") else "OnDay"
        day = _str(x.get("day"), 12) if str(x.get("day") or "")[:3] in _DAYS else ""
        date = x.get("date") if isinstance(x.get("date"), int) and 1 <= x["date"] <= 31 else None
        return {"kind": "monthly", "time": x["time"], "week": week, "day": day, "date": date}
    if k == "periodic" and isinstance(x.get("every"), int) and 0 < x["every"] <= 100000:
        return {"kind": "periodic", "every": x["every"], "unit": "Hours" if x.get("unit") == "Hours" else "Minutes"}
    if k == "continuous":
        return {"kind": "continuous"}
    if k == "after":
        return {"kind": "after", "job": _str(x.get("job"), 120)}
    return None


def _clean(p):
    """The helper's result, checked: {"t", "jobs", "sessions", "points", "config", "version"}, or
    {"t", "error"} when it couldn't ask Veeam, or None while it hasn't run yet."""
    if not isinstance(p, dict) or p.get("pending"):
        return None
    t = _num(p.get("t"))
    if not p.get("ok"):
        return {"t": t, "error": _str(p.get("error") or "Veeam's PowerShell module didn't answer", 300)}
    jobs = []
    for j in _arr(p.get("jobs")):
        if not isinstance(j, dict) or not j.get("name"):
            continue
        objs = [o for o in _arr(j.get("objects")) if isinstance(o, dict) and o.get("name")]
        jobs.append({"name": _str(j["name"]), "id": _str(j.get("id"), 60), "type": _str(j.get("type"), 40),
                     "scheduled": j.get("scheduled") is not False, "next": _num(j.get("next")), "sched": _sched(j.get("sched")),
                     # only VMs count as VMs; a tag, folder or other container (or no type) doesn't
                     "objects": [_str(o["name"]) for o in objs if re.search(r"virtual ?machine|^vm$", str(o.get("type") or ""), re.I)][:200]})
    sessions = []
    for x in _arr(p.get("sessions")):
        if not isinstance(x, dict) or not (x.get("job") or x.get("job_id")):
            continue
        sessions.append({"id": _str(x.get("id"), 60), "job": _str(x.get("job")), "job_id": _str(x.get("job_id"), 60),
                         "start": _num(x.get("start")), "end": _num(x.get("end")), "result": _str(x.get("result"), 20),
                         "state": _str(x.get("state"), 20), "by": _str(x.get("by"), 120), "detail": _str(x.get("detail"), 400),
                         "tasks": [{"vm": _str(k.get("vm")), "status": _str(k.get("status"), 20), "reason": _str(k.get("reason"), 300)}
                                   for k in _arr(x.get("tasks")) if isinstance(k, dict) and k.get("vm")][:200]})
    points = [{"job": _str(x.get("job")), "job_id": _str(x.get("job_id"), 60), "vm": _str(x["vm"]), "n": _num(x.get("n")),
               "size": _num(x.get("size")), "last": _num(x.get("last"))}
              for x in _arr(p.get("points")) if isinstance(x, dict) and x.get("vm")]
    c = p.get("config") if isinstance(p.get("config"), dict) else None
    return {"t": t, "jobs": jobs, "sessions": sessions[-1000:], "points": points, "version": _str(p.get("version"), 40),
            "config": {"result": _str(c.get("result"), 20), "state": _str(c.get("state"), 20), "t": _num(c.get("t"))} if c else None}


def ingest(host, payload):
    """Keep the Veeam server's latest helper result (from its status). Called by the collector while it
    holds the status lock, so writes don't overlap. A failed or pending one keeps the last good one."""
    d = _load()
    cur = {k: v for k, v in (d.get(host) or {}).items() if k in ("ps", "error", "since", "read")}
    p = _clean(payload)
    if p and "error" not in p:
        cur.update(ps=p, error="")
    elif p:
        cur["error"] = p["error"]
    cur.setdefault("since", int(time.time()))
    cur["read"] = int(time.time())
    d = {host: cur}                     # only the picked server is kept
    _save(d)


# ---------- the page ----------
def _result(word, state=""):
    if state and state.lower() not in ("stopped", ""):
        return "running"
    w = (word or "").lower()
    return "ok" if w.startswith("success") else "warn" if w.startswith("warn") else "bad" if w.startswith("fail") or w.startswith("error") else "unknown"


def _task(status):
    """A VM's result in a run: ok / warn / bad, or running while it's still going."""
    r = _result(status)
    return "running" if r == "unknown" and re.search(r"progress|pending|wait", status or "", re.I) else r


def _by(who):
    """Who started a run: the user (without the domain), or "" when Veeam's schedule did."""
    w = (who or "").strip()
    if not w or re.search(r"system|scheduler", w, re.I):
        return ""
    return w.split("\\")[-1].split("@")[0]


def _every(job, runs):
    """How often a job runs, from the time between its runs (or its name when there's only one run):
    (seconds before its VMs count as overdue, "daily" | "weekly" | None)."""
    starts = sorted(r["start"] or r["end"] for r in runs if r["start"] or r["end"])
    gaps = [b - a for a, b in zip(starts, starts[1:]) if b - a > 3600]
    if gaps:
        g = statistics.median(gaps)
        return (DAILY, "daily") if g <= 36 * 3600 else (WEEKLY, "weekly")
    if re.search(r"daily|nightly", job, re.I):
        return DAILY, "daily"
    if re.search(r"weekly", job, re.I):
        return WEEKLY, "weekly"
    return WEEKLY, None


def summary(host, log="ok"):
    """What the page shows for the Veeam server: its jobs (each with recent runs), each VM's last
    backup, and the configuration backup. Times are Unix seconds; the page works out ages.
    log is how the helper's results are reaching us: "ok", "wait" (no check yet), "old" (its status
    script predates this: Re-run setup) or "none" (Veeam isn't on that VM)."""
    cur = _load().get(host) or {}
    p = cur.get("ps") or {}
    now = time.time()
    since = cur.get("since") or 0
    young = not (since and now - since > WEEKLY and log == "ok")      # we haven't been watching for a week yet
    sess = sorted(p.get("sessions") or [], key=lambda x: x["start"] or x["end"])
    out_jobs, out_vms = [], []
    for lj in p.get("jobs") or []:
        mine = [x for x in sess if (lj["id"] and x["job_id"] == lj["id"]) or (not x["job_id"] and x["job"] == lj["name"])]
        runs = [{"start": x["start"], "end": x["end"] if _result(x["result"], x["state"]) != "running" else 0,
                 "result": _result(x["result"], x["state"]), "word": x["result"] if x["state"].lower() in ("stopped", "") else "Running",
                 "detail": x["detail"] or next((k["reason"] for k in x["tasks"] if k["reason"]), ""),
                 "by": _by(x["by"]), "vms": [{"name": k["vm"], "result": _task(k["status"])} for k in x["tasks"]]} for x in mine]
        every, cadence = _every(lj["name"], runs)
        done = [r for r in runs if r["result"] != "running"]
        out_jobs.append({"name": lj["name"], "kind": (lj["type"] or "Backup").replace("VMware ", ""), "every": every, "cadence": cadence,
                         "runs": runs[-RUNS_SHOWN:], "last_ok": max([r["end"] for r in done if r["result"] == "ok"] or [0]), "changed": 0,
                         "scheduled": lj["scheduled"], "next": lj["next"], "sched": lj.get("sched"), "objects": lj["objects"],
                         "quiet": lj["scheduled"] and not runs and not young})
        # its VMs: the ones in its newest finished run (that's who's in it now, tags and all), the VMs
        # the job names, and any with restore points in it
        last = next((x for x in reversed(mine) if x["tasks"] and _result(x["result"], x["state"]) != "running"), None)
        names = {k["vm"].lower(): k["vm"] for k in (last or {}).get("tasks", [])}
        for o in lj["objects"]:
            names.setdefault(o.lower(), o)
        pts = [x for x in p.get("points") or [] if (lj["id"] and x["job_id"] == lj["id"]) or x["job"] == lj["name"]]
        if not last:
            for x in pts:
                names.setdefault(x["vm"].lower(), x["vm"])
        for key, name in sorted(names.items()):
            tasks = [(x, k) for x in mine for k in x["tasks"] if k["vm"].lower() == key]
            fin = [(x, k) for x, k in tasks if _result(x["result"], x["state"]) != "running"]
            res = _result(fin[-1][1]["status"]) if fin else ""
            pt = [x for x in pts if x["vm"].lower() == key]
            ok_end = max([x["end"] for x, k in fin if _result(k["status"]) in ("ok", "warn")] or [0])
            out_vms.append({"name": name, "job": lj["name"], "t": max([x["last"] for x in pt] or [0]) or ok_end,
                            "result": "" if res in ("ok", "unknown") else res, "every": every, "paused": not lj["scheduled"],
                            "points": sum(x["n"] for x in pt), "size": sum(x["size"] for x in pt),
                            "reason": fin[-1][1]["reason"] if fin and res in ("warn", "bad") else ""})
    out_jobs.sort(key=lambda j: (-(max([r["start"] or r["end"] or 0 for r in j["runs"]] or [0])), j["name"].lower()))
    out_vms.sort(key=lambda v: (v["name"].lower(), v["job"].lower()))
    c = p.get("config")
    config = None
    if c:
        # While it runs Veeam reports LastState Working and LastResult "None" (and "None" again right after its
        # service restarts): that's no result yet, not a problem. Only Warning and Failed are.
        st = (c.get("state") or "").lower()
        busy = st not in ("", "stopped", "idle", "none")
        word = c["result"] or ""
        res = "running" if busy else _result(word)
        if res == "unknown":
            res = "none"
        config = {"t": c.get("t") or 0, "result": res,
                  "word": "Running" if busy else word if res != "none" else "No Result Yet"}
    jl = {"t": p.get("t") or 0, "error": cur.get("error") or "", "ok": bool(p)} if log == "ok" else None
    return {"host": host, "read": cur.get("read") or 0, "since": since, "log": log, "jobs": out_jobs, "vms": out_vms,
            "config": config, "version": p.get("version") or "", "joblist": jl, "setup_old": False}
