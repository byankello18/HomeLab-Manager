"""Monitoring: what's wrong right now, and which of it to send as alerts.

issues() works out every problem from what the dashboard already watches (the VMs' status, vCenter,
the UPS, TrueNAS, Veeam, Tailscale), the same problems the Servers tab's Health shows. A thread in
the API checks every 30 seconds and decides what to send (alert rules, a wait before sending,
reminders, "back to normal", quiet hours) through Web Push (webpush.py).

alerts.json        the rules (mode 644)
alerts-state.json  open problems and what's been sent for them
alerts-history.json  every alert sent (or held, or not delivered), 90 days
"""
import json, os, re, tempfile, threading, time

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
CONF_FILE = os.path.join(STATE_DIR, "alerts.json")
STATE_FILE = os.path.join(STATE_DIR, "alerts-state.json")
HIST_FILE = os.path.join(STATE_DIR, "alerts-history.json")
HIST_KEEP = 90 * 86400
HIST_MAX = 1000
EVERY = 30
# alert kinds, in the order the page lists them
CATS = ["vm", "web", "backup", "ups", "storage", "host", "hw", "updates", "settings", "remote", "plan"]
DEFAULTS = {"rules": {"vm": "serious", "web": "all", "backup": "all", "ups": "all", "storage": "all", "host": "all", "hw": "all",
                      "updates": "serious", "settings": "off", "remote": "all", "plan": "all"},
            "wait_min": 5, "remind_h": 12, "resolved": True,
            "quiet": {"on": False, "from": "23:00", "to": "07:00", "red": True}}
URGENT = {"ups", "plan"}            # never wait, never held by quiet hours
TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
_lock = threading.Lock()
_started = False
_wake = threading.Event()
_checked = {"at": 0}       # the last look, kept here: the file is only rewritten when something changed
STATE_REWRITE = 300
RELEASE_MAX = 20 * 60      # after quiet hours, held alerts wait for a fresh VM check, at most this long        # (or this often, so it stays close after a restart)


def _read(path, default):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def _write(path, d, mode=0o644):
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".alerts-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, separators=(",", ":"))
    os.chmod(tmp, mode)
    os.replace(tmp, path)


# ---------- settings ----------
def load_conf():
    c = _read(CONF_FILE, {})
    out = json.loads(json.dumps(DEFAULTS))
    out["rules"].update({k: v for k, v in (c.get("rules") or {}).items() if k in CATS and v in ("off", "serious", "all")})
    for k in ("wait_min", "remind_h"):
        if isinstance(c.get(k), (int, float)):
            out[k] = c[k]
    if isinstance(c.get("resolved"), bool):
        out["resolved"] = c["resolved"]
    out["quiet"].update({k: v for k, v in (c.get("quiet") or {}).items() if k in out["quiet"]})
    return out


def save_conf(body):
    c = load_conf()
    rules = body.get("rules") or {}
    for k, v in rules.items():
        if k not in CATS or v not in ("off", "serious", "all"):
            raise ValueError("Unknown alert rule")
        c["rules"][k] = v
    for k, lo, hi in (("wait_min", 0, 120), ("remind_h", 0, 168)):
        if k in body:
            try:
                v = float(body[k])
            except (TypeError, ValueError):
                raise ValueError("Enter a number") from None
            if not lo <= v <= hi:
                raise ValueError(f"Between {lo} and {hi}")
            c[k] = int(v) if v == int(v) else v
    if "resolved" in body:
        c["resolved"] = bool(body["resolved"])
    q = body.get("quiet")
    if isinstance(q, dict):
        for k in ("from", "to"):
            if k in q:
                if not TIME_RE.match(str(q[k])):
                    raise ValueError("Enter times like 23:00")
                h, m = str(q[k]).split(":")
                c["quiet"][k] = f"{int(h):02d}:{m}"
        for k in ("on", "red"):
            if k in q:
                c["quiet"][k] = bool(q[k])
    _write(CONF_FILE, c)
    return c


def _quiet(c, t=None):
    q = c["quiet"]
    if not q.get("on"):
        return False
    lt = time.localtime(t or time.time())
    now = lt.tm_hour * 60 + lt.tm_min
    f = int(q["from"][:2]) * 60 + int(q["from"][3:])
    to = int(q["to"][:2]) * 60 + int(q["to"][3:])
    return f <= now < to if f < to else now >= f or now < to


# ---------- what's wrong ----------
def _short(s):
    return (s or "").lower().split(".")[0]


