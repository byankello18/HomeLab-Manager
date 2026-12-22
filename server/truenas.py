"""TrueNAS servers on the Servers tab: pools, disks, alerts, backup tasks and shares. Read-only.

TrueNAS 25.04 and later speak JSON-RPC 2.0 over a WebSocket (wss://<host>/api/current); its REST API is
deprecated and gone in 26, so this talks WebSocket, with a small client of its own (the standard library
has none). Only query-style methods are ever called. Always over TLS (wss): an API key never goes over
plain HTTP.

Settings live in truenas.json (mode 600): a list of servers, each
  {"id": "nas1", "label": "", "host": "nas.example.lan", "port": 443, "username": "...",
   "api_key": "...", "verify": false, "often_off": false}
often_off: a server that's off most of the time (one that wakes up for backups, say). While it doesn't
answer it shows as Off with its last reading (kept in truenas-seen.json, so a restart doesn't lose it),
and it raises no alerts; when it's on, everything is read and alerted on as usual.
A background thread reads every server every 2 minutes, or as set in Settings → Servers → Check intervals (and at once after Recheck or a settings change);
the page gets the last answer from memory."""
import base64, json, os, re, secrets, socket, ssl, struct, tempfile, threading, time
import tlsctx

import schedule
from datetime import datetime, timezone

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
CONF_FILE = os.path.join(STATE_DIR, "truenas.json")
SEEN_FILE = os.path.join(STATE_DIR, "truenas-seen.json")      # the last good reading of each often-off server
MAX_SERVERS = 8
HOST_RE = re.compile(r"^[A-Za-z0-9.\-]{1,253}$|^\[[0-9A-Fa-f:]+\]$")

_lock = threading.Lock()
_now = {}               # id -> {"at": epoch, "data": {...}}
_wake = threading.Event()
_started = False


class TrueNASError(Exception):
    pass


# ---------------------------------------------------------------- settings
def load_conf():
    try:
        with open(CONF_FILE) as f:
            c = json.load(f)
        servers = c.get("servers") if isinstance(c, dict) else None
        return [s for s in servers or [] if isinstance(s, dict) and s.get("id") and s.get("host")]
    except (OSError, ValueError):
        return []


def _write(servers):
    os.makedirs(STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".truenas-")
    with os.fdopen(fd, "w") as f:
        json.dump({"servers": servers}, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONF_FILE)


def public(s):
    return {"id": s["id"], "label": s.get("label", ""), "host": s["host"], "port": s.get("port", 443),
            "username": s.get("username", ""), "has_key": bool(s.get("api_key")), "verify": bool(s.get("verify")),
            "often_off": bool(s.get("often_off")), "shutdown_user": s.get("shutdown_user", ""), "has_shutdown_key": bool(s.get("shutdown_key"))}


def public_conf():
    return {"servers": [public(s) for s in load_conf()], "max": MAX_SERVERS}


def clean(body, old):
    """One server's settings from the form; `old` is the saved one being edited (or {})."""
    host = str(body.get("host") or "").strip()
    host = re.sub(r"^(https?|wss?)://", "", host, flags=re.I).rstrip("/")
    host = host.split("/", 1)[0]
    port = 443
    m = re.match(r"^(.+?):(\d{1,5})$", host)
    if m and not host.startswith("["):
        host, port = m.group(1), int(m.group(2))
    if not host or not HOST_RE.match(host):
        raise ValueError("Enter the TrueNAS address, like nas.example.lan or 192.168.1.50")
    if not 1 <= port <= 65535:
        raise ValueError("The port should be 1 to 65535")
    label = " ".join(str(body.get("label") or "").split())
    if len(label) > 60:
        raise ValueError("Keep the display name under 60 characters")
    user = str(body.get("username") or "").strip()
    if len(user) > 64 or not re.match(r"^[A-Za-z0-9._\-]*$", user):
        raise ValueError("That username can't be used")
    # a saved secret only goes back to the server it was saved for: a changed address needs it typed in again
    same = (host.lower(), port) == (str(old.get("host") or "").lower(), old.get("port"))
    key = str(body.get("api_key") or "").strip() or (old.get("api_key", "") if same else "")
    if not key and old.get("api_key"):
        raise ValueError("Paste the API key again: the address changed")
    if not key:
        raise ValueError("Paste an API key (in TrueNAS: the user menu, top right → My API Keys)")
    if len(key) > 200 or not re.match(r"^[\x21-\x7e]+$", key):
        raise ValueError("That API key doesn't look right")
    # the shutdown plan's key (optional): a full admin's, used only to shut the server down
    suser = str(body.get("shutdown_user") or "").strip()
    if len(suser) > 64 or not re.match(r"^[A-Za-z0-9._\-]*$", suser):
        raise ValueError("That shutdown username can't be used")
    if body.get("shutdown_clear") is True:
        skey, suser = "", ""
    else:
        skey = str(body.get("shutdown_key") or "").strip() or (old.get("shutdown_key", "") if same else "")
    if skey and (len(skey) > 200 or not re.match(r"^[\x21-\x7e]+$", skey)):
        raise ValueError("That shutdown API key doesn't look right")
    if suser and not skey:
        raise ValueError("Paste the shutdown API key too" + (" (the address changed)" if old.get("shutdown_key") else ""))
    return {"id": old.get("id") or "", "label": label, "host": host, "port": port, "username": user,
            "api_key": key, "verify": body.get("verify") is True, "often_off": body.get("often_off") is True,
            "shutdown_user": suser, "shutdown_key": skey}


