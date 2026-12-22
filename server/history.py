"""
All the graphs' history, in one SQLite database (/var/lib/homelabmgr/history.db):
- samples: the dashboard's own readings of the VMs it's connected to (below);
- series: what vCenter and Proxmox report (put_series / get_series), each source replaced whole when it's read.

The dashboard's own utilization history (what vCenter can't provide): memory for
every machine whose OS the dashboard is connected to, and CPU and network for machines
that aren't in vCenter (physical ones). A light sample every 5 minutes, kept 3 days in
/var/lib/homelabmgr/history.db (SQLite, from Python's standard library).

CPU and network are worked out from counter differences between two samples, so each
point is the average over those 5 minutes, not a single instant.
"""
import contextlib, json, os, sqlite3, time

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
DB = os.path.join(STATE_DIR, "history.db")
STEP = 300
KEEP = 3 * 86400
MAX_GAP = 4 * STEP          # counters further apart than this don't make a rate

# Run on Linux VMs over SSH (python3 -): memory, CPU and network counters. Read-only.
LINUX_SAMPLE = r'''
import json, os, time
m = {}
for line in open("/proc/meminfo"):
    k, v = line.split(":", 1)
    m[k] = int(v.split()[0]) * 1024
cpu = [int(x) for x in open("/proc/stat").readline().split()[1:]]
skip = ("lo", "veth", "docker", "br-", "virbr", "cni", "flannel", "cali", "vnet", "tap", "kube")
rx = tx = 0
for line in open("/proc/net/dev").read().splitlines()[2:]:
    name, data = line.split(":", 1)
    name = name.strip()
    if name.startswith(skip):
        continue
    f = data.split()
    rx += int(f[0]); tx += int(f[8])
print(json.dumps({"ts": int(time.time()), "mem_total": m.get("MemTotal", 0), "mem_avail": m.get("MemAvailable", 0),
                  "cpu_total": sum(cpu[:8]), "cpu_idle": cpu[3] + (cpu[4] if len(cpu) > 4 else 0),
                  "rx": rx, "tx": tx}))
'''


@contextlib.contextmanager
def _db():
    """The database, committed when the block ends (rolled back on an error) and always closed."""
    os.makedirs(STATE_DIR, exist_ok=True)
    c = sqlite3.connect(DB, timeout=30)
    try:
        with c:
            c.execute("CREATE TABLE IF NOT EXISTS samples (host TEXT, ts INTEGER, cpu REAL, mem REAL, net REAL, "
                      "PRIMARY KEY (host, ts))")
            c.execute("CREATE TABLE IF NOT EXISTS counters (host TEXT PRIMARY KEY, ts INTEGER, raw TEXT)")
            # the graphs ask by time, and old samples are dropped by time
            c.execute("CREATE INDEX IF NOT EXISTS samples_ts ON samples (ts)")
            # vCenter's and Proxmox's history: source ("vc", "pve"), its key (a host, VM, node...), metric, time, value
            c.execute("CREATE TABLE IF NOT EXISTS series (src TEXT, key TEXT, metric TEXT, ts INTEGER, v REAL, "
                      "PRIMARY KEY (src, key, metric, ts)) WITHOUT ROWID")
            c.execute("CREATE TABLE IF NOT EXISTS sources (src TEXT PRIMARY KEY, fetched INTEGER)")
            yield c
    finally:
        c.close()


def record(host, raw):
    """raw: ts, mem_total, mem_avail, and either cpu_total/cpu_idle or cpu_pct, and rx/tx byte counters."""
    ts = int(raw.get("ts") or time.time())
    mem = None
    if raw.get("mem_total"):
        mem = round(100 * (1 - raw.get("mem_avail", 0) / raw["mem_total"]), 1)
    with _db() as c:
        row = c.execute("SELECT ts, raw FROM counters WHERE host=?", (host,)).fetchone()
        prev = json.loads(row[1]) if row else None
        cpu = net = None
        if raw.get("cpu_pct") is not None:
            cpu = round(float(raw["cpu_pct"]), 1)
        if prev and 0 < ts - prev.get("ts", 0) <= MAX_GAP:
            dt = ts - prev["ts"]
            if cpu is None and "cpu_total" in raw and "cpu_total" in prev:
                dtot, didle = raw["cpu_total"] - prev["cpu_total"], raw["cpu_idle"] - prev["cpu_idle"]
                if dtot > 0 and 0 <= didle <= dtot:
                    cpu = round(100 * (1 - didle / dtot), 1)
            if "rx" in raw and "rx" in prev:
                d = (raw["rx"] - prev["rx"]) + (raw["tx"] - prev["tx"])
                if d >= 0:                                 # negative = counters reset (reboot)
                    net = round(d * 8 / dt / 1e6, 3)       # Mbit/s
        c.execute("INSERT OR REPLACE INTO counters VALUES (?,?,?)", (host, ts, json.dumps(raw)))
        if cpu is not None or mem is not None or net is not None:
            c.execute("INSERT OR REPLACE INTO samples VALUES (?,?,?,?,?)", (host, ts // STEP * STEP, cpu, mem, net))
        c.execute("DELETE FROM samples WHERE ts < ?", (int(time.time()) - KEEP,))


def forget(hosts_kept):
    with _db() as c:
        rows = [r[0] for r in c.execute("SELECT DISTINCT host FROM samples")]
        for h in rows:
            if h not in hosts_kept:
                c.execute("DELETE FROM samples WHERE host=?", (h,))
                c.execute("DELETE FROM counters WHERE host=?", (h,))


def series(since):
    """{host: {"cpu": [[ts, v]...], "mem": [...], "net": [...]}} since a time."""
    out = {}
    if not os.path.exists(DB):
        return out
    with _db() as c:
        for host, ts, cpu, mem, net in c.execute(
                "SELECT host, ts, cpu, mem, net FROM samples WHERE ts >= ? ORDER BY host, ts", (since,)):
            s = out.setdefault(host, {"cpu": [], "mem": [], "net": []})
            for k, v in (("cpu", cpu), ("mem", mem), ("net", net)):
                if v is not None:
                    s[k].append([ts, v])
    return out


# ---------------------------------------------------------------- vCenter's and Proxmox's history
def put_series(src, data, fetched=None):
    """Replace a source's history: data = {key: {metric: [[ts, v], ...] or {ts: v}}}."""
    rows = []
    for key, ms in (data or {}).items():
        for m, pts in (ms or {}).items():
            for ts, v in (pts.items() if isinstance(pts, dict) else pts):
                if v is not None:
                    rows.append((src, str(key), m, int(ts), float(v)))
    with _db() as c:
        c.execute("DELETE FROM series WHERE src=?", (src,))
        c.executemany("INSERT OR REPLACE INTO series VALUES (?,?,?,?,?)", rows)
        c.execute("INSERT OR REPLACE INTO sources VALUES (?,?)", (src, int(fetched or time.time())))


def get_series(src, since=0):
    """{key: {metric: [[ts, v], ...]}} from a time on, oldest first."""
    out = {}
    if not os.path.exists(DB):
        return out
    with _db() as c:
        for key, m, ts, v in c.execute("SELECT key, metric, ts, v FROM series WHERE src=? AND ts>=? ORDER BY key, metric, ts",
                                       (src, int(since))):
            out.setdefault(key, {}).setdefault(m, []).append([ts, v])
    return out


def fetched(src):
    """When a source's history was last replaced (0: never)."""
    if not os.path.exists(DB):
        return 0
    with _db() as c:
        row = c.execute("SELECT fetched FROM sources WHERE src=?", (src,)).fetchone()
    return row[0] if row else 0

