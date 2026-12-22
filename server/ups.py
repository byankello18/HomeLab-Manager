"""A UPS on the Servers tab, read over NUT (Network UPS Tools, TCP port 3493).

UniFi's UPSes (UPS Tower, UPS 2U, UPS 2U Pro) run a NUT server you can turn on in UniFi Network, and so
do most other UPSes through a NUT box. Read-only: besides signing in (USERNAME/PASSWORD, LOGOUT) it only
ever sends LIST and GET commands.

Settings (and your outlet names) live in ups.json (mode 600). A background thread asks the UPS every
15 seconds (Settings → Servers → Check intervals); the page gets the latest answer from memory, plus the power use over the last 24 hours (one
point a minute, ups-history.json) and the power events: each time it went on battery or couldn't be
read (ups-events.json, kept a year)."""
import json, os, re, socket, tempfile, threading, time

import schedule

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
CONF_FILE = os.path.join(STATE_DIR, "ups.json")
HIST_FILE = os.path.join(STATE_DIR, "ups-history.json")
EVENTS_FILE = os.path.join(STATE_DIR, "ups-events.json")
EVENTS_KEEP = 366 * 86400       # a year of power events
EVENTS_MAX = 500
OFFLINE_AFTER = 120             # can't read the UPS this long -> log an "offline" event
PORT = 3493
HIST_STEP = 60              # one history point a minute
HIST_KEEP = 86400

NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]{1,64}$")
HOST_RE = re.compile(r"^[A-Za-z0-9.\-:\[\]]{1,253}$")

_lock = threading.Lock()
_now = {"at": 0, "data": None}
_hist = {"points": [], "saved": 0}
_since = {"status": None, "at": 0}
_ev = {"list": [], "saved": 0, "loaded": False, "last_ok": 0}
_started = False


class NutError(Exception):
    pass


# ---------- settings ----------
def load_conf():
    try:
        with open(CONF_FILE) as f:
            c = json.load(f)
            return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(path, obj, mode):
    os.makedirs(STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".ups-")
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def save_conf(conf):
    old = load_conf()
    _write(CONF_FILE, conf, 0o600)
    if all(old.get(k) == conf.get(k) for k in ("host", "port", "name")):
        start()                 # same UPS (a new display name or login): keep its history
        threading.Thread(target=poll_once, daemon=True).start()
        return
    if conf.get("outlets"):             # another UPS: its outlets aren't the old one's
        conf["outlets"] = {}
        _write(CONF_FILE, conf, 0o600)
    with _lock:
        _now.update(at=0, data=None)
        _hist["points"] = []
        _since.update(status=None, at=0)
        _ev.update(list=[], loaded=True, last_ok=0)
    for f in (HIST_FILE, EVENTS_FILE):
        try:
            os.remove(f)
        except OSError:
            pass
    start()
    threading.Thread(target=poll_once, daemon=True).start()


def name_outlet(n, name):
    """Give outlet n a friendly name; an empty name goes back to what the UPS calls it."""
    conf = load_conf()
    if not conf.get("host"):
        raise ValueError("No UPS is set up")
    try:
        n = int(n)
    except (TypeError, ValueError):
        raise ValueError("Unknown outlet")
    if not 1 <= n <= 64:
        raise ValueError("Unknown outlet")
    name = " ".join(str(name or "").split())
    if len(name) > 40:
        raise ValueError("Keep the name under 40 characters")
    names = dict(conf.get("outlets") or {})
    if name:
        names[str(n)] = name
    else:
        names.pop(str(n), None)
    conf["outlets"] = names
    _write(CONF_FILE, conf, 0o600)


def remove():
    for p in (CONF_FILE, HIST_FILE, EVENTS_FILE):
        try:
            os.remove(p)
        except OSError:
            pass
    with _lock:
        _now.update(at=0, data=None)
        _hist["points"] = []
        _ev.update(list=[], loaded=True, last_ok=0)


def public_conf(c=None):
    c = load_conf() if c is None else c
    return {"host": c.get("host", ""), "port": c.get("port", PORT), "name": c.get("name", ""),
            "username": c.get("username", ""), "has_password": bool(c.get("password")), "label": c.get("label", "")}