def save_server(body):
    """Add (no id) or change (id) a server. Tests it first; returns (server, test result)."""
    servers = load_conf()
    sid = str(body.get("id") or "")
    old = next((s for s in servers if s["id"] == sid), None) if sid else {}
    if old is None:
        raise ValueError("That TrueNAS server isn't in the list any more")
    if not sid and len(servers) >= MAX_SERVERS:
        raise ValueError(f"That's as many TrueNAS servers as the list holds ({MAX_SERVERS})")
    s = clean(body, old)
    if any(x["host"].lower() == s["host"].lower() and x.get("port", 443) == s["port"] and x["id"] != sid for x in servers):
        raise ValueError(f"{s['host']} is already in the list")
    try:
        r = test(s)
    except Exception as e:
        if not s["often_off"]:
            raise
        r = {"offline": str(e)}          # often off: save it anyway, it's read whenever it's on
    if s.get("shutdown_key") and "offline" not in r:
        ok, txt = can_shutdown(s)
        if ok is False:
            raise ValueError(f"Shutdown key: {txt}")
        r["shutdown"] = txt
    if not sid:
        n = 1
        while any(x["id"] == f"nas{n}" for x in servers):
            n += 1
        s["id"] = f"nas{n}"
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
        raise ValueError("That TrueNAS server isn't in the list any more")
    _write([s for s in servers if s["id"] != sid])
    with _lock:
        _now.pop(sid, None)


