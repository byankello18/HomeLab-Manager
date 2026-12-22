"""Proxmox VE: nodes, VMs, containers and storage, read with an API token.

proxmox.json (mode 600) keeps {"servers": [{"id": "pve1", "label": "", "url": "https://pve1.example.lan:8006",
"token_id": "homelabmgr@pve!dashboard", "secret": "...", "verify": false}], "snapshot_days": 7}.
A connection is one Proxmox node's address: if that node is in a cluster, the connection sees the whole cluster
(one per cluster is enough); a standalone node needs its own. Two connections to the same cluster are shown once.

A background thread reads each connection every few minutes (Settings → Servers → Check intervals):
/cluster/resources (nodes, guests, storage: one call), /cluster/status (the cluster's name and quorum), each
online node's /status (CPU model, versions), the IP addresses of running guests (containers from Proxmox
itself, VMs from the QEMU guest agent when it's running) and, for stopped guests only, whether they're set
to start at boot. The token needs read access (the PVEAuditor role on /) for this; power and snapshots need
more (see README → Proxmox)."""
import json, os, re, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

import schedule
import tlsctx

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
CONF_FILE = os.path.join(STATE_DIR, "proxmox.json")
MAX_SERVERS = 16
TOKEN_RE = re.compile(r"^[A-Za-z0-9._\-]{1,64}@[A-Za-z0-9._\-]{1,64}![A-Za-z0-9._\-]{1,64}$")
SECRET_RE = re.compile(r"^[A-Za-z0-9\-]{8,128}$")

_lock = threading.Lock()
_now = {}                # id -> {"at": epoch, "data": {...}}
_ips = {}                # (server id, node, vmid) -> (epoch, [ips])
_onboot = {}             # (server id, node, vmid) -> (epoch, bool)
_snaps = {}              # (server id, node, vmid) -> (epoch, [snapshots])
_nodex = {}              # (server id, node) -> (epoch, {dns, ssh, ntp, nics})
_bk = {}                 # server id -> (epoch, backups): read every 10 minutes (listing backup storage is slow)
_upd = {}                # (server id, node) -> (epoch, updates): every 30 minutes (Proxmox refreshes its list daily)
UPD_EVERY = 1800
BK_EVERY = 600
BK_DAYS = 14
HSTEP = 300              # the graphs' step (history.STEP): Proxmox's own readings averaged into 5-minute points
_hist = {"series": {}, "fetched": 0}    # "<conn>:n:<node>" | "<conn>:<vmid>" -> {cpu|mem|net: [[ts, v], ...]}
_hist_loaded = False
_hist_at = {}            # connection id -> when its history was last read
_busy = {}               # (server id, vmid) -> {"action", "name", "at"}: a power or snapshot task still running
_errors = {}             # (server id, vmid) -> {"action", "name", "error", "at"}: the last one that failed
SNAP_EVERY = 900         # snapshot lists are read every 15 minutes (and right after a snapshot action)
ACTIONS = {"start": "Start", "shutdown": "Shut down", "reboot": "Reboot", "stop": "Stop"}
SNAP_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_\-]{1,39}$")
_wake = threading.Event()
_started = False


class PVEError(Exception):
    pass


# ---------------------------------------------------------------- settings
def _read():
    try:
        with open(CONF_FILE) as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def load_conf():
    return [s for s in _read().get("servers") or [] if isinstance(s, dict) and s.get("id") and s.get("url")]


def snapshot_days():
    try:
        return max(1, min(365, int(_read().get("snapshot_days") or 7)))
    except (TypeError, ValueError):
        return 7


def _write(servers=None, snapshot_days_=None):
    c = _read()
    if servers is not None:
        c["servers"] = servers
    if snapshot_days_ is not None:
        c["snapshot_days"] = snapshot_days_
    os.makedirs(STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".proxmox-")
    with os.fdopen(fd, "w") as f:
        json.dump(c, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONF_FILE)


def urls(s):
    """Its addresses in order: the one entered, then the other nodes' (tried when one doesn't answer)."""
    return [s["url"]] + [u for u in s.get("alt_urls") or [] if u.lower() != s["url"].lower()]


def public(s):
    return {"id": s["id"], "label": s.get("label", ""), "url": s["url"], "alt_urls": s.get("alt_urls") or [], "token_id": s.get("token_id", ""),
            "has_secret": bool(s.get("secret")), "verify": bool(s.get("verify"))}


def public_conf():
    return {"servers": [public(s) for s in load_conf()], "max": MAX_SERVERS, "snapshot_days": snapshot_days()}


def _url(raw, what="Enter a Proxmox node's address, like https://pve1.example.lan:8006"):
    url = str(raw or "").strip().rstrip("/")
    if url and "://" not in url:
        url = "https://" + url
    try:
        u = urllib.parse.urlparse(url)
        port = u.port
    except ValueError:
        raise ValueError(what) from None
    if u.scheme != "https" or not u.hostname or u.path not in ("", "/") or u.query or u.username:
        raise ValueError(what)
    return url if port else url + ":8006"


def clean(body, old):
    url = _url(body.get("url"))
    alts = body.get("alt_urls") or []
    if isinstance(alts, str):
        alts = re.split(r"[\s,;]+", alts)
    alt_urls = []
    for a in alts if isinstance(alts, list) else []:
        if str(a or "").strip():
            a = _url(a, f"“{str(a)[:60]}” under Other nodes isn't an address, like pve2.example.lan or https://192.168.1.12:8006")
            if a.lower() != url.lower() and a.lower() not in (x.lower() for x in alt_urls):
                alt_urls.append(a)
    if len(alt_urls) > 15:
        raise ValueError("That's more nodes than a connection holds (16 addresses)")
    label = " ".join(str(body.get("label") or "").split())
    if len(label) > 60:
        raise ValueError("Keep the display name under 60 characters")
    tid = str(body.get("token_id") or "").strip()
    if not TOKEN_RE.match(tid):
        raise ValueError("Enter the API token's ID, like homelabmgr@pve!dashboard")
    # a saved secret only goes back to the address it was saved for
    same = url.lower() == str(old.get("url") or "").lower() and tid == old.get("token_id")
    secret = str(body.get("secret") or "").strip() or (old.get("secret", "") if same else "")
    if not secret:
        raise ValueError("Type the secret again: the address or token changed" if old.get("secret") else "Enter the token's secret")
    if not SECRET_RE.match(secret):
        raise ValueError("That doesn't look like a Proxmox token secret")
    return {"id": old.get("id") or "", "label": label, "url": url, "alt_urls": alt_urls, "token_id": tid, "secret": secret,
            "verify": body.get("verify") is True}


def save_server(body):
    """Add (no id) or change (id) a connection. Tests it first; returns (server, test result)."""
    servers = load_conf()
    sid = str(body.get("id") or "")
    old = next((s for s in servers if s["id"] == sid), None) if sid else {}
    if old is None:
        raise ValueError("That connection isn't in the list any more")
    if not sid and len(servers) >= MAX_SERVERS:
        raise ValueError(f"That's as many connections as the list holds ({MAX_SERVERS})")
    s = clean(body, old)
    if any(x["url"].lower() == s["url"].lower() and x["id"] != sid for x in servers):
        raise ValueError(f"{s['url']} is already in the list")
    r = test(s)
    if not sid:
        n = 1
        while any(x["id"] == f"pve{n}" for x in servers):
            n += 1
        s["id"] = f"pve{n}"
        servers.append(s)
    else:
        servers = [s if x["id"] == sid else x for x in servers]
    _write(servers)
    with _lock:
        _now.pop(s["id"], None)
    poke()
    return s, r