def clean_conf(body, old):
    """Settings from the form. Raises ValueError with a message for the person."""
    host = str(body.get("host") or "").strip()
    port = PORT
    m = re.match(r"^(.*?)(?::(\d+))?$", host) if host.count(":") <= 1 else None
    if m and m.group(2):
        host, port = m.group(1), int(m.group(2))
    if body.get("port"):
        try:
            port = int(body["port"])
        except (TypeError, ValueError):
            raise ValueError("The port should be a number")
    if not host or not HOST_RE.match(host):
        raise ValueError("Enter the UPS's address, like ups.example.lan or 192.168.1.50")
    if not 1 <= port <= 65535:
        raise ValueError("The port should be 1 to 65535")
    name = str(body.get("name") or "").strip()
    if name and not NAME_RE.match(name):
        raise ValueError("The UPS name is the short one NUT uses, like ups or ups_2u (leave it empty to find it)")
    user = str(body.get("username") or "").strip()
    if len(user) > 100 or any(c in user for c in "\r\n "):
        raise ValueError("That username can't be used")
    label = " ".join(str(body.get("label") or "").split())
    if len(label) > 60:
        raise ValueError("Keep the display name under 60 characters")
    # a saved secret only goes back to the server it was saved for: a changed address needs it typed in again
    same = (host.lower(), port, user) == (str(old.get("host") or "").lower(), old.get("port"), old.get("username"))
    conf = {"host": host, "port": port, "name": name, "username": user, "password": old.get("password", "") if same else "", "label": label,
            "outlets": old.get("outlets") or {}}
    if body.get("password"):
        pw = str(body["password"])
        if len(pw) > 200 or any(c in pw for c in "\r\n"):
            raise ValueError("That password can't be used")
        conf["password"] = pw
    if not user:
        conf["password"] = ""
    elif not conf["password"] and old.get("password"):
        raise ValueError("Enter the password again: the address or username changed")
    return conf


# ---------- NUT ----------
class _Nut:
    def __init__(self, host, port, timeout=4):
        try:
            self.s = socket.create_connection((host, port), timeout=timeout)
        except socket.timeout:
            raise NutError(f"{host} didn't answer on port {port}. Is NUT turned on for the UPS?")
        except OSError as e:
            if "refused" in str(e).lower():
                raise NutError(f"{host} refused port {port}. Turn on NUT for the UPS (in UniFi Network, the UPS's settings).")
            raise NutError(f"Couldn't reach {host}: {e.strerror or e}")
        self.f = self.s.makefile("rb")

    def cmd(self, line):
        self.s.sendall((line + "\n").encode())

    def readline(self):
        try:
            raw = self.f.readline(4096)
        except socket.timeout:
            raise NutError("The UPS stopped answering")
        if not raw:
            raise NutError("The UPS closed the connection")
        t = raw.decode("utf-8", "replace").rstrip("\r\n")
        if t.startswith("ERR "):
            code = t[4:].split()[0]
            raise NutError({"ACCESS-DENIED": "The UPS refused the username or password",
                            "UNKNOWN-UPS": "The UPS doesn't know that UPS name (leave it empty to find it)",
                            "USERNAME-REQUIRED": "The UPS wants a username and password",
                            "PASSWORD-REQUIRED": "The UPS wants a password",
                            "INVALID-PASSWORD": "The UPS refused the password",
                            "DATA-STALE": "The UPS's NUT server has no fresh readings right now"}.get(code, f"The UPS answered {code}"))
        return t

    def listing(self, what):
        self.cmd(f"LIST {what}")
        first = self.readline()
        if not first.startswith("BEGIN LIST"):
            raise NutError(f"Unexpected answer: {first[:80]}")
        out = []
        for _ in range(2000):
            t = self.readline()
            if t.startswith("END LIST"):
                return out
            out.append(t)
        raise NutError("The UPS sent too much")

    def close(self):
        try:
            self.cmd("LOGOUT")
        except OSError:
            pass
        try:
            self.s.close()
        except OSError:
            pass