def vs_links(hosts, v):
    """Dashboard VMs to vCenter VMs (as the page does): guest hostname, then IP, then VM name."""
    out = {}
    if not (v or {}).get("ok"):
        return out
    used = set()
    rules = [
        lambda h, m: m.get("hostname") and (m["hostname"].lower() == h["host"].lower() or _short(m["hostname"]) == _short(h["host"])),
        lambda h, m: bool(set(m.get("ips") or []) & set(h.get("ips") or [])),
        lambda h, m: m["name"].lower() in [x for x in (_short(h["host"]), h["host"].lower(), (h.get("name") or "").lower()) if x],
    ]
    for rule in rules:
        for h in hosts:
            if h["host"] in out:
                continue
            m = next((m for m in v.get("vms") or [] if m["id"] not in used and rule(h, m)), None)
            if m:
                out[h["host"]] = m
                used.add(m["id"])
    return out


def _and(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _issue(out, key, cat, level, title, text, item=""):
    out.append({"key": key, "cat": cat, "level": level, "title": title, "text": text,
                "url": f"/#servers/{item}" if item is not None else ""})


def _veeam_issues(out, s, hosts_by):
    import veeam
    now = time.time()
    host = s.get("host", "")
    short = _short(host)
    item = "veeam:" + host
    h = hosts_by.get(host)
    if h and not h.get("ok"):
        _issue(out, f"veeam:{host}:unreachable", "backup", "warn", short, "Can't connect: Veeam results may be out of date", item)
    if s.get("log") == "old":
        _issue(out, f"veeam:{host}:setup", "backup", "warn", short, "Rerun setup: its status script is out of date", item)
    if s.get("log") == "none":
        _issue(out, f"veeam:{host}:nolog", "backup", "warn", short, "Veeam isn't installed", item)
    if (s.get("joblist") or {}).get("error"):
        _issue(out, f"veeam:{host}:joblist", "backup", "warn", "Veeam", f"Can't list jobs: {s['joblist']['error']}", item)
    for j in s.get("jobs") or []:
        runs = j.get("runs") or []
        done = [r for r in runs if r.get("result") != "running"]
        r = done[-1] if done else None
        jk = f"veeam:{host}:job:{j['name']}"
        if r and r.get("result") == "bad":
            _issue(out, jk, "backup", "bad", j["name"], "Backup failed" + (f": {r['detail']}" if r.get("detail") else ""), item)
        elif r and r.get("result") == "warn":
            _issue(out, jk, "backup", "warn", j["name"], "Finished with a warning" + (f": {r['detail']}" if r.get("detail") else ""), item)
        elif r and r.get("result") == "unknown":
            _issue(out, jk, "backup", "warn", j["name"], "No result reported", item)
        if j.get("quiet"):
            _issue(out, jk + ":quiet", "backup", "warn", j["name"], "Hasn't run in over a week", item)
    for vm in s.get("vms") or []:
        late = vm.get("t") and not vm.get("paused") and now - vm["t"] > (vm.get("every") or veeam.WEEKLY)
        if vm.get("result") == "bad":
            _issue(out, f"veeam:{host}:vm:{vm['name']}", "backup", "bad", vm["name"], "Backup failed" + (f" ({vm['job']})" if vm.get("job") else ""), item)
        elif late:
            days = int((now - vm["t"]) // 86400)
            _issue(out, f"veeam:{host}:vm:{vm['name']}", "backup", "warn", vm["name"], f"No backup in {days} days" + (f" ({vm['job']})" if vm.get("job") else ""), item)
    c = s.get("config")
    if c and c.get("result") in ("warn", "bad"):
        _issue(out, f"veeam:{host}:config", "backup", "bad" if c.get("result") == "bad" else "warn", "Veeam",
               "Configuration backup " + ("failed" if c.get("result") == "bad" else f"finished with a warning"), item)


def _bmc_issues(out, s):
    """A server's BMC (bmc.py): temperatures past the BMC's own limits, fans, power supplies, its health."""
    nm, base = s.get("name") or s.get("host", ""), f"bmc:{s.get('id', '')}"
    item = f"esx:{s['link']}" if s.get("link") else base
    if s.get("ok") is False:
        _issue(out, base + ":unreachable", "hw", "warn", nm, f"Can't reach the BMC: {s.get('error') or 'no answer'}", item)
        return
    if not s.get("ok"):
        return
    found = False
    for t in s.get("temps") or []:
        if t.get("level") in ("warn", "bad"):
            lim = t.get("crit") if t["level"] == "bad" else t.get("warn")
            _issue(out, f"{base}:temp:{t['name']}", "hw", t["level"], nm, f"{t['name']} running hot: {t['c']:.0f} °C" + (f" (limit {lim:.0f})" if lim else ""), item)
            found = True
    for f in s.get("fans") or []:
        if f.get("level") in ("warn", "bad"):
            _issue(out, f"{base}:fan:{f['name']}", "hw", f["level"], nm, ("" if "fan" in f["name"].lower() else "Fan ") + f"{f['name']} {'failed' if f['level'] == 'bad' else 'is low'} ({f['value']} {f['unit']})", item)
            found = True
    for p in s.get("psus") or []:
        if p.get("level") in ("warn", "bad"):
            _issue(out, f"{base}:psu:{p['name']}", "hw", p["level"], nm, ("" if re.search(r"power|psu|ps\d", p["name"], re.I) else "Power supply ") + f"{p['name']}: {str(p.get('state') or 'not healthy').lower()}", item)
            found = True
    if not found and s.get("health") in ("warn", "bad"):
        _issue(out, f"{base}:health", "hw", s["health"], nm, "Hardware problem: check the BMC's event log", item)


def _pve_issues(out, s):
    """A Proxmox connection (proxmox.py): can't connect, a node offline, lost quorum, storage full or
    unavailable, a guest stopped that's set to start at boot."""
    if s.get("duplicate"):
        return                          # the same cluster through a second connection: alerted on once
    sid, nm = s.get("id", ""), s.get("name") or "Proxmox"
    base = f"pve:{sid}"
    if s.get("ok") is False:
        _issue(out, base + ":unreachable", "host", "warn", nm, f"Can't connect: {s.get('error') or 'no answer'}", base)
        return
    if not s.get("ok"):
        return
    acc = s.get("access")
    if acc and not acc["privs"]:
        _issue(out, base + ":access", "host", "warn", nm, "The API token can't see anything: give the token itself a role "
               "(Datacenter → Permissions → Add → API Token Permission), not just its user", base)
    elif acc and not acc["caps"].get("see"):
        _issue(out, base + ":access", "host", "warn", nm, "The API token can't see everything: it lacks "
               + " and ".join(acc["missing"]["see"]), base)
    if s.get("cluster") and not s.get("quorate", True):
        _issue(out, base + ":quorum", "host", "bad", nm, "Cluster has lost quorum", base)
    for n in s.get("nodes") or []:
        if not n.get("online"):
            _issue(out, f"{base}:node:{n['name']}", "host", "bad", n["name"], "Node offline", f"{base}:n:{n['name']}")
    for n in s.get("nodes") or []:         # pending updates on a node (Proxmox doesn't mark security ones)
        u = n.get("updates") or {}
        if n.get("online") and u.get("count"):
            pv = f" (Proxmox VE {u['pve'][0].split('-')[0]} → {u['pve'][1].split('-')[0]})" if u.get("pve") else ""
            _issue(out, f"{base}:node:{n['name']}:updates", "updates", "warn", n["name"],
                   f"{u['count']} update{'s' if u['count'] != 1 else ''} available{pv}", f"{base}:n:{n['name']}")
    for a in s.get("addresses") or []:      # a backup address that doesn't answer while its node is up
        if a.get("ok") is False:
            host = a["url"].split("://")[-1].rsplit(":", 1)[0]
            _issue(out, f"{base}:addr:{host}", "host", "warn", a.get("node") or nm,
                   f"Backup address doesn't answer ({host}): {a.get('error') or 'no answer'}", base)
    seen = set()
    for x in s.get("storage") or []:
        k = x["name"] if x.get("shared") else f"{x['node']}/{x['name']}"
        if k in seen:
            continue
        seen.add(k)
        where = base if x.get("shared") else f"{base}:n:{x['node']}"
        title = x["name"] if x.get("shared") else f"{x['name']} on {x['node']}"
        node_up = any(n["name"] == x["node"] and n.get("online") for n in s.get("nodes") or [])
        if x.get("status") not in ("available", "") and node_up and x.get("total"):
            _issue(out, f"{base}:storage:{k}", "storage", "bad", title, "Storage unavailable", where)
        elif (x.get("pct") or 0) >= 80:
            _issue(out, f"{base}:storage:{k}", "storage", "bad" if x["pct"] >= 90 else "warn", title, f"{round(x['pct'])}% full", where)
    lim = (s.get("snapshot_days") or 7) * 86400
    for g in s.get("guests") or []:
        if g.get("status") == "stopped" and g.get("onboot"):
            _issue(out, f"{base}:guest:{g['vmid']}:stopped", "vm", "warn", g["name"], "Stopped, but set to start at boot", f"{base}:{g['vmid']}")
        old = [x for x in g.get("snapshots") or [] if x.get("time") and time.time() - x["time"] > lim]
        if old:
            days = int((time.time() - old[0]["time"]) // 86400)
            _issue(out, f"{base}:guest:{g['vmid']}:snapshot", "storage", "warn", g["name"], f"Snapshot is {days} day{'s' if days != 1 else ''} old", f"{base}:{g['vmid']}")
    _pve_backup_issues(out, s, base, nm)


def _pve_backup_issues(out, s, base, nm):
    """Proxmox backup jobs: one that failed (and hasn't worked since), a guest whose newest backup is overdue
    for how often it's usually backed up, or one a running job keeps missing."""
    bk = s.get("backups") or {}
    if bk.get("error"):
        _issue(out, base + ":backups", "backup", "warn", nm, f"Can't read backup jobs: {bk['error']}", base)
        return
    now = time.time()
    for j in bk.get("jobs") or []:
        if not j.get("enabled"):
            continue
        done = [r for r in j.get("runs") or [] if r["result"] != "running"]
        last = done[-1] if done else None
        if last and last["result"] == "failed" and now - last["start"] < 2 * 86400:
            _issue(out, f"{base}:backup:{j['id']}", "backup", "bad", j["name"], f"Backup failed: {last.get('error') or 'see the task log in Proxmox'}", base)
        ran = any(r["result"] in ("ok", "warn") for r in j.get("runs") or [])
        for g in j.get("guests") or []:
            k = f"{base}:backup:{j['id']}:{g['vmid']}"
            if g.get("last") and g.get("every"):
                due = max(26 * 3600, 2 * g["every"])
                age = now - g["last"]
                if age > due:
                    d = int(age // 86400)
                    _issue(out, k, "backup", "warn", g["name"], f"Backup overdue: the newest is {d} day{'s' if d != 1 else ''} old", f"{base}:{g['vmid']}")
            elif not g.get("last") and ran:
                _issue(out, k, "backup", "warn", g["name"], f"Not backed up: {j['name']} runs but has no backup of it", f"{base}:{g['vmid']}")


def _tn_issues(out, s):
    name = s.get("label") or (s.get("system") or {}).get("hostname") or s.get("host", "")
    item = "tn:" + s.get("id", "")
    base = f"tn:{s.get('id', '')}"
    if s.get("off"):
        return                          # often off, and off now: nothing to alert on until it's back
    if s.get("ok") is False:
        _issue(out, base + ":unreachable", "storage", "warn", name, f"Can't connect: {s.get('error') or 'no answer'}", item)
        return
    if not s.get("ok"):
        return
    for p in s.get("pools") or []:
        pct = 100 * p["used"] / p["size"] if p.get("size") else 0
        if not p.get("healthy"):
            _issue(out, f"{base}:pool:{p['name']}", "storage", "bad", name, f"Pool {p['name']} is {str(p.get('status') or 'not healthy').lower()}", item)
        elif pct >= 80:
            _issue(out, f"{base}:pool:{p['name']}", "storage", "bad" if pct >= 90 else "warn", name, f"Pool {p['name']} {round(pct)}% full", item)
    for d in s.get("disks") or []:
        hdd = d.get("kind") == "HDD"
        t = d.get("temp")
        if d.get("errors") or (d.get("status") and d["status"] != "ONLINE"):
            _issue(out, f"{base}:disk:{d['name']}", "storage", "bad", name,
                   f"Disk {d['name']}: " + (f"{d['errors']} error{'s' if d['errors'] != 1 else ''}" if d.get("errors") else str(d.get("status")).lower()), item)
        elif t is not None and t >= (55 if hdd else 75):
            _issue(out, f"{base}:disk:{d['name']}", "storage", "bad", name, f"Disk {d['name']} running hot: {round(t)} °C", item)
    for t in s.get("tasks") or []:
        if t.get("enabled") is not False and t.get("state") == "bad":
            _issue(out, f"{base}:task:{t.get('kind')}:{t.get('name')}", "backup", "warn", name,
                   f"{str(t.get('kind') or 'Task').capitalize()} failed" + (": " + " · ".join(x for x in (t.get("name"), t.get("error")) if x) if t.get("name") or t.get("error") else ""), item)
    for a in s.get("alerts") or []:
        if re.search(r"cloud sync|replication|snapshot", a.get("text") or "", re.I):
            continue
        key = f"{base}:alert:" + re.sub(r"\d+", "#", (a.get("text") or "")[:80])
        _issue(out, key, "storage", a.get("level") or "warn", name, a.get("text") or "TrueNAS alert", item)


def issues(data=None, ups_state=None, tn_state=None, ts_state=None):
    """Every problem right now: [{key, cat, level ("warn" | "bad"), title, text, url}]."""
    import collect, store, truenas, ups
    data = data if data is not None else collect._read_status()
    ups_state = ups_state if ups_state is not None else ups.state()
    tn_state = tn_state if tn_state is not None else truenas.state()
    out = []
    v = data.get("vsphere") or None
    hosts = data.get("hosts") or []
    links = vs_links(hosts, v)
    linked = {m["id"] for m in links.values()}
    snap_days = (v or {}).get("snapshot_days") or 7
    hidden = set((v or {}).get("hidden") or [])
    try:
        settings = store.get_settings()
    except Exception:
        settings = None
    now = time.time()

    def snap_text(m):
        days = int((now - m["snapshots"][0]["created"]) // 86400)
        return f"Snapshot is {days} day{'s' if days != 1 else ''} old"

    def snap_old(m):
        sn = m.get("snapshots") or []
        return bool(sn and sn[0].get("created") and (now - sn[0]["created"]) / 86400 >= snap_days)

    for h in hosts:
        name = h.get("name") or h["host"]
        m = links.get(h["host"])
        k = h["host"]
        if m and m.get("power") != "poweredOn":
            continue                            # turned off on purpose (its OS readings are from before)
        if not h.get("ok"):
            # the failed check is from before vCenter last started it (it's booting, the next check will tell)
            if m and m.get("uptime") is not None and v and (h.get("checked") or 0) < (v.get("checked") or 0) - m["uptime"]:
                continue
            _issue(out, f"vm:{k}:down", "vm", "bad", name, ("Not responding: " + str(h.get("error") or "no answer").split("\n")[0])[:200], k)
            continue
        if h.get("failed_units"):
            _issue(out, f"vm:{k}:units", "vm", "bad", name, f"{len(h['failed_units'])} service{'s' if len(h['failed_units']) != 1 else ''} failed: "
                   + ", ".join(h["failed_units"][:4]), k)
        cs = (h.get("docker") or {}).get("containers") or []
        bad = [c["name"] for c in cs if c.get("health") == "unhealthy"]
        if bad:
            _issue(out, f"vm:{k}:containers", "vm", "bad", name, f"Unhealthy container{'s' if len(bad) != 1 else ''}: " + ", ".join(bad[:4]), k)
        own = [d for d in h.get("disks") or [] if not d.get("net")]     # shares: the NAS warns about its own space
        worst = max([d.get("pct") or 0 for d in own] or [0])
        if worst >= 80:
            d = max(own, key=lambda d: d.get("pct") or 0)
            _issue(out, f"vm:{k}:disk", "storage", "bad" if worst >= 90 else "warn", name, f"Disk {round(worst)}% full" + (f" ({d['mount']})" if d.get("mount") else ""), k)
        if h.get("security"):
            _issue(out, f"vm:{k}:security", "updates", "bad", name, f"{h['security']} security update{'s' if h['security'] != 1 else ''}"
                   + (f" · {h['total']} total" if h.get("total", 0) > h["security"] else ""), k)
        elif h.get("total"):
            _issue(out, f"vm:{k}:updates", "updates", "warn", name, f"{h['total']} update{'s' if h['total'] != 1 else ''} available", k)
        if h.get("reboot_required"):
            _issue(out, f"vm:{k}:reboot", "updates", "warn", name, "Restart needed to finish updates", k)
        if settings and h.get("os_family") != "windows":
            try:
                diff = store.differs(h, settings)
            except Exception:
                diff = []
            if diff:
                _issue(out, f"vm:{k}:settings", "settings", "warn", name,
                       _and([{"timezone": "Timezone", "ntp": "NTP", "dns": "DNS"}[x] for x in diff]) + (" differs" if len(diff) == 1 else " differ") + " from your defaults", k)
        if m and snap_old(m):
            _issue(out, f"vm:{k}:snapshot", "storage", "warn", name, snap_text(m), k)
        for a in m.get("alarms") or [] if m else []:
            _issue(out, f"vm:{k}:alarm:{a.get('name')}", "vm", "bad" if a.get("status") == "red" else "warn", name, "vCenter alarm: " + (a.get("name") or "unnamed"), k)

    if v and not v.get("ok"):
        _issue(out, "vc:unreachable", "host", "warn", "vCenter", f"Can't connect: {v.get('error') or 'no answer'}", "")
    elif v:
        for m in v.get("vms") or []:
            if m["id"] in linked or m["id"] in hidden or m.get("template") or m.get("power") != "poweredOn":
                continue
            item = "vc:" + m["id"]
            for a in m.get("alarms") or []:
                _issue(out, f"vc:{m['id']}:alarm:{a.get('name')}", "vm", "bad" if a.get("status") == "red" else "warn", m["name"], "vCenter alarm: " + (a.get("name") or "unnamed"), item)
            if snap_old(m):
                _issue(out, f"vc:{m['id']}:snapshot", "storage", "warn", m["name"], snap_text(m), item)
        for x in v.get("hosts") or []:
            nm = _short(x["name"])
            item = "esx:" + x["name"]
            if x.get("connection") != "connected":
                _issue(out, f"esx:{x['name']}:down", "host", "bad", nm, "Not responding to vCenter" if x.get("connection") == "notResponding" else "Disconnected from vCenter", item)
                continue
            for s in x.get("sensors") or []:
                _issue(out, f"esx:{x['name']}:sensor:{s.get('name')}", "host", "bad" if s.get("status") == "red" else "warn", nm, "Sensor problem: " + (s.get("name") or "unnamed"), item)
            for a in x.get("alarms") or []:
                _issue(out, f"esx:{x['name']}:alarm:{a.get('name')}", "host", "bad" if a.get("status") == "red" else "warn", nm, "vCenter alarm: " + (a.get("name") or "unnamed"), item)
        for d in v.get("datastores") or []:
            if not d.get("accessible"):
                _issue(out, f"ds:{d['name']}:down", "storage", "bad", d["name"], "Datastore offline", "")
            elif (d.get("pct") or 0) >= 80:
                _issue(out, f"ds:{d['name']}:full", "storage", "bad" if d["pct"] >= 90 else "warn", d["name"], f"{round(d['pct'])}% full", "")

    u = ups_state or {}
    if u.get("configured"):
        nm = u.get("label") or u.get("model") or "UPS"
        if u.get("ok") is False:
            _issue(out, "ups:unreachable", "ups", "warn", nm, f"Can't connect: {u.get('error') or 'no answer'}", "ups")
        elif u.get("ok"):
            low = u.get("low") or (u.get("status") == "battery" and u.get("charge") is not None and u["charge"] < 25)
            if u.get("status") == "battery":
                _issue(out, "ups:battery", "ups", "bad" if low else "warn", nm,
                       f"On battery · {round(u['charge'])}%" + (" · low" if low else "") if u.get("charge") is not None else "On battery", "ups")
            elif low:
                _issue(out, "ups:low", "ups", "bad", nm, "Battery low", "ups")
            if u.get("overload"):
                _issue(out, "ups:overload", "ups", "warn", nm, "Overloaded: reduce the load", "ups")
            if u.get("replace"):
                _issue(out, "ups:replace", "ups", "warn", nm, "Battery needs replacing", "ups")

    for s in (tn_state or {}).get("servers") or []:
        _tn_issues(out, s)
    try:
        import bmc
        for s in bmc.state()["servers"]:
            _bmc_issues(out, s)
    except Exception:
        pass
    try:
        import proxmox
        pv = proxmox.state()
        for s in pv["servers"]:
            _pve_issues(out, dict(s, snapshot_days=pv["snapshot_days"]))
    except Exception:
        pass
    by = {h["host"]: h for h in hosts}
    for s in (data.get("veeam") or {}).values():
        _veeam_issues(out, s, by)

    # websites (the Apps tab's links, webmon.py)
    try:
        import links, webmon
        web = webmon.state()
        for x in links.get()["links"]:
            r = web.get(x["id"])
            if r and not r.get("up") and webmon.monitored(x):
                _issue(out, f"web:{x['id']}", "web", "bad", x["name"], f"Site down: {r.get('error') or 'no answer'}", None)
                out[-1]["url"] = x["url"]
    except Exception:
        pass

    t = ts_state
    if t is None:
        try:
            import tailscale
            t = tailscale.health()
        except Exception:
            t = None
    for i in t or []:
        _issue(out, i["key"], "remote", i["level"], "Tailscale", i["text"], None)
        out[-1]["url"] = "/#settings/tailscale"
    try:
        import autobackup
        for i in autobackup.health():
            _issue(out, i["key"], "backup", i["level"], "Automatic backup", i["text"], None)
            out[-1]["url"] = "/#settings/backup"
    except Exception:
        pass
    # one per key (the first wins)
    seen, uniq = set(), []
    for i in out:
        if i["key"] not in seen:
            seen.add(i["key"])
            uniq.append(i)
    return uniq


# ---------- sending ----------
_hist_lock = threading.Lock()


def _hist_add(entries):
    with _hist_lock:            # the alert loop and the shutdown plan's threads both add to it
        h = _read(HIST_FILE, [])
        h.extend(entries)
        cut = time.time() - HIST_KEEP
        h = [e for e in h if e.get("t", 0) >= cut][-HIST_MAX:]
        _write(HIST_FILE, h)


def history(limit=300):
    return list(reversed(_read(HIST_FILE, [])[-limit:]))


def _deliver(kind, a, title, body, level, url, urgent=False, cat=None):
    """Send to every device, and log it."""
    import webpush
    r = webpush.send({"title": title, "body": body, "tag": (a or {}).get("key") or kind, "url": url or "/#monitoring",
                      "level": level, "urgent": urgent, "t": int(time.time())})
    _hist_add([{"t": int(time.time()), "kind": kind, "key": (a or {}).get("key", ""), "cat": cat or (a or {}).get("cat", ""),
                "level": level, "title": title, "text": body, "sent": r["sent"], "failed": r["failed"][:5]}])
    return r


def notify(kind, title, body, level="warn", url="/#monitoring", cat="plan", urgent=True):
    """For other parts of the app (the shutdown plan): send now if its rule allows."""
    c = load_conf()
    mode = c["rules"].get(cat, "all")
    if mode == "off" or (mode == "serious" and level != "bad" and kind != "test"):
        _hist_add([{"t": int(time.time()), "kind": kind, "key": "", "cat": cat, "level": level, "title": title,
                    "text": body, "sent": 0, "failed": [], "note": "alerts for this are off"}])
        return {"sent": 0, "failed": []}
    return _deliver(kind, None, title, body, level, url, urgent=urgent, cat=cat)


def send_test(only=None):
    import webpush
    r = webpush.send({"title": "Test alert", "body": "Alerts will look like this.", "tag": "test",
                      "url": "/#monitoring/devices", "level": "ok", "t": int(time.time())}, only=only)
    _hist_add([{"t": int(time.time()), "kind": "test", "key": "", "cat": "", "level": "ok", "title": "Test alert",
                "text": "sent to " + ("one device" if only else "every device"), "sent": r["sent"], "failed": r["failed"][:5]}])
    return r


def tick(now=None, found=None):
    """Compare what's wrong now with what's open, and send what the rules say."""
    now = now or time.time()
    c = load_conf()
    found = found if found is not None else issues()
    with _lock:
        st = _read(STATE_FILE, {})
        sig = lambda: json.dumps({k: v for k, v in st.items() if k != "checked"}, sort_keys=True)
        before = sig()
        first = "open" not in st
        opn = st.get("open") or {}
        quiet = _quiet(c, now)
        was_quiet = st.get("quiet", False)
        cur = {i["key"]: i for i in found}
        todo = []           # (kind, alert)
        for k, i in cur.items():
            a = opn.get(k)
            if not a:
                a = opn[k] = dict(i, first=int(now), sent=0, sent_level="", last_sent=0, baseline=first)
            else:
                a.update(level=i["level"], title=i["title"], text=i["text"], url=i["url"], cat=i["cat"])
            mode = c["rules"].get(a["cat"], "all")
            if mode == "off" or (mode == "serious" and a["level"] != "bad"):
                continue
            urgent = a["cat"] in URGENT
            if not a["sent"]:
                if a.get("baseline"):
                    if c["remind_h"] and now - a["first"] >= c["remind_h"] * 3600:
                        todo.append(("reminder", a))
                elif urgent or now - a["first"] >= c["wait_min"] * 60:
                    todo.append(("problem", a))
            elif a["level"] == "bad" and a["sent_level"] == "warn":
                todo.append(("worse", a))
            elif c["remind_h"] and now - a["last_sent"] >= c["remind_h"] * 3600:
                todo.append(("reminder", a))
        gone = [opn.pop(k) for k in list(opn) if k not in cur]
        # quiet hours: hold what isn't urgent (or red, if red may come through)
        send, held = [], []
        for kind, a in todo:
            if quiet and a["cat"] not in URGENT and not (c["quiet"]["red"] and a["level"] == "bad"):
                if not a.get("held"):
                    a["held"] = int(now)
                    held.append(a)
                continue
            send.append((kind, a))
        morning = []
        # quiet hours just ended: what was held goes out together, but only once a full check has run since
        # (VM results can be 15 minutes old), so anything that fixed itself overnight isn't sent
        if was_quiet and not quiet:
            st["release"] = int(now)
        if quiet:
            st.pop("release", None)
        elif st.get("release") and (_fresh_since(st["release"]) or now - st["release"] >= RELEASE_MAX):
            morning = [a for a in opn.values() if a.get("held") and not a["sent"]]
            for a in opn.values():
                a.pop("held", None)
            st.pop("release", None)
        send = [(kind, a) for kind, a in send if a not in morning and (quiet or not a.get("held"))]
        resolved = [a for a in gone if a.get("sent") and c["resolved"] and not quiet]
        last_written = st.get("checked") or 0
        st.update(open=opn, quiet=quiet)
        for kind, a in send:
            a["sent"] = int(now)
            a["last_sent"] = int(now)
            a["sent_level"] = a["level"]
            a.pop("baseline", None)
        for a in morning:
            a["sent"] = a["last_sent"] = int(now)
            a["sent_level"] = a["level"]
        _checked["at"] = int(now)
        if first or sig() != before or now - last_written >= STATE_REWRITE:
            st["checked"] = int(now)
            _write(STATE_FILE, st)
    # send outside the lock (each push can take a moment)
    for kind, a in send:
        prefix = {"reminder": "Still: ", "worse": "Worse: "}.get(kind, "")
        _deliver(kind, a, prefix + a["title"], a["text"], a["level"], a["url"], urgent=a["cat"] in URGENT)
    if len(morning) == 1:
        a = morning[0]
        _deliver("problem", a, a["title"], a["text"], a["level"], a["url"])
    elif morning:
        _deliver("digest", None, f"{len(morning)} alerts during quiet hours",
                 "\n".join(f"{a['title']} · {a['text']}" for a in morning[:8]), max((a["level"] for a in morning), key=lambda l: l == "bad"),
                 "/#monitoring", cat="")
    for a in resolved:
        _deliver("resolved", a, f"Resolved: {a['title']}", a["text"], "ok", a["url"])
    if held:
        _hist_add([{"t": int(now), "kind": "held", "key": a["key"], "cat": a["cat"], "level": a["level"], "title": a["title"],
                    "text": a["text"], "sent": 0, "failed": [], "note": "quiet hours"} for a in held])


def _fresh_since(t):
    """Has a full VM check finished since t?"""
    try:
        import collect
        return (collect._read_status().get("generated") or 0) >= t
    except Exception:
        return True


def _alerting(a, c):
    mode = c["rules"].get(a["cat"], "all")
    return not (mode == "off" or (mode == "serious" and a["level"] != "bad"))


def badge():
    """Just what the Monitoring tab's badge needs (the page asks every 20 seconds from the other tabs)."""
    c = load_conf()
    opn = [a for a in ((_read(STATE_FILE, {}).get("open") or {}).values()) if _alerting(a, c)]
    return {"n": len(opn), "bad": any(a["level"] == "bad" for a in opn)}


def state():
    """For the Monitoring tab."""
    import webpush
    st = _read(STATE_FILE, {})
    c = load_conf()
    opn = sorted((st.get("open") or {}).values(), key=lambda a: (a["level"] != "bad", -a.get("first", 0)))
    for a in opn:
        a["alerting"] = _alerting(a, c)
    return {"conf": c, "open": opn, "checked": max(st.get("checked") or 0, _checked["at"]), "quiet_now": _quiet(c),
            "devices": webpush.devices(), "push": webpush.available(), "cats": CATS, "recent": history(10)}


def start():
    global _started
    with _lock:
        if _started:
            return
        _started = True

    def loop():
        time.sleep(20)          # let the UPS and TrueNAS readers get their first readings
        while True:
            try:
                tick()
            except Exception as e:
                print(f"alerts: {type(e).__name__}: {e}", flush=True)
            _wake.wait(EVERY)
            _wake.clear()
    threading.Thread(target=loop, daemon=True).start()


def wake():
    _wake.set()