def remove(sid):
    servers = load_conf()
    if not any(s["id"] == sid for s in servers):
        raise ValueError("That connection isn't in the list any more")
    _write([s for s in servers if s["id"] != sid])
    with _lock:
        _now.pop(sid, None)


def save_options(body):
    try:
        days = int(body.get("snapshot_days"))
    except (TypeError, ValueError):
        raise ValueError("Enter a number of days") from None
    if not 1 <= days <= 365:
        raise ValueError("Pick 1 to 365 days")
    _write(snapshot_days_=days)
    return public_conf()


# ---------------------------------------------------------------- talking to Proxmox
_good = {}            # connection id -> the address that last answered (tried first)


class _Unreachable(PVEError):
    """No answer at all from that address: the next one is tried (for a change, only if it surely never
    got there: after a timeout it may have, and doing it twice could start, or roll back, twice)."""
    def __init__(self, msg, maybe_sent=False):
        super().__init__(msg)
        self.maybe_sent = maybe_sent


class Client:
    def __init__(self, s):
        self.sid = s.get("id") or ""
        self.urls = urls(s)
        first = _good.get(self.sid)
        if first in self.urls:
            self.urls = [first] + [u for u in self.urls if u != first]
        self.url = self.urls[0]
        self.down = {}                      # addresses that didn't answer, with why
        self.auth = f"PVEAPIToken={s['token_id']}={s['secret']}"
        self.ctx = tlsctx.for_(s.get("verify"))

    def req(self, method, path, data=None, timeout=15):
        """Through the address that answered last; one that doesn't answer at all moves it on to the next.
        Any answer (even an error) is the cluster's, so that's never retried elsewhere."""
        last = None
        for u in [self.url] + [x for x in self.urls if x != self.url and x not in self.down]:
            try:
                out = self._req(u, method, path, data, timeout)
            except _Unreachable as e:
                if method != "GET" and e.maybe_sent:
                    raise PVEError(f"{e} (not tried through another node: it may have got there)") from None
                self.down[u] = str(e)
                last = e
                continue
            if u != self.url:
                self.url = u
            if self.sid and len(self.urls) > 1:
                _good[self.sid] = u
            return out
        if len(self.urls) > 1:
            raise PVEError(f"None of its {len(self.urls)} addresses answer ({last})") from None
        raise PVEError(str(last)) from None

    def _req(self, url, method, path, data, timeout):
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        r = urllib.request.Request(url.rstrip("/") + "/api2/json" + path, data=body, method=method, headers={
            "Authorization": self.auth, "Accept": "application/json",
            **({"Content-Type": "application/x-www-form-urlencoded"} if body is not None else {})})
        try:
            with urllib.request.urlopen(r, timeout=timeout, context=self.ctx) as resp:
                raw = resp.read(16 << 20)
        except urllib.error.HTTPError as e:
            msg = ""
            try:
                j = json.loads(e.read(65536) or b"{}")
                msg = j.get("message") or "; ".join(f"{k}: {v}" for k, v in (j.get("errors") or {}).items())
            except (ValueError, AttributeError, OSError):
                pass
            if e.code == 401:
                raise PVEError("Proxmox refused the token (check its ID and secret)") from None
            if e.code == 595:
                raise PVEError("Proxmox can't reach that node (is it offline?)") from None
            if e.code == 403:
                raise PVEError("The token isn't allowed to do that" + (f": {msg.strip()}" if msg else "")) from None
            raise PVEError(f"Proxmox answered HTTP {e.code}" + (f": {str(msg).strip()[:200]}" if msg else "")) from None
        except urllib.error.URLError as e:
            rs = e.reason
            if "CERTIFICATE_VERIFY_FAILED" in str(rs):
                raise PVEError("Its certificate isn't trusted (turn off Check certificate)") from None
            raise _Unreachable(f"Can't reach it: {getattr(rs, 'strerror', None) or rs}", isinstance(rs, TimeoutError)) from None
        except (TimeoutError, OSError) as e:
            raise _Unreachable(f"Can't reach it: {getattr(e, 'strerror', None) or e or 'timed out'}", isinstance(e, TimeoutError)) from None
        try:
            return json.loads(raw or b"{}").get("data")
        except (ValueError, AttributeError):
            raise PVEError("That doesn't answer like Proxmox") from None

    def get(self, path, **kw):
        return self.req("GET", path, **kw)

    def post(self, path, data=None, **kw):
        return self.req("POST", path, data or {}, **kw)

    def delete(self, path, **kw):
        return self.req("DELETE", path, **kw)