def _split(t):
    """VAR ups battery.charge "100"  ->  ["VAR", "ups", "battery.charge", "100"]"""
    out, cur, q, esc = [], "", False, False
    for ch in t:
        if esc:
            cur += ch; esc = False
        elif ch == "\\":
            esc = True
        elif ch == '"':
            q = not q
        elif ch == " " and not q:
            if cur:
                out.append(cur)
            cur = ""
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def read(conf):
    """Every variable the UPS reports: (name, {var: value})."""
    n = _Nut(conf["host"], conf.get("port") or PORT)
    try:
        if conf.get("username"):
            n.cmd(f"USERNAME {conf['username']}"); n.readline()
            if conf.get("password"):
                n.cmd(f"PASSWORD {conf['password']}"); n.readline()
        name = conf.get("name") or ""
        if not name:
            ups = [_split(t) for t in n.listing("UPS")]
            ups = [u[1] for u in ups if len(u) >= 2 and u[0] == "UPS"]
            if not ups:
                raise NutError("The NUT server doesn't list any UPS")
            name = ups[0]
        v = {}
        try:
            lines = n.listing(f"VAR {name}")
        except NutError as e:
            if not conf.get("username") and "refused" in str(e):
                raise NutError("The UPS wants a username and password (the ones in its NUT settings)")
            raise
        for t in lines:
            p = _split(t)
            if len(p) >= 4 and p[0] == "VAR":
                v[p[2]] = p[3]
        return name, v
    finally:
        n.close()


def _num(v, k):
    try:
        x = float(v[k])
        return x if x == x else None
    except (KeyError, ValueError, TypeError):
        return None


def summarize(name, v):
    flags = set((v.get("ups.status") or "").split())
    load = _num(v, "ups.load")
    nominal = _num(v, "ups.realpower.nominal")
    watts, how = _num(v, "ups.realpower"), "measured"
    if watts is None:
        watts = _num(v, "outlet.realpower")
    if watts is None:
        outs = [_num(v, k) for k in v if re.match(r"^outlet\.\d+\.realpower$", k)]
        outs = [x for x in outs if x is not None]
        if outs:
            watts = sum(outs)
    if watts is None and load is not None and nominal:
        watts, how = load * nominal / 100, "from the load"
    outlets = []
    for k in sorted(v, key=lambda k: [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in k.split(".")]):
        m = re.match(r"^outlet\.(\d+)\.(realpower|desc|status)$", k)
        if m:
            i = int(m.group(1))
            o = next((o for o in outlets if o["n"] == i), None)
            if not o:
                o = {"n": i}; outlets.append(o)
            o[{"realpower": "watts", "desc": "name", "status": "status"}[m.group(2)]] = _num(v, k) if m.group(2) == "realpower" else v[k]
    model = " ".join(x for x in (v.get("device.mfr") or v.get("ups.mfr") or "", v.get("device.model") or v.get("ups.model") or "") if x).strip()
    on_batt = "OB" in flags
    return {
        "ok": True, "name": name, "model": model,
        "status": "battery" if on_batt else "bypass" if "BYPASS" in flags else "off" if "OFF" in flags else "mains",
        "low": "LB" in flags, "charging": "CHRG" in flags, "replace": "RB" in flags, "overload": "OVER" in flags,
        "charge": _num(v, "battery.charge"), "runtime": _num(v, "battery.runtime"),
        "load": load, "watts": round(watts) if watts is not None else None, "watts_how": how,
        "nominal": round(nominal) if nominal else None,
        "input_v": _num(v, "input.voltage"), "output_v": _num(v, "output.voltage"),
        "reason": (v.get("input.transfer.reason") or "").strip(),
        "outlets": [o for o in outlets if o.get("watts") is not None or o.get("name")][:16],
    }


def test(conf):
    name, v = read(conf)
    s = summarize(name, v)
    return {"name": name, "model": s["model"], "vars": len(v), "summary": s}


# ---------- the background reader ----------
def _load_hist():
    try:
        with open(HIST_FILE) as f:
            pts = json.load(f).get("points") or []
        cut = time.time() - HIST_KEEP
        _hist["points"] = [p for p in pts if isinstance(p, list) and len(p) == 2 and p[0] >= cut]
    except (OSError, ValueError, AttributeError):
        pass


# ---------- power events: each time on battery, and each time the UPS couldn't be read ----------
def _load_events():
    try:
        with open(EVENTS_FILE) as f:
            evs = json.load(f).get("events") or []
        _ev["list"] = [e for e in evs if isinstance(e, dict) and e.get("kind") in ("battery", "offline") and e.get("start")]
    except (OSError, ValueError, AttributeError):
        _ev["list"] = []
    _ev["loaded"] = True


def _save_events(now):
    cut = now - EVENTS_KEEP
    _ev["list"] = [e for e in _ev["list"] if (e.get("end") or now) >= cut][-EVENTS_MAX:]
    _ev["saved"] = now
    try:
        _write(EVENTS_FILE, {"events": _ev["list"]}, 0o644)
    except OSError:
        pass


def _open(kind):
    return next((e for e in reversed(_ev["list"]) if e["kind"] == kind and not e.get("end")), None)