# ---------------------------------------------------------------- WebSocket + JSON-RPC
class _WS:
    """Just enough of a WebSocket client for JSON-RPC: text frames, ping/pong, close."""

    def __init__(self, host, port, verify, timeout=15):
        self.host = host.strip("[]")
        try:
            raw = socket.create_connection((self.host, port), timeout=timeout)
        except socket.timeout:
            raise TrueNASError(f"{host} didn't answer on port {port}")
        except OSError as e:
            raise TrueNASError(f"Couldn't reach {host}: {e.strerror or e}")
        ctx = tlsctx.for_(verify)
        try:
            self.s = ctx.wrap_socket(raw, server_hostname=self.host)
        except ssl.SSLCertVerificationError as e:
            raw.close()
            raise TrueNASError(f"TrueNAS's certificate isn't trusted ({e.verify_message or e}). "
                               "Untick “Check the certificate”, or give TrueNAS a certificate this server trusts.")
        except (ssl.SSLError, OSError) as e:
            raw.close()
            raise TrueNASError(f"Couldn't start HTTPS with {host}:{port} ({e}). Is that TrueNAS's web port?")
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        hosthdr = host if port == 443 else f"{host}:{port}"
        self.s.sendall((f"GET /api/current HTTP/1.1\r\nHost: {hosthdr}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\nUser-Agent: homelabmgr\r\n\r\n").encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.s.recv(4096)
            if not chunk:
                raise TrueNASError("TrueNAS closed the connection before answering")
            head += chunk
            if len(head) > 65536:
                raise TrueNASError("TrueNAS sent an unexpected answer")
        head, self.buf = head.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n", 1)[0].decode("latin-1")
        if " 101 " not in status + " ":
            code = status.split(" ")[1] if len(status.split(" ")) > 1 else "?"
            if code == "404":
                raise TrueNASError("That server has no /api/current. TrueNAS 25.04 or later is needed (older versions aren't supported)")
            raise TrueNASError(f"TrueNAS answered HTTP {code} instead of opening the API connection")

    def _read(self, n):
        while len(self.buf) < n:
            try:
                chunk = self.s.recv(65536)
            except socket.timeout:
                raise TrueNASError("TrueNAS stopped answering")
            if not chunk:
                raise TrueNASError("TrueNAS closed the connection")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def send(self, data, op=1):
        payload = data.encode() if isinstance(data, str) else data
        n = len(payload)
        head = bytes([0x80 | op])
        if n < 126:
            head += bytes([0x80 | n])
        elif n < 65536:
            head += bytes([0x80 | 126]) + struct.pack(">H", n)
        else:
            head += bytes([0x80 | 127]) + struct.pack(">Q", n)
        mask = secrets.token_bytes(4)
        self.s.sendall(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def recv(self, limit=64 << 20):
        msg, total = [], 0
        while True:
            b1, b2 = self._read(2)
            fin, op, n = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if b2 & 0x80 else None
            total += n
            if total > limit:
                raise TrueNASError("TrueNAS sent too much")
            data = self._read(n)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
            if op == 8:
                raise TrueNASError("TrueNAS closed the connection")
            if op == 9:
                self.send(data, 10)
                continue
            if op == 10:
                continue
            msg.append(data)
            if fin:
                return b"".join(msg).decode("utf-8", "replace")

    def close(self):
        try:
            self.send(b"\x03\xe8", 8)
        except OSError:
            pass
        try:
            self.s.close()
        except OSError:
            pass


class Client:
    def __init__(self, server):
        self.ws = _WS(server["host"], server.get("port", 443), server.get("verify", False))
        self.n = 0
        try:
            self._login(server)
        except Exception:
            self.ws.close()
            raise

    def call(self, method, *params):
        self.n += 1
        mid = self.n
        self.ws.send(json.dumps({"jsonrpc": "2.0", "id": mid, "method": method, "params": list(params)}))
        for _ in range(500):
            m = json.loads(self.ws.recv())
            if m.get("id") != mid:
                continue            # an event or notification
            if m.get("error"):
                e = m["error"]
                if not isinstance(e, dict):
                    raise TrueNASError(str(e))
                d = e.get("data") if isinstance(e.get("data"), dict) else {}
                raise TrueNASError(str(d.get("reason") or e.get("message") or "TrueNAS refused the request").strip()[:300])
            return m.get("result")
        raise TrueNASError("TrueNAS didn't answer")

    def _login(self, s):
        if s.get("username"):
            try:
                r = self.call("auth.login_ex", {"mechanism": "API_KEY_PLAIN", "username": s["username"], "api_key": s["api_key"]})
            except TrueNASError as e:
                if "login_ex" in str(e) or "not found" in str(e).lower():
                    r = None
                else:
                    raise
            if r is not None:
                rt = (r or {}).get("response_type")
                if rt == "SUCCESS":
                    return
                if rt == "EXPIRED":
                    raise TrueNASError("TrueNAS says that API key has expired")
                raise TrueNASError("TrueNAS refused the username and API key")
        ok = self.call("auth.login_with_api_key", s["api_key"])
        if ok is not True:
            raise TrueNASError("TrueNAS refused the API key" + ("" if s.get("username") else " (adding the username it belongs to can help)"))

    def close(self):
        self.ws.close()


# ---------------------------------------------------------------- reading a server
def _ts(v):
    """TrueNAS dates come as {"$date": ms}, an ISO string or epoch seconds."""
    if isinstance(v, dict) and "$date" in v:
        try:
            return int(v["$date"]) // 1000
        except (TypeError, ValueError):
            return None
    if isinstance(v, (int, float)):
        return int(v / 1000 if v > 1e11 else v)
    if isinstance(v, str) and v:
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
        return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp())
    return None


def _num(v):
    if isinstance(v, dict):
        v = v.get("parsed", v.get("rawvalue", v.get("value")))
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _disks_of(vdev, out):
    if not isinstance(vdev, dict):
        return
    if vdev.get("type") == "DISK" and vdev.get("disk"):
        st = vdev.get("stats") or {}
        out.append({"name": vdev["disk"], "status": vdev.get("status", ""),
                    "errors": sum(int(st.get(k) or 0) for k in ("read_errors", "write_errors", "checksum_errors"))})
    for c in vdev.get("children") or []:
        _disks_of(c, out)


def _layout(topo):
    data = (topo or {}).get("data") or []
    if not data:
        return ""
    kinds = sorted({str(v.get("type") or "").upper() for v in data})
    kind = {"RAIDZ1": "RAIDZ1", "RAIDZ2": "RAIDZ2", "RAIDZ3": "RAIDZ3", "MIRROR": "Mirror", "DISK": "Stripe",
            "DRAID1": "dRAID1", "DRAID2": "dRAID2", "DRAID3": "dRAID3"}
    names = [kind.get(k, k.title()) for k in kinds]
    return (f"{len(data)} × " if len(data) > 1 and names[0] != "Stripe" else "") + " + ".join(names)


def _task_state(st):
    st = st if isinstance(st, dict) else {}
    s = str(st.get("state") or "").upper()
    return {"state": "ok" if s in ("FINISHED", "SUCCESS") else "running" if s in ("RUNNING", "WAITING", "PENDING")
            else "bad" if s in ("ERROR", "FAILED", "ABORTED") else "none",
            "at": _ts(st.get("datetime") or st.get("time_finished") or st.get("time_started")),
            "error": str(st.get("error") or "")[:300]}


def _keep(t):
    try:
        n = int(t.get("lifetime_value"))
    except (TypeError, ValueError):
        return ""
    unit = str(t.get("lifetime_unit") or "").lower()
    return f"kept {n} {unit}{'' if n == 1 else 's'}" if unit else ""


def gather(server):
    c = Client(server)
    out = {"ok": True, "skipped": []}
    try:
        def q(method, *params, default=None):
            try:
                return c.call(method, *params)
            except TrueNASError as e:
                out["skipped"].append(f"{method}: {e}")
                return default

        si = q("system.info", default={}) or {}
        out["system"] = {"hostname": si.get("hostname", ""), "version": si.get("version", ""),
                         "uptime": int(_num(si.get("uptime_seconds")) or 0), "model": si.get("system_product") or si.get("model") or "",
                         "memory": int(_num(si.get("physmem")) or 0)}

        temps = q("disk.temperatures", [], default={}) or {}
        temps = {k: (_num(v.get("temperature")) if isinstance(v, dict) else _num(v)) for k, v in temps.items()} if isinstance(temps, dict) else {}
        disks = {}
        for d in q("disk.query", [], {"select": ["name", "model", "serial", "size", "type", "rotationrate"]}, default=[]) or []:
            # an eMMC's boot areas (mmcblk0boot0/1, rpmb: a few MB each) aren't disks of their own
            if isinstance(d, dict) and d.get("name") and not re.match(r"^mmcblk\d+(boot\d+|rpmb)$", d["name"]):
                disks[d["name"]] = {"name": d["name"], "model": d.get("model") or "", "serial": d.get("serial") or "",
                                    "size": int(_num(d.get("size")) or 0), "kind": "NVMe" if d["name"].startswith("nvme") else "HDD" if d.get("type") == "HDD" else "SSD",
                                    "temp": temps.get(d["name"]), "pool": "", "status": "", "errors": 0}

        pools = []
        for p in q("pool.query", default=[]) or []:
            if not isinstance(p, dict):
                continue
            size, alloc = _num(p.get("size")) or 0, _num(p.get("allocated")) or 0
            free = _num(p.get("free"))
            members = []
            for group in ("data", "special", "dedup", "log", "cache", "spare"):
                for v in ((p.get("topology") or {}).get(group) or []):
                    _disks_of(v, members)
            for m in members:
                d = disks.setdefault(m["name"], {"name": m["name"], "model": "", "serial": "", "size": 0, "kind": "",
                                                 "temp": temps.get(m["name"]), "pool": "", "status": "", "errors": 0})
                d.update(pool=p.get("name", ""), status=m["status"], errors=m["errors"])
            scan = p.get("scan") or {}
            pools.append({
                "name": p.get("name", ""), "status": p.get("status", ""), "healthy": p.get("healthy") is not False and p.get("status") == "ONLINE",
                "size": int(size), "used": int(alloc), "free": int(free if free is not None else max(0, size - alloc)),
                "layout": _layout(p.get("topology")), "disks": [m["name"] for m in members],
                "scan": {"function": scan.get("function") or "", "state": scan.get("state") or "",
                         "end": _ts(scan.get("end_time")), "start": _ts(scan.get("start_time")),
                         "errors": int(_num(scan.get("errors")) or 0), "pct": _num(scan.get("percentage"))} if scan else None,
            })
        _usable(c, pools)
        pools.sort(key=lambda p: p["name"])
        out["pools"] = pools
        out["disks"] = sorted(disks.values(), key=lambda d: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", d["name"])])

        alerts = []
        for a in q("alert.list", default=[]) or []:
            if not isinstance(a, dict) or a.get("dismissed"):
                continue
            lv = str(a.get("level") or "").upper()
            if lv in ("INFO", "NOTICE"):
                continue
            text = re.sub(r"<[^>]+>", "", str(a.get("formatted") or a.get("text") or a.get("klass") or ""))
            alerts.append({"level": "bad" if lv in ("CRITICAL", "ALERT", "EMERGENCY") else "warn",     # red only for the serious ones
                           "text": " ".join(text.split())[:400], "at": _ts(a.get("datetime"))})
        out["alerts"] = alerts[:30]

        tasks = []
        for t in q("pool.snapshottask.query", default=[]) or []:
            if isinstance(t, dict):
                tasks.append(dict(_task_state(t.get("state")), kind="Snapshots", name=t.get("dataset", ""),
                                  detail=_keep(t),
                                  enabled=t.get("enabled", True)))
        for t in q("replication.query", default=[]) or []:
            if isinstance(t, dict):
                tgt = t.get("target_dataset") or ""
                nm = t.get("name", "")
                tasks.append(dict(_task_state(t.get("state") or (t.get("job") or {})), kind="Replication", name=nm,
                                  detail=f"→ {tgt}" if tgt and tgt not in nm and "→" not in nm else "", enabled=t.get("enabled", True)))
        for method, kind in (("cloudsync.query", "Cloud sync"), ("cloud_backup.query", "Cloud backup")):
            for t in q(method, default=[]) or []:
                if isinstance(t, dict):
                    job = t.get("job") or {}
                    st = _task_state({"state": job.get("state"), "time_finished": job.get("time_finished"), "error": job.get("error")})
                    tasks.append(dict(st, kind=kind, name=t.get("description") or t.get("path", ""),
                                      detail=str(t.get("direction") or "").lower(), enabled=t.get("enabled", True)))
        out["tasks"] = tasks[:60]

        shares = []
        for t in q("sharing.smb.query", default=[]) or []:
            if isinstance(t, dict):
                shares.append({"kind": "SMB", "name": t.get("name", ""), "path": t.get("path", ""), "enabled": t.get("enabled", True)})
        for t in q("sharing.nfs.query", default=[]) or []:
            if isinstance(t, dict):
                shares.append({"kind": "NFS", "name": t.get("path", ""), "path": t.get("path", ""), "enabled": t.get("enabled", True)})
        out["shares"] = shares[:40]

        if server.get("_charts", True):
            try:
                ifaces = [i.get("name") for i in (q("interface.query", [], {"select": ["name", "aliases", "type"]}, default=[]) or [])
                          if isinstance(i, dict) and i.get("aliases") and i.get("type") in ("PHYSICAL", "LINK_AGGREGATION", "VLAN", None)]
                pool_disks = [d for p in pools for d in p["disks"]]
                out["charts"] = charts(c, pool_disks, [i for i in ifaces if i])
            except TrueNASError as e:
                out["skipped"].append(f"reporting: {e}")
        # the skipped methods are normal across versions and roles; only keep them for the hover text
        out["skipped"] = out["skipped"][:10]
    finally:
        c.close()
    return out


# ---------------------------------------------------------------- 24-hour charts (TrueNAS's own reporting)
CHART_EVERY = 600            # charts change slowly: read them every 10 minutes
CHART_STEP = 300             # and keep a point every 5 minutes


def _series(item, want):
    """One reporting answer -> {column: {bucket: [values]}} for the columns in `want` (by legend name)."""
    legend = [str(x).lower() for x in (item.get("legend") or [])]
    out = {}
    for row in item.get("data") or []:
        if isinstance(row, dict):
            t = row.get("time") or row.get("timestamp")
            vals = {str(k).lower(): v for k, v in row.items()}
        elif isinstance(row, (list, tuple)) and row:
            t = row[0]
            vals = dict(zip(legend[1:] if legend and legend[0] in ("time", "timestamp") else legend, row[1:]))
        else:
            continue
        try:
            t = int(t)
        except (TypeError, ValueError):
            continue
        b = t // CHART_STEP * CHART_STEP
        for col in want(vals):
            v = vals.get(col)
            if isinstance(v, (int, float)) and v == v:
                out.setdefault(col, {}).setdefault(b, []).append(abs(v))
    return out


def charts(c, disks, ifaces):
    """CPU %, network in/out (bytes/s) and pool disk reads/writes (bytes/s) for the last day."""
    graphs = [{"name": "cpu"}] + [{"name": "disk", "identifier": d} for d in disks[:24]] + \
             [{"name": "interface", "identifier": i} for i in ifaces[:4]]
    res = None
    for method in ("reporting.netdata_get_data", "reporting.get_data"):
        try:
            res = c.call(method, graphs, {"unit": "DAY", "aggregate": False})
            break
        except TrueNASError as e:
            if "not found" not in str(e).lower() and "ENOMETHOD" not in str(e):
                raise
    if not isinstance(res, list):
        return None
    cpu, disk, net, legends = {}, {}, {}, {}

    def add(dst, key, series):
        for b, vals in series.items():
            dst.setdefault(b, {}).setdefault(key, 0)
            dst[b][key] += sum(vals) / len(vals)

    for item in res:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        legends.setdefault(name, item.get("legend"))
        if name == "cpu":
            def pick(v):
                for k in ("cpu", "usage", "total"):
                    if k in v:
                        return [k]
                return [k for k in v if k not in ("time", "timestamp")]
            ser = _series(item, pick)
            if len(ser) == 1:
                add(cpu, "pct", next(iter(ser.values())))
            else:                                   # one column per core: the average
                for b in {b for col in ser.values() for b in col}:
                    vals = [sum(col[b]) / len(col[b]) for col in ser.values() if b in col]
                    cpu.setdefault(b, {})["pct"] = sum(vals) / len(vals)
        elif name == "disk":
            ser = _series(item, lambda v: [k for k in ("reads", "writes", "read", "write") if k in v])
            for col, pts in ser.items():
                add(disk, "r" if col.startswith("read") else "w", {b: [x * 1024 for x in v] for b, v in pts.items()})   # KiB/s
        elif name == "interface":
            ser = _series(item, lambda v: [k for k in ("received", "sent", "rx", "tx") if k in v])
            for col, pts in ser.items():
                add(net, "in" if col in ("received", "rx") else "out", {b: [x * 1000 / 8 for x in v] for b, v in pts.items()})   # kilobits/s

    def rows(d, keys, nd=0):
        return [[b] + [round(d[b].get(k, 0), nd) for k in keys] for b in sorted(d)][-300:]
    return {"cpu": rows(cpu, ["pct"], 1), "disk": rows(disk, ["r", "w"]), "net": rows(net, ["in", "out"]),
            "legends": {k: v for k, v in legends.items() if isinstance(v, list)}}


def _add_traffic(item, tot):
    """Add one network graph's readings to the week's byte totals (rates × seconds between readings, gaps over an hour skipped)."""
    legend = [str(x).lower() for x in (item.get("legend") or [])]
    cols = legend[1:] if legend and legend[0] in ("time", "timestamp") else legend
    want = {}
    for i, k in enumerate(cols):
        if item.get("name") == "interface" and k in ("received", "rx", "sent", "tx"):
            want[i] = ("received" if k in ("received", "rx") else "sent", 1000 / 8)        # kilobits/s
    prev = None
    for row in item.get("data") or []:
        if isinstance(row, dict):
            t = row.get("time") or row.get("timestamp")
            vals = [row.get(k, row.get(k.upper())) for k in cols]
        elif isinstance(row, (list, tuple)) and row:
            t, vals = row[0], row[1:]
        else:
            continue
        if not isinstance(t, (int, float)):
            continue
        if prev is not None:
            dt = t - prev[0]
            if 0 < dt <= 3600:
                for i, (key, mult) in want.items():
                    x = prev[1][i] if i < len(prev[1]) else None
                    if isinstance(x, (int, float)) and x == x:
                        tot[key] += abs(x) * mult * dt
        prev = (t, vals)


def _usable(c, pools):
    """Use the space you can actually store (the pool's top dataset: used + available), as TrueNAS's own
    screens do. pool.query's size is raw: for RAIDZ it counts the parity disks too. Raw is kept if unreadable."""
    names = [p["name"] for p in pools if p.get("name")]
    if not names:
        return
    try:
        ds = c.call("pool.dataset.query", [["id", "in", names]],
                    {"extra": {"retrieve_children": False, "properties": ["used", "available"]}}) or []
    except TrueNASError:
        return
    val = lambda x: _num(x.get("parsed") if x.get("parsed") is not None else x.get("rawvalue")) if isinstance(x, dict) else _num(x)
    by = {d.get("id"): d for d in ds if isinstance(d, dict)}
    for p in pools:
        d = by.get(p["name"])
        used, avail = (val(d.get("used")), val(d.get("available"))) if d else (None, None)
        if used is not None and avail is not None and used + avail > 0:
            p["raw_size"] = p["size"]
            p.update(size=int(used + avail), used=int(used), free=int(avail))

def week_totals(server, days=7):
    """Bytes sent and received on the network over the last `days` days, from TrueNAS's own reporting history.
    None if it can't be read (off, or no reporting). (Disk reads and writes were dropped in 0.78.1: TrueNAS
    versions name their disk graphs differently, so they came back empty, and the network says what matters.)"""
    c = Client(server)
    try:
        ifaces = [i.get("name") for i in (c.call("interface.query", [], {"select": ["name", "aliases", "type"]}) or [])
                  if isinstance(i, dict) and i.get("aliases") and i.get("type") in ("PHYSICAL", "LINK_AGGREGATION", "VLAN", None)]
        graphs = [{"name": "interface", "identifier": i} for i in ifaces[:4] if i]
        if not graphs:
            return None
        end = int(time.time())
        tot = {"sent": 0.0, "received": 0.0}
        method, got = None, False
        # one graph and one day at a time: a week of raw readings in one answer can be tens of megabytes
        for g in graphs:
            for d in range(days):
                start = end - (days - d) * 86400
                res = None
                for m in ([method] if method else ["reporting.netdata_get_data", "reporting.get_data"]):
                    try:
                        res = c.call(m, [g], {"start": start, "end": start + 86400, "aggregate": False})
                        method = m
                        break
                    except TrueNASError as e:
                        if "not found" not in str(e).lower() and "ENOMETHOD" not in str(e):
                            raise
                if not isinstance(res, list):
                    return None if not method else {k: int(v) for k, v in tot.items()}
                for item in res:
                    if isinstance(item, dict):
                        got = True
                        _add_traffic(item, tot)
                del res
        if not got:
            return None
        return {k: int(v) for k, v in tot.items()}
    except (TrueNASError, OSError):
        return None
    finally:
        try:
            c.close()
        except Exception:
            pass


def test(server):
    r = gather(dict(server, _charts=False))
    s = r["system"]
    return {"hostname": s["hostname"], "version": s["version"], "pools": len(r["pools"]), "disks": len(r["disks"]),
            "alerts": len(r["alerts"]), "skipped": r["skipped"]}


# ---------------------------------------------------------------- shutting it down (the shutdown plan)
def name_of(s):
    return s.get("label") or s["host"].split(".")[0]


def _shutdown_login(s):
    """The login used to shut it down: its own shutdown key if it has one, else its main key."""
    if s.get("shutdown_key"):
        return dict(s, username=s.get("shutdown_user", ""), api_key=s["shutdown_key"])
    return s


def can_shutdown(s):
    """(True | False | None, text): can the plan shut this server down? None: can't tell."""
    try:
        c = Client(_shutdown_login(s))
    except Exception as e:
        return False, f"its {'shutdown ' if s.get('shutdown_key') else ''}API key can't log in ({e})"
    try:
        try:
            me = c.call("auth.me") or {}
        except TrueNASError:
            return None, "logs in, but TrueNAS won't say what the key may do"
        roles = json.dumps(me.get("privilege") or {})
        if "FULL_ADMIN" in roles:
            return True, f"logs in as {me.get('pw_name') or 'a full admin'} with full admin rights"
        if me.get("privilege") is None:
            return None, "logs in, but TrueNAS won't say what the key may do"
        return False, (f"{me.get('pw_name') or 'its user'} isn't a full admin: TrueNAS only lets a full admin shut down"
                       + ("" if s.get("shutdown_key") else ". Add a shutdown key in Settings → Integrations → TrueNAS"))
    finally:
        c.close()


def answers(s, timeout=5):
    """Does its web server still answer at all?"""
    import socket
    try:
        socket.create_connection((s["host"], s.get("port", 443)), timeout=timeout).close()
        return True
    except OSError:
        return False


def shutdown(s, reason):
    """Ask TrueNAS to shut itself down (a clean shutdown, through its own middleware)."""
    c = Client(_shutdown_login(s))
    try:
        try:
            c.call("system.shutdown", reason[:120])
        except TrueNASError as e:
            if "closed the connection" in str(e) or "stopped answering" in str(e):
                return              # already going down: the plan watches it until it's off
            if "not authorized" in str(e).lower() or "permission" in str(e).lower():
                raise TrueNASError("TrueNAS refused: the key's user needs full admin rights") from None
            raise
    finally:
        try:
            c.close()
        except Exception:
            pass


# ---------------------------------------------------------------- the background reader
def _read_one(s):
    with _lock:
        old = _now.get(s["id"])
        last = old.get("charts_at", 0) if old else 0
    want = time.time() - last >= CHART_EVERY
    try:
        d = gather(dict(s, _charts=want))
    except TrueNASError as e:
        d = {"ok": False, "error": str(e)}
    except (ValueError, KeyError, TypeError) as e:
        d = {"ok": False, "error": f"Unexpected answer from TrueNAS ({type(e).__name__}: {e})"}
    except Exception as e:
        d = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if s.get("often_off"):
        if d.get("ok"):
            _seen_save(s["id"], d)
        else:
            # off, as it usually is: its last reading (if any) marked as off; no alerts come from it
            seen = _seen().get(s["id"])
            off = dict(seen["data"], off=True, last_seen=seen["at"], error=d["error"]) if seen \
                else {"ok": False, "off": True, "error": d["error"]}
            with _lock:
                _now[s["id"]] = {"at": time.time(), "data": off, "charts_at": last}
            return
    with _lock:
        old = _now.get(s["id"])
        if not d.get("ok") and old and old["data"].get("ok") and time.time() - old["at"] < 600:
            old["data"]["stale"] = d["error"]           # keep showing the last good reading for a while
            return
        rec = {"at": time.time(), "data": d, "charts_at": time.time() if want and d.get("ok") else last}
        if d.get("ok") and not d.get("charts") and old and old["data"].get("charts"):
            d["charts"] = old["data"]["charts"]          # charts from the last 10-minute read
        _now[s["id"]] = rec


def _seen():
    try:
        with open(SEEN_FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _seen_save(sid, data):
    with _lock:
        d = _seen()
        d[sid] = {"at": int(time.time()), "data": data}
        d = {k: v for k, v in d.items() if k in {x["id"] for x in load_conf() if x.get("often_off")}}
        fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".truenas-seen-", suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(d, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, SEEN_FILE)


def poll_once():
    servers = load_conf()
    threads = [threading.Thread(target=_read_one, args=(s,), daemon=True) for s in servers]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    with _lock:
        for k in [k for k in _now if k not in {s["id"] for s in servers}]:
            _now.pop(k)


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
            _wake.wait(schedule.get("truenas") * 60)
            _wake.clear()
    threading.Thread(target=loop, daemon=True).start()


def state():
    out = []
    for s in load_conf():
        with _lock:
            cur = _now.get(s["id"])
            d = dict(cur["data"]) if cur else {"ok": None}
            d["checked"] = int(cur["at"]) if cur else None
        d.update(id=s["id"], label=s.get("label", ""), host=s["host"], port=s.get("port", 443), often_off=bool(s.get("often_off")))
        out.append(d)
    return {"servers": out}