def _n(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _pct(used, total):
    used, total = _n(used), _n(total)
    return round(100 * used / total, 1) if used is not None and total else None


def _addr_list(ifaces):
    """IPv4 addresses from a container's /interfaces or the guest agent's network-get-interfaces."""
    out = []
    for i in ifaces or []:
        if not isinstance(i, dict) or str(i.get("name") or "").startswith(("lo", "docker", "br-", "veth", "virbr")):
            continue
        if i.get("inet"):                                                    # container: "192.168.1.5/24"
            out.append(str(i["inet"]).split("/")[0])
        for a in i.get("ip-addresses") or []:                                # guest agent
            if isinstance(a, dict) and a.get("ip-address-type") == "ipv4":
                out.append(str(a.get("ip-address")))
    return [a for a in dict.fromkeys(out) if a and not a.startswith(("127.", "169.254."))]


# what each feature needs, as Proxmox names its privileges (on /, propagated)
NEEDS = [("see", "See nodes, VMs and containers", ("Sys.Audit", "VM.Audit")),
         ("storage", "Storage", ("Datastore.Audit",)),
         ("ips", "VMs' IP addresses", ("VM.GuestAgent.Audit|VM.Monitor",)),
         ("power", "Power (start, shut down, reboot, stop)", ("VM.PowerMgmt",)),
         ("snapshots", "Snapshots (take, delete)", ("VM.Snapshot",)),
         ("rollback", "Roll back snapshots", ("VM.Snapshot.Rollback",)),
         ("nodes", "Shut nodes down (shutdown plan)", ("Sys.PowerMgmt",))]
ALL_PRIVS = "Sys.Audit VM.Audit Datastore.Audit VM.GuestAgent.Audit VM.PowerMgmt VM.Snapshot VM.Snapshot.Rollback Sys.PowerMgmt"


def caps(cl):
    """What the token may do: {privs: [...], caps: {key: True|False}, missing: {key: [privilege, ...]}}, or None
    if Proxmox won't say. With Privilege Separation on, a token has only the permissions given to it, not its user's."""
    try:
        got = cl.get("/access/permissions?path=%2F", timeout=8) or {}
    except PVEError:
        return None
    have = set((got.get("/") or {}).keys()) if isinstance(got, dict) else set()
    out, missing = {}, {}
    for key, _, need in NEEDS:
        lack = [p.split("|")[0] for p in need if not any(x in have for x in p.split("|"))]
        out[key] = not lack
        if lack:
            missing[key] = lack
    return {"privs": sorted(have), "caps": out, "missing": missing, "labels": {k: lbl for k, lbl, _ in NEEDS}}


def gather(s):
    cl = Client(s)
    ver = cl.get("/version") or {}
    res = cl.get("/cluster/resources") or []
    perm = caps(cl)
    try:
        cst = cl.get("/cluster/status") or []
    except PVEError:
        cst = []
    clus = next((x for x in cst if isinstance(x, dict) and x.get("type") == "cluster"), None)
    quorate = {x.get("name"): bool(x.get("online")) for x in cst if isinstance(x, dict) and x.get("type") == "node"}
    local = next((x.get("name") for x in cst if isinstance(x, dict) and x.get("type") == "node" and x.get("local")), "")
    node_ips = {x.get("name"): x.get("ip") for x in cst if isinstance(x, dict) and x.get("type") == "node" and x.get("name")}

    nodes, guests, storage = [], [], []
    for r in res:
        if not isinstance(r, dict):
            continue
        t = r.get("type")
        if t == "node":
            nodes.append({"name": r.get("node") or "", "online": r.get("status") == "online",
                          "cpu_pct": round(100 * r["cpu"], 1) if _n(r.get("cpu")) is not None and r.get("status") == "online" else None,
                          "cpus": r.get("maxcpu"), "mem": r.get("mem"), "mem_total": r.get("maxmem"),
                          "mem_pct": _pct(r.get("mem"), r.get("maxmem")), "disk": r.get("disk"), "disk_total": r.get("maxdisk"),
                          "uptime": r.get("uptime") or 0})
        elif t in ("qemu", "lxc") and not r.get("template"):
            guests.append({"vmid": int(r.get("vmid") or 0), "name": r.get("name") or f"{t} {r.get('vmid')}",
                           "type": t, "node": r.get("node") or "", "status": r.get("status") or "unknown", "pool": r.get("pool") or "",
                           "cpu_pct": round(100 * r["cpu"], 1) if _n(r.get("cpu")) is not None and r.get("status") == "running" else None,
                           "cpus": r.get("maxcpu"), "mem": r.get("mem"), "mem_total": r.get("maxmem"),
                           "mem_pct": _pct(r.get("mem"), r.get("maxmem")) if r.get("status") == "running" else None,
                           "disk": r.get("disk"), "disk_total": r.get("maxdisk"), "uptime": r.get("uptime") or 0,
                           "tags": [x for x in re.split(r"[;, ]+", str(r.get("tags") or "")) if x],
                           "lock": r.get("lock") or "", "ha": (r.get("hastate") or ""),
                           "netin": r.get("netin"), "netout": r.get("netout")})
        elif t == "storage":
            storage.append({"name": r.get("storage") or "", "node": r.get("node") or "", "status": r.get("status") or "",
                            "type": r.get("plugintype") or "", "shared": bool(r.get("shared")), "content": r.get("content") or "",
                            "used": r.get("disk"), "total": r.get("maxdisk"), "pct": _pct(r.get("disk"), r.get("maxdisk"))})

    def node_detail(n):
        try:
            d = cl.get(f"/nodes/{urllib.parse.quote(n['name'])}/status", timeout=10) or {}
        except PVEError:
            return
        ci = d.get("cpuinfo") or {}
        n.update(cpu_model=ci.get("model") or "", sockets=ci.get("sockets"), cores=ci.get("cores"),
                 pve_version=str(d.get("pveversion") or "").split("/")[1] if "/" in str(d.get("pveversion") or "") else str(d.get("pveversion") or ""),
                 kernel=(d.get("current-kernel") or {}).get("release") or str(d.get("kversion") or "").split(" ")[0],
                 load=[_n(x) for x in d.get("loadavg") or []][:3], swap_pct=_pct((d.get("swap") or {}).get("used"), (d.get("swap") or {}).get("total")))

    now = time.time()

    def guest_ips(g):
        k = (s["id"], g["node"], g["vmid"])
        with _lock:
            cached = _ips.get(k)
        if cached and now - cached[0] < 600:
            g["ips"] = cached[1]
            return
        path = f"/nodes/{urllib.parse.quote(g['node'])}/{g['type']}/{g['vmid']}"
        try:
            if g["type"] == "lxc":
                ips = _addr_list(cl.get(path + "/interfaces", timeout=6))
            else:
                ips = _addr_list((cl.get(path + "/agent/network-get-interfaces", timeout=6) or {}).get("result"))
        except PVEError:
            ips = cached[1] if cached else []                   # no guest agent: keep what was known
        g["ips"] = ips
        with _lock:
            _ips[k] = (now, ips)

    def guest_onboot(g):
        """Its settings: start at boot, OS type, hostname (containers), whether the QEMU guest agent is on."""
        k = (s["id"], g["node"], g["vmid"])
        with _lock:
            cached = _onboot.get(k)
        if cached and now - cached[0] < 900:
            g.update(cached[1])
            return
        try:
            c = cl.get(f"/nodes/{urllib.parse.quote(g['node'])}/{g['type']}/{g['vmid']}/config", timeout=6) or {}
            agent = str(c.get("agent") or "0")
            cfg = {"onboot": str(c.get("onboot") or "0") == "1", "ostype": str(c.get("ostype") or ""),
                   "hostname": str(c.get("hostname") or "") if g["type"] == "lxc" else "",
                   "agent": None if g["type"] == "lxc" else (agent.split(",")[0] in ("1", "enabled=1")),
                   "cores": c.get("cores"), "sockets": c.get("sockets")}
        except PVEError:
            cfg = cached[1] if cached else {"onboot": False}
        g.update(cfg)
        with _lock:
            _onboot[k] = (now, cfg)

    def node_more(n):
        """DNS servers, SSH and time service, network cards: they change rarely, so every 10 minutes."""
        k = (s["id"], n["name"])
        with _lock:
            cached = _nodex.get(k)
        if cached and now - cached[0] < 600:
            n.update(cached[1])
            return
        base = f"/nodes/{urllib.parse.quote(n['name'])}"
        x = {}
        try:
            d = cl.get(base + "/dns", timeout=6) or {}
            x["dns"] = [d[f"dns{i}"] for i in (1, 2, 3) if d.get(f"dns{i}")]
            x["search"] = d.get("search") or ""
        except PVEError:
            pass
        try:
            sv = {str(v.get("name") or v.get("service")): v for v in cl.get(base + "/services", timeout=6) or [] if isinstance(v, dict)}
            st = lambda v: None if not v else {"running": v.get("state") == "running", "enabled": v.get("unit-state") in ("enabled", None)}  # noqa: E731
            x["ssh"] = st(sv.get("sshd"))
            x["ntp"] = st(sv.get("chrony") or sv.get("systemd-timesyncd"))
            x["ntp_name"] = "chrony" if sv.get("chrony") else "timesyncd" if sv.get("systemd-timesyncd") else ""
        except PVEError:
            pass
        try:
            ifs = cl.get(base + "/network", timeout=6) or []
            bridges = {i.get("iface"): i for i in ifs if isinstance(i, dict) and i.get("type") in ("bridge", "OVSBridge")}
            def carries(name):
                return [b for b, i in bridges.items() if name in re.split(r"[\s,]+", str(i.get("bridge_ports") or ""))]
            x["nics"] = sorted(({"name": i.get("iface"), "type": i.get("type"), "active": bool(i.get("active")),
                                 "bridges": carries(i.get("iface")), "cidr": i.get("cidr") or ""}
                                for i in ifs if isinstance(i, dict) and i.get("type") in ("eth", "bond")), key=lambda i: i["name"])
            x["bridges"] = sorted(({"name": b, "cidr": i.get("cidr") or "", "ports": str(i.get("bridge_ports") or "")}
                                   for b, i in bridges.items()), key=lambda b: b["name"])
        except PVEError:
            pass
        n.update(x)
        with _lock:
            _nodex[k] = (now, x)

    def node_updates(n):
        """Its pending package updates, from the list Proxmox refreshes each day (as its Updates page shows).
        Proxmox VE 9 lets Sys.Audit read it; older versions want Sys.Modify, so a refusal is said, not hidden."""
        k = (s["id"], n["name"])
        with _lock:
            cached = _upd.get(k)
        if cached and now - cached[0] < UPD_EVERY:
            n["updates"] = cached[1]
            return
        try:
            rows = [r for r in cl.get(f"/nodes/{urllib.parse.quote(n['name'])}/apt/update", timeout=20) or [] if isinstance(r, dict)]
            pkgs = sorted(({"name": r.get("Package") or "", "old": r.get("OldVersion") or "", "new": r.get("Version") or "",
                            "origin": r.get("Origin") or ""} for r in rows), key=lambda p: p["name"])
            mgr = next((p for p in pkgs if p["name"] == "pve-manager"), None)
            u = {"count": len(pkgs), "pkgs": pkgs[:300], "pve": [mgr["old"], mgr["new"]] if mgr else None,
                 "kernel": any(re.match(r"^(proxmox|pve)-kernel-", p["name"]) for p in pkgs)}
        except PVEError as e:
            u = {"error": "denied" if str(e).startswith("The token isn't allowed") else str(e)}
            if cached and u["error"] != "denied":
                u = cached[1]                      # a passing hiccup: keep the last list
        n["updates"] = u
        with _lock:
            _upd[k] = (now, u)

    def guest_snaps(g):
        k = (s["id"], g["node"], g["vmid"])
        with _lock:
            cached = _snaps.get(k)
        if cached and now - cached[0] < SNAP_EVERY:
            g["snapshots"] = cached[1]
            return
        try:
            raw = cl.get(f"/nodes/{urllib.parse.quote(g['node'])}/{g['type']}/{g['vmid']}/snapshot", timeout=8) or []
            sn = sorted(({"name": x.get("name"), "time": int(x.get("snaptime") or 0), "description": str(x.get("description") or "").strip(),
                          "ram": bool(x.get("vmstate"))} for x in raw if isinstance(x, dict) and x.get("name") and x.get("name") != "current"),
                        key=lambda x: x["time"])
        except PVEError:
            sn = cached[1] if cached else []
        g["snapshots"] = sn
        with _lock:
            _snaps[k] = (now, sn)

    online = {n["name"] for n in nodes if n["online"]}
    with ThreadPoolExecutor(max_workers=6) as ex:
        jobs = [ex.submit(node_detail, n) for n in nodes if n["online"]]
        jobs += [ex.submit(guest_snaps, g) for g in guests if g["node"] in online]
        jobs += [ex.submit(guest_ips, g) for g in guests if g["status"] == "running"]
        jobs += [ex.submit(guest_onboot, g) for g in guests if g["node"] in online]
        jobs += [ex.submit(node_more, n) for n in nodes if n["online"]]
        jobs += [ex.submit(node_updates, n) for n in nodes if n["online"]]
        for j in jobs:
            j.result()
    for n in nodes:
        n["ip"] = node_ips.get(n["name"]) or ""
    for g in guests:
        g.setdefault("ips", [])
        g.setdefault("onboot", None)
        g.setdefault("snapshots", [])
    nodes.sort(key=lambda n: n["name"])
    guests.sort(key=lambda g: (g["name"].lower(), g["vmid"]))
    storage.sort(key=lambda x: (x["shared"] is False, x["name"], x["node"]))
    return {"ok": True, "version": ver.get("version") or "", "cluster": (clus or {}).get("name") or "",
            "quorate": bool((clus or {}).get("quorate", 1)), "nodes": nodes, "guests": guests, "storage": storage,
            "quorum_nodes": quorate, "via_node": local or (nodes[0]["name"] if len(nodes) == 1 else ""),
            "via_url": cl.url, "node_ips": node_ips, "addresses": _check_addresses(s, cl, nodes, node_ips),
            "access": perm, "backups": _backups(s, cl, nodes, guests, storage)}


# ---------------------------------------------------------------- backups (Proxmox's own backup jobs)
def _job_vmids(j, guests):
    """The guests a backup job covers: all of them (but those excluded), a list, or a pool's."""
    ids = {str(g["vmid"]) for g in guests}
    if j.get("all") in (1, "1", True):
        return sorted(ids - set(re.split(r"[\s,;]+", str(j.get("exclude") or ""))), key=int)
    if j.get("pool"):
        return sorted({str(g["vmid"]) for g in guests if g.get("pool") == j["pool"]}, key=int)
    return [v for v in re.split(r"[\s,;]+", str(j.get("vmid") or "")) if v.isdigit()]


WDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _sched_days(sched):
    """The weekdays (0 = Monday) a Proxmox schedule runs on ("sun 03:00", "mon..fri 22:00", "sat,sun 4:00"),
    or None for every day or a schedule this doesn't read (monthly, say)."""
    first = str(sched or "").strip().lower().split(" ")[0]
    if not first or not re.match(r"^[a-z]{3}", first):
        return None
    days = set()
    for part in first.split(","):
        a, _, b = part.partition("..")
        if a[:3] not in WDAYS or (b and b[:3] not in WDAYS):
            return None
        i, k = WDAYS.index(a[:3]), WDAYS.index((b or a)[:3])
        while True:
            days.add(i)
            if i == k:
                break
            i = (i + 1) % 7
    return days


def _backups(s, cl, nodes, guests, storage):
    """Backup jobs (Datacenter → Backup), each with what it covers, its last 14 days and each guest's newest
    backup; guests in no job. Results come from the backups on the job's storage (what's really there) and
    from the nodes' backup tasks (failures, and one that's running). Every 10 minutes."""
    now = time.time()
    with _lock:
        cached = _bk.get(s["id"])
    if cached and now - cached[0] < BK_EVERY:
        return cached[1]
    try:
        jobs = cl.get("/cluster/backup", timeout=10) or []
    except PVEError as e:
        out = {"error": str(e), "jobs": [], "unprotected": []}
        with _lock:
            _bk[s["id"]] = (now, out)
        return out
    online = [n["name"] for n in nodes if n.get("online")]
    names = {str(g["vmid"]): g["name"] for g in guests}
    since = now - BK_DAYS * 86400
    # the backups on each storage a job writes to: a shared one listed once, a node's own on each node
    want = {j.get("storage") for j in jobs if j.get("storage")}
    files = {}                                     # storage -> [(vmid, ctime)]
    for name in want:
        rows = [x for x in storage if x["name"] == name and x["node"] in online]
        for x in (rows[:1] if rows and rows[0].get("shared") else rows):
            try:
                for f in cl.get(f"/nodes/{urllib.parse.quote(x['node'])}/storage/{urllib.parse.quote(name)}/content?content=backup", timeout=20) or []:
                    if isinstance(f, dict) and f.get("vmid") and f.get("ctime"):
                        files.setdefault(name, []).append((str(f["vmid"]), int(f["ctime"])))
            except PVEError:
                continue
    # backup tasks on each node: failed ones and a running one
    tasks = []
    for n in online:
        try:
            for t in cl.get(f"/nodes/{urllib.parse.quote(n)}/tasks?typefilter=vzdump&limit=60&source=all", timeout=10) or []:
                if isinstance(t, dict) and (t.get("starttime") or 0) >= since:
                    tasks.append({"node": n, "start": int(t["starttime"]), "end": t.get("endtime"), "status": t.get("status"),
                                  "vmid": str(t.get("id") or ""), "upid": t.get("upid") or ""})
        except PVEError:
            continue
    # a failed or running task's log says which guests it backed up, and which failed and why
    for t in tasks:
        if t["upid"] and (not t["end"] or (t["status"] and t["status"] != "OK")):
            try:
                log = cl.get(f"/nodes/{urllib.parse.quote(t['node'])}/tasks/{urllib.parse.quote(t['upid'])}/log?limit=5000", timeout=10) or []
                text = "\n".join(str(x.get("t") or "") for x in log if isinstance(x, dict))
                t["vms"] = set(re.findall(r"Starting Backup of VM (\d+)", text))
                t["failed"] = dict(re.findall(r"ERROR: Backup of VM (\d+) failed - ([^\n]*)", text))
            except PVEError:
                pass
    node_of = {str(g["vmid"]): g["node"] for g in guests}
    out_jobs, covered = [], set()
    for j in jobs:
        if not isinstance(j, dict):
            continue
        vmids = _job_vmids(j, guests)
        if j.get("enabled", 1) not in (0, "0", False):
            covered |= set(vmids)
        mine = [(v, t) for v, t in files.get(j.get("storage"), []) if v in vmids]
        # another job can write to the same storage: only its own days count as its runs
        wd = _sched_days(j.get("schedule") or j.get("dow"))
        mine_days = [(v, t) for v, t in mine if wd is None or time.localtime(t).tm_wday in wd]
        runs = {}
        for v, t in mine_days:                     # a day: which of its guests were backed up
            if t >= since:
                day = runs.setdefault(time.strftime("%Y-%m-%d", time.localtime(t)), {"start": t, "vms": set()})
                day["vms"].add(v)
                day["start"] = min(day["start"], t)
        run_list = [{"start": r["start"], "result": "ok" if r["vms"] >= set(vmids) else "warn", "vms": sorted(r["vms"])} for r in runs.values()]
        nodes_of = {node_of.get(v) for v in vmids} | ({j["node"]} if j.get("node") else set())
        for t in tasks:
            if "vms" in t:                         # its log named its guests: this job's if it backed up any of them
                if not (t["vms"] & set(vmids)) and not (set(t.get("failed") or {}) & set(vmids)):
                    continue
            elif t["node"] not in nodes_of or (t["vmid"] and t["vmid"] not in vmids):
                continue
            if not t["end"]:
                run_list.append({"start": t["start"], "result": "running", "vms": sorted(t.get("vms") or [])})
            elif t["status"] and t["status"] != "OK":
                bad = {v: m for v, m in (t.get("failed") or {}).items() if v in vmids}
                if "vms" in t and not bad:
                    continue                       # it failed, but not on this job's guests
                err = "; ".join(f"{names.get(v, 'VM ' + v)}: {m.strip()}" for v, m in bad.items()) or str(t["status"])
                run_list.append({"start": t["start"], "end": t["end"], "result": "failed", "error": err[:300], "vms": sorted(bad)})
        newest = {}
        for v, t in mine:
            newest[v] = max(newest.get(v, 0), t)
        gaps = {}
        for v in vmids:                            # how often each guest is backed up, from its own backups
            ts = sorted(t for x, t in mine if x == v)
            d = sorted(b - a for a, b in zip(ts, ts[1:]) if b - a > 3600)
            gaps[v] = d[len(d) // 2] if d else None
        out_jobs.append({"id": j.get("id") or "", "name": j.get("comment") or j.get("id") or "Backup job",
                         "enabled": j.get("enabled", 1) not in (0, "0", False), "schedule": j.get("schedule") or j.get("starttime") or "",
                         "storage": j.get("storage") or "", "next": j.get("next-run"), "all": j.get("all") in (1, "1", True),
                         "guests": [{"vmid": v, "name": names.get(v, f"VM {v}"), "last": newest.get(v), "every": gaps.get(v)} for v in vmids],
                         "runs": sorted(run_list, key=lambda r: r["start"])})
    unprotected = [{"vmid": str(g["vmid"]), "name": g["name"]} for g in guests if str(g["vmid"]) not in covered and not g.get("template")]
    out = {"jobs": out_jobs, "unprotected": unprotected}
    with _lock:
        _bk[s["id"]] = (now, out)
    return out


def _node_of(url, nodes, node_ips):
    """Which node an address is: by IP address (from the cluster) or name."""
    h = (urllib.parse.urlparse(url).hostname or "").lower()
    for n in nodes:
        nm = n["name"].lower()
        if h == str(node_ips.get(n["name"]) or "").lower() or h == nm or h.split(".")[0] == nm:
            return n["name"]
    return ""


def _check_addresses(s, cl, nodes, node_ips):
    """Each of its addresses: does it answer? So a wrong one under Other nodes shows up before it's needed.
    One whose node is offline isn't tried (it's down: that's said once, as the node)."""
    if len(cl.urls) < 2:
        return []
    online = {n["name"] for n in nodes if n["online"]}

    def one(u):
        node = _node_of(u, nodes, node_ips)
        row = {"url": u, "node": node, "using": u == cl.url}
        if u == cl.url:
            return dict(row, ok=True)
        if node and node not in online:
            return dict(row, ok=None, error="its node is offline")
        try:
            c = Client(dict(s, url=u, alt_urls=[], id=""))
            c.get("/version", timeout=6)
            return dict(row, ok=True)
        except PVEError as e:
            return dict(row, ok=False, error=str(e))
    with ThreadPoolExecutor(max_workers=4) as ex:
        rows = list(ex.map(one, cl.urls))
    if s.get("id") and cl.url != s["url"] and any(r["url"] == s["url"] and r["ok"] for r in rows):
        _good.pop(s["id"], None)            # the node entered first answers again: back to it from the next check
    return rows


def discover(body):
    """The other nodes' addresses, from the cluster itself, for Other nodes. body: a saved connection's id, or
    an unsaved one's fields (as for test)."""
    sid = str(body.get("id") or "")
    old = next((x for x in load_conf() if x["id"] == sid), None) if sid else {}
    if old is None:
        raise ValueError("That connection isn't in the list any more")
    s = clean(body, old)
    cl = Client(dict(s, id=""))
    cst = cl.get("/cluster/status") or []
    port = urllib.parse.urlparse(s["url"]).port or 8006
    me = (urllib.parse.urlparse(s["url"]).hostname or "").lower()
    found = []
    for x in cst:
        if isinstance(x, dict) and x.get("type") == "node" and x.get("ip"):
            u = f"https://{x['ip']}:{port}"
            if str(x["ip"]).lower() != me and str(x.get("name") or "").lower() not in (me, me.split(".")[0]) and not x.get("local"):
                found.append({"url": u, "node": x.get("name") or "", "online": bool(x.get("online"))})
    if not any(isinstance(x, dict) and x.get("type") == "cluster" for x in cst):
        raise ValueError("That's a standalone node, not a cluster: there are no other nodes to add")
    return {"found": sorted(found, key=lambda f: f["node"])}


def test(s):
    d = gather(s)
    return {"version": d["version"], "cluster": d["cluster"], "nodes": len(d["nodes"]),
            "guests": len(d["guests"]), "node_names": [n["name"] for n in d["nodes"]], "access": d.get("access")}


def name_of(s, d=None):
    d = d or {}
    return s.get("label") or d.get("cluster") or (d.get("nodes") or [{}])[0].get("name") or urllib.parse.urlparse(s["url"]).hostname


# ---------------------------------------------------------------- 24-hour history (Proxmox's own RRD readings)
def _load_hist():
    """From the shared history database (history.py, source "pve"); the JSON file 0.77 kept is imported once."""
    global _hist_loaded
    if _hist_loaded:
        return
    _hist_loaded = True
    import history
    _hist["series"] = history.get_series("pve")
    _hist["fetched"] = history.fetched("pve")


def _save_hist():
    import history
    try:
        history.put_series("pve", _hist["series"], _hist.get("fetched"))
    except Exception:
        pass


def _rrd(rows, node):
    """RRD rows -> {cpu: [(ts, %)], mem: [(ts, %)], net: [(ts, Mbit/s)]}, at each row's own time."""
    out = {"cpu": [], "mem": [], "net": []}
    for r in rows or []:
        if not isinstance(r, dict) or not r.get("time"):
            continue
        ts = int(r["time"])
        if _n(r.get("cpu")) is not None:
            out["cpu"].append((ts, round(100 * float(r["cpu"]), 2)))
        used, tot = (r.get("memused"), r.get("memtotal")) if node else (r.get("mem"), r.get("maxmem"))
        if _pct(used, tot) is not None:
            out["mem"].append((ts, _pct(used, tot)))
        if _n(r.get("netin")) is not None or _n(r.get("netout")) is not None:
            out["net"].append((ts, round(((_n(r.get("netin")) or 0) + (_n(r.get("netout")) or 0)) * 8 / 1e6, 3)))
    return out


def _slots(pts):
    """Readings -> 5-minute points, averaged. A coarser reading (Proxmox's day view: one per 30 minutes or so)
    covers every slot back to the reading before it."""
    acc, prev = {}, None
    for ts, v in sorted(pts):
        start = prev + 1 if prev is not None and HSTEP < ts - prev <= 4 * 3600 else ts
        for t in range(start // HSTEP * HSTEP, ts // HSTEP * HSTEP + 1, HSTEP):
            acc.setdefault(t, []).append(v)
        prev = ts
    return {t: round(sum(v) / len(v), 3) for t, v in acc.items()}


def read_history(s, d):
    """Every 5 minutes: each online node's and its guests' readings from Proxmox (the last hour; the last day
    for anything without recent points), merged into the 24 hours kept for the graphs."""
    sid, now = s["id"], time.time()
    if now - _hist_at.get(sid, 0) < HSTEP - 10:
        return
    _hist_at[sid] = now
    with _lock:
        _load_hist()
    cl = Client(s)
    online = {n["name"] for n in d.get("nodes") or [] if n.get("online")}
    want = [(f"{sid}:n:{n}", f"/nodes/{urllib.parse.quote(n)}/rrddata", True) for n in online]
    want += [(f"{sid}:{g['vmid']}", f"/nodes/{urllib.parse.quote(g['node'])}/{g['type']}/{g['vmid']}/rrddata", False)
             for g in d.get("guests") or [] if g["node"] in online]
    ser = _hist["series"]

    def one(item):
        key, path, node = item
        last = max((p[0] for p in (ser.get(key) or {}).get("cpu") or []), default=0)
        tf = "hour" if now - last < 3000 else "day"
        try:
            return key, _rrd(cl.get(path + "?" + urllib.parse.urlencode({"timeframe": tf, "cf": "AVERAGE"}), timeout=10), node)
        except PVEError:
            return key, None
    with ThreadPoolExecutor(max_workers=4) as ex:
        got = list(ex.map(one, want))
    cut = int(now) - 86400 - HSTEP
    with _lock:
        for key, r in got:
            if not r:
                continue
            cur = ser.setdefault(key, {})
            for m, pts in r.items():
                old = {p[0]: p[1] for p in cur.get(m) or [] if p[0] >= cut}
                old.update({t: v for t, v in _slots(pts).items() if t >= cut and t <= now})
                cur[m] = sorted([t, v] for t, v in old.items())
        for key in [k for k in ser if k.split(":")[0] not in {x["id"] for x in load_conf()}
                    or not any(p[0] >= cut for m in ser[k].values() for p in m)]:
            ser.pop(key)
        _hist["fetched"] = int(now)
        _save_hist()


def history(since):
    """For /api/history: "pve:<connection>:n:<node>" and "pve:<connection>:<vmid>" -> {cpu, mem, net: [[ts, v]]}."""
    with _lock:
        _load_hist()
        return {"pve:" + k: {m: [p for p in pts if p[0] >= since] for m, pts in v.items()} for k, v in _hist["series"].items()}


def history_stamp():
    return _hist.get("fetched") or 0


# ---------------------------------------------------------------- polling
def _read_one(s):
    try:
        d = gather(s)
    except PVEError as e:
        d = {"ok": False, "error": str(e)}
    except Exception as e:
        d = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    with _lock:
        old = _now.get(s["id"])
        if not d.get("ok") and old and old["data"].get("ok") and time.time() - old["at"] < 600:
            old["data"]["stale"] = d["error"]           # keep the last good reading for a while
            return
        _now[s["id"]] = {"at": time.time(), "data": d}
    if d.get("ok"):
        try:
            read_history(s, d)
        except Exception:
            pass


def poll_once():
    servers = load_conf()
    threads = [threading.Thread(target=_read_one, args=(s,), daemon=True) for s in servers]
    for t in threads:
        t.start()
    for t in threads:
        t.join(120)
    ids = {s["id"] for s in servers}
    with _lock:
        for k in [k for k in _now if k not in ids]:
            _now.pop(k)
        for cache in (_ips, _onboot, _snaps):
            for k in [k for k in cache if k[0] not in ids or time.time() - cache[k][0] > 3600]:
                cache.pop(k)


def poke():
    _wake.set()


def start():
    global _started
    with _lock:
        if _started:
            return
        _started = True

    def loop():
        while True:
            try:
                if load_conf():
                    poll_once()
            except Exception:
                pass
            _wake.wait(schedule.get("proxmox") * 60)
            _wake.clear()
    threading.Thread(target=loop, daemon=True, name="proxmox").start()


def state():
    """Every connection, as the page and the alerts see it. A cluster reached through two connections is
    shown once (by the first one that answers)."""
    out, seen = [], set()
    for s in load_conf():
        with _lock:
            cur = _now.get(s["id"])
            d = json.loads(json.dumps(cur["data"])) if cur else {"ok": None}
            d["checked"] = int(cur["at"]) if cur else None
        d.update(id=s["id"], label=s.get("label", ""), url=s["url"], name=name_of(s, d))
        me = self_ips()
        with _lock:
            for g in d.get("guests") or []:
                b, e = _busy.get((s["id"], g["vmid"])), _errors.get((s["id"], g["vmid"]))
                if b:
                    g["busy"] = b
                if e and time.time() - e["at"] < 3600:
                    g["error"] = e
                if me and set(g.get("ips") or []) & me:
                    g["self"] = True                    # the dashboard runs in this guest
        if d.get("ok"):
            key = ("c", d["cluster"]) if d.get("cluster") else ("n", tuple(n["name"] for n in d.get("nodes") or []))
            if key in seen:
                d["duplicate"] = True
            seen.add(key)
        out.append(d)
    return {"servers": out, "snapshot_days": snapshot_days()}


# ---------------------------------------------------------------- power and snapshots
_self_ips = (0, set())


def self_ips():
    """This machine's own IPv4 addresses (to tell which guest the dashboard runs in), asked every 10 minutes."""
    global _self_ips
    if time.time() - _self_ips[0] < 600:
        return _self_ips[1]
    ips = set()
    try:
        import subprocess
        out = subprocess.run(["hostname", "-I"], capture_output=True, text=True, timeout=5).stdout
        ips = {x for x in out.split() if re.match(r"^\d+\.\d+\.\d+\.\d+$", x) and not x.startswith("127.")}
    except (OSError, ValueError):
        pass
    _self_ips = (time.time(), ips)
    return ips


def _find(sid, vmid):
    """The connection and the guest, as last read. Raises ValueError."""
    srv = next((x for x in load_conf() if x["id"] == sid), None)
    if not srv:
        raise ValueError("That Proxmox connection isn't in the list any more")
    with _lock:
        d = (_now.get(sid) or {}).get("data") or {}
    try:
        vmid = int(vmid)
    except (TypeError, ValueError):
        raise ValueError("Unknown VM or container") from None
    g = next((x for x in d.get("guests") or [] if x["vmid"] == vmid), None)
    if not g:
        raise ValueError("That VM or container isn't in Proxmox any more")
    return srv, dict(g, self=bool(set(g.get("ips") or []) & self_ips()))


def blocked(g, action):
    if action in ("shutdown", "stop") and g.get("self"):
        return "The dashboard runs in this guest, so nothing here could start it again. Use Proxmox."
    return ""


def _follow(srv, node, upid, key, what, name, wait):
    """Wait for a Proxmox task (up to `wait` seconds here, the rest in the background). Returns True if it
    finished OK, False if it failed (the error is kept for the page), None if it's still running."""
    cl = Client(srv)
    path = f"/nodes/{urllib.parse.quote(node)}/tasks/{urllib.parse.quote(str(upid), safe='')}/status"

    def check():
        try:
            st = cl.get(path, timeout=8) or {}
        except PVEError:
            return None
        if st.get("status") != "stopped":
            return None
        ok = str(st.get("exitstatus") or "") == "OK" or str(st.get("exitstatus") or "").startswith("WARNINGS")
        with _lock:
            _busy.pop(key, None)
            if not ok:
                _errors[key] = {"action": what, "name": name, "error": str(st.get("exitstatus") or "failed"), "at": time.time()}
        return ok

    end = time.time() + wait
    while time.time() < end:
        r = check()
        if r is not None:
            return r
        time.sleep(1.5)

    def later():
        for _ in range(240):                          # up to about 20 minutes
            if check() is not None:
                break
            time.sleep(5)
        with _lock:
            _busy.pop(key, None)
            _snaps.pop((srv["id"], node, key[1]), None)
        poke()
    threading.Thread(target=later, daemon=True).start()
    return None


def power(sid, vmid, action):
    """Start, shut down, reboot or stop a guest. Returns {"message", "pending"}. Raises ValueError / PVEError."""
    if action not in ACTIONS:
        raise ValueError("Unknown power action")
    srv, g = _find(sid, vmid)
    why = blocked(g, action)
    if why:
        raise ValueError(why)
    try:                                              # as Proxmox has it now (the last reading can be a minute old)
        cur = Client(srv).get(f"/nodes/{urllib.parse.quote(g['node'])}/{g['type']}/{g['vmid']}/status/current", timeout=8) or {}
        g["status"] = cur.get("status") or g["status"]
    except PVEError:
        pass
    on = g["status"] == "running"
    if action == "start" and on:
        raise ValueError(f"{g['name']} is already running")
    if action != "start" and not on:
        raise ValueError(f"{g['name']} isn't running")
    key = (sid, g["vmid"])
    with _lock:
        if key in _busy:
            raise ValueError(f"{g['name']}: {_busy[key]['action']} is still running")
        _busy[key] = {"action": action, "name": "", "at": time.time()}
        _errors.pop(key, None)
    try:
        upid = Client(srv).post(f"/nodes/{urllib.parse.quote(g['node'])}/{g['type']}/{g['vmid']}/status/{action}")
    except Exception:
        with _lock:
            _busy.pop(key, None)
        raise
    ok = _follow(srv, g["node"], upid, key, action, "", 25 if action != "shutdown" else 5)
    threading.Timer(2, poke).start()
    if ok is False:
        with _lock:
            err = (_errors.get(key) or {}).get("error") or "failed"
        raise PVEError(f"{ACTIONS[action]}: {err}")
    msg = {"start": f"{g['name']} is starting", "shutdown": f"{g['name']} is shutting down",
           "reboot": f"{g['name']} is restarting", "stop": f"{g['name']} stopped"}[action]
    return {"message": msg + ("" if ok else " (Proxmox is still working on it)"), "pending": ok is None, "name": g["name"]}


def snapshot(sid, vmid, action, name="", note="", ram=False):
    """Take, delete or roll back a snapshot. Returns {"message", "pending"}. Raises ValueError / PVEError."""
    if action not in ("take", "delete", "rollback"):
        raise ValueError("Unknown snapshot action")
    srv, g = _find(sid, vmid)
    name = str(name or "").strip()
    if not SNAP_RE.match(name):
        raise ValueError("Snapshot names start with a letter and use only letters, digits, - and _ (up to 40)")
    have = {x["name"] for x in g.get("snapshots") or []}
    if action == "take" and name in have:
        raise ValueError(f"{g['name']} already has a snapshot called {name}")
    if action != "take" and name not in have:
        raise ValueError(f"{g['name']} has no snapshot called {name}")
    if action == "rollback" and g.get("self"):
        raise ValueError("The dashboard runs in this guest: roll it back from Proxmox")
    note = " ".join(str(note or "").split())[:200]
    key = (sid, g["vmid"])
    with _lock:
        if key in _busy:
            raise ValueError(f"{g['name']}: {_busy[key]['action']} is still running")
        _busy[key] = {"action": action, "name": name, "at": time.time()}
        _errors.pop(key, None)
    base = f"/nodes/{urllib.parse.quote(g['node'])}/{g['type']}/{g['vmid']}/snapshot"
    cl = Client(srv)
    try:
        if action == "take":
            data = {"snapname": name, **({"description": note} if note else {})}
            if ram and g["type"] == "qemu" and g["status"] == "running":
                data["vmstate"] = "1"
            upid = cl.post(base, data)
        elif action == "delete":
            upid = cl.delete(f"{base}/{urllib.parse.quote(name)}")
        else:
            upid = cl.post(f"{base}/{urllib.parse.quote(name)}/rollback")
    except Exception:
        with _lock:
            _busy.pop(key, None)
        raise
    ok = _follow(srv, g["node"], upid, key, action, name, 25)
    with _lock:
        _snaps.pop((sid, g["node"], g["vmid"]), None)
    threading.Timer(1, poke).start()
    if ok is False:
        with _lock:
            err = (_errors.get(key) or {}).get("error") or "failed"
        raise PVEError(f"Snapshot: {err}")
    verb = {"take": "Took", "delete": "Deleted", "rollback": "Rolled back to"}[action]
    if ok is None:
        return {"message": f"{'Taking' if action == 'take' else 'Deleting' if action == 'delete' else 'Rolling back to'} {name} on {g['name']}: Proxmox is still working on it", "pending": True, "name": g["name"]}
    return {"message": f"{verb} snapshot {name}" + (" of " if action != "rollback" else " on ") + g["name"], "pending": False, "name": g["name"]}


# ---------------------------------------------------------------- the shutdown plan (powerplan.py)
def plan_options():
    """Guests and nodes for the plan editor: ids are "<connection>:<vmid>" and "<connection>:<node>"."""
    guests, nodes = [], []
    for d in state()["servers"]:
        if not d.get("ok") or d.get("duplicate"):
            continue
        where = d.get("cluster") or d["name"]
        for g in d.get("guests") or []:
            guests.append({"id": f"{d['id']}:{g['vmid']}", "name": g["name"], "node": g["node"], "status": g["status"],
                           "type": g["type"], "self": bool(g.get("self")), "sub": f"{'CT' if g['type'] == 'lxc' else 'VM'} {g['vmid']} · {g['node']}"})
        for n in d.get("nodes") or []:
            nodes.append({"id": f"{d['id']}:{n['name']}", "name": n["name"], "online": n.get("online"), "sub": where,
                          "via": n["name"] == d.get("via_node"), "self": any(g.get("self") and g["node"] == n["name"] for g in d.get("guests") or [])})
    return {"guests": sorted(guests, key=lambda x: x["name"].lower()), "nodes": sorted(nodes, key=lambda x: x["name"].lower())}


def self_node():
    """("<connection>:<node>") of the node the dashboard's own guest is on, or ""."""
    for d in state()["servers"]:
        for g in d.get("guests") or []:
            if g.get("self"):
                return f"{d['id']}:{g['node']}"
    return ""


def _split(mid):
    sid, _, rest = str(mid).partition(":")
    srv = next((x for x in load_conf() if x["id"] == sid), None)
    if not srv:
        raise PVEError("its Proxmox connection isn't in Settings → Integrations → Proxmox any more")
    return srv, rest


def _privs(cl, path):
    try:
        got = cl.get("/access/permissions?" + urllib.parse.urlencode({"path": path}), timeout=8) or {}
        return set((got.get(path) or {}).keys())
    except PVEError:
        return None                                  # can't tell


def plan_guest_stop(m, mode, wait_min, dry, log=None):
    """A Proxmox guest in a plan step. mode: guest_off (shut down, then stop after wait_min), guest (shut down
    only), off (stop at once). Returns the result line, as the other plan steps do."""
    try:
        srv, vmid = _split(m["id"])
        cl = Client(srv)
        res = cl.get("/cluster/resources?type=vm", timeout=10) or []
        g = next((x for x in res if x.get("type") in ("qemu", "lxc") and str(x.get("vmid")) == vmid), None)
        if not g:
            return "failed: not in Proxmox any more"
        node, kind = g.get("node"), g.get("type")
        base = f"/nodes/{urllib.parse.quote(node)}/{kind}/{vmid}"
        if any(x.get("self") for d in state()["servers"] for x in d.get("guests") or [] if d["id"] == srv["id"] and str(x["vmid"]) == vmid):
            return "failed: the dashboard runs in it (take it out of the plan)"
        status = (cl.get(base + "/status/current", timeout=8) or {}).get("status") or g.get("status")
        if status != "running":
            return "already off" if not dry else "off already (nothing to do)"
        if dry:
            p = _privs(cl, f"/vms/{vmid}")
            if p is not None and "VM.PowerMgmt" not in p:
                return "failed: the API token lacks VM.PowerMgmt"
            return {"off": "would power off", "guest": "would shut down", "guest_off": f"would shut down (power off after {wait_min} min)"}.get(mode, "would shut down")
        if mode == "off":
            cl.post(base + "/status/stop")
            what = "powered off"
        else:
            cl.post(base + "/status/shutdown", {"timeout": str(max(60, int(wait_min) * 60))})
            what = "shut down"
        end = time.time() + (60 if mode == "off" else int(wait_min) * 60 + 30)
        while time.time() < end:
            time.sleep(5)
            if (cl.get(base + "/status/current", timeout=8) or {}).get("status") == "stopped":
                return what
        if mode == "guest_off":
            if log:
                log(f"{m['name']}: didn't shut down in {wait_min} min, powering it off")
            cl.post(base + "/status/stop")
            for _ in range(12):
                time.sleep(5)
                if (cl.get(base + "/status/current", timeout=8) or {}).get("status") == "stopped":
                    return f"powered off after {wait_min} min"
            return "failed: still running after being powered off"
        return f"left running: didn't shut down in {wait_min} min" if mode == "guest" else "failed: still running"
    except PVEError as e:
        return f"failed: {e}"


def plan_node_stop(m, dry):
    """A Proxmox node in a plan step: shut down (Proxmox stops its guests first, in their shutdown order)."""
    try:
        srv, node = _split(m["id"])
        cl = Client(srv)
        res = cl.get("/cluster/resources?type=node", timeout=10) or []
        n = next((x for x in res if x.get("type") == "node" and x.get("node") == node), None)
        if not n:
            return "failed: not in Proxmox any more"
        if n.get("status") != "online":
            return "already off" if not dry else "off already (nothing to do)"
        if dry:
            p = _privs(cl, f"/nodes/{node}")
            if p is not None and "Sys.PowerMgmt" not in p:
                return "failed: the API token lacks Sys.PowerMgmt"
            on = [x for x in cl.get("/cluster/resources?type=vm", timeout=10) or [] if x.get("type") in ("qemu", "lxc") and x.get("node") == node and x.get("status") == "running"]
            return "would shut down" + (f" (Proxmox stops its {len(on)} running guest{'s' if len(on) != 1 else ''} first)" if on else "")
        cl.post(f"/nodes/{urllib.parse.quote(node)}/status", {"command": "shutdown"})
        return "shutting down"
    except PVEError as e:
        return f"failed: {e}"