def _track(s, now):
    """Called under _lock after every reading."""
    if not _ev["loaded"]:
        _load_events()
    changed = False
    if s.get("ok") and _ev.pop("fresh", False):
        # first reading after a restart: an outage that ended while we were down ended about at its last reading
        b = _open("battery")
        if b and s["status"] != "battery":
            b["end"] = int(b.get("last") or b["start"]); b["approx"] = True; changed = True
        off = _open("offline")
        if off:
            off["end"] = int(now); off["approx"] = True; changed = True
    if s.get("ok"):
        _ev["last_ok"] = now
        off = _open("offline")
        if off:                                   # it answers again
            off["end"] = int(now); changed = True
        b = _open("battery")
        if s["status"] == "battery":
            if not b:
                b = {"kind": "battery", "start": int(now), "end": None, "start_charge": s.get("charge"),
                     "min_charge": s.get("charge"), "peak_w": s.get("watts"), "min_runtime": s.get("runtime"),
                     "reason": s.get("reason") or ""}
                _ev["list"].append(b); changed = True
            for k, v, f in (("min_charge", s.get("charge"), min), ("peak_w", s.get("watts"), max), ("min_runtime", s.get("runtime"), min)):
                if v is not None:
                    b[k] = v if b.get(k) is None else f(b[k], v)
            if s.get("reason") and not b.get("reason"):
                b["reason"] = s["reason"]
            b["last"] = int(now)
        elif b:                                   # back on mains
            b["end"] = int(now); b["end_charge"] = s.get("charge"); changed = True
    else:
        last = _ev["last_ok"] or now
        if now - last >= OFFLINE_AFTER and not _open("offline"):
            _ev["list"].append({"kind": "offline", "start": int(last), "end": None, "error": s.get("error", "")[:200]})
            changed = True
    if changed or (now - _ev["saved"] > 60 and (_open("battery") or _open("offline"))):
        _save_events(now)


def _close_stale(now):
    """At start-up: anything still open from before a restart is settled on the first reading."""
    if not _ev["loaded"]:
        _load_events()
    _ev["fresh"] = True


def events():
    with _lock:
        if not _ev["loaded"]:
            _load_events()
        return [dict(e) for e in _ev["list"]]


def poll_once():
    conf = load_conf()
    if not conf.get("host"):
        return
    try:
        name, v = read(conf)
        s = summarize(name, v)
    except NutError as e:
        s = {"ok": False, "error": str(e)}
    except Exception as e:
        s = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    now = time.time()
    with _lock:
        if s.get("ok"):
            if s["status"] != _since["status"]:
                _since.update(status=s["status"], at=now if _since["status"] else 0)
            pts = _hist["points"]
            if s["watts"] is not None and (not pts or now - pts[-1][0] >= HIST_STEP - 2):
                pts.append([int(now), s["watts"]])
                cut = now - HIST_KEEP
                while pts and pts[0][0] < cut:
                    pts.pop(0)
                if now - _hist["saved"] > 300:
                    _hist["saved"] = now
                    try:
                        _write(HIST_FILE, {"points": pts}, 0o644)
                    except OSError:
                        pass
        _track(s, now)
        if not s.get("ok") and _now["data"] and _now["data"].get("ok") and now - _now["at"] < 60:
            return              # one missed reading: keep showing the last good one
        _now.update(at=now, data=s)


def start():
    global _started
    with _lock:
        if _started:
            return
        _started = True
    _load_hist()
    with _lock:
        _close_stale(time.time())
        _ev["last_ok"] = time.time()

    def loop():
        while True:
            try:
                poll_once()
            except Exception:
                pass
            time.sleep(schedule.get("ups"))
    threading.Thread(target=loop, daemon=True).start()


def state():
    conf = load_conf()
    if not conf.get("host"):
        return {"configured": False}
    with _lock:
        d = dict(_now["data"] or {"ok": None})
        d.update(configured=True, label=conf.get("label", ""), checked=int(_now["at"]) or None, every=schedule.get("ups"),
                 since=int(_since["at"]) or None, history=list(_hist["points"]))
        if not _ev["loaded"]:
            _load_events()
        d["events"] = [dict(e) for e in _ev["list"]][-100:]
    names = conf.get("outlets") or {}
    if d.get("outlets"):
        d["outlets"] = [dict(o, ups_name=o.get("name"), name=names.get(str(o["n"])) or o.get("name"),
                             custom=bool(names.get(str(o["n"])))) for o in d["outlets"]]
    return d
