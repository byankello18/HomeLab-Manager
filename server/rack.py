"""The Rack tab: a drawing of your rack (rack.json) with its photos (rack-photos/), and the live readings it shows.

The layout is the page's own: the rack's name and size, and each device's place, size, look, photo and links.
The page saves it whole; this checks its shape and size and keeps it as it came.

Live readings come from what the dashboard already reads, turned into one list of sources a rack device can be
linked to (live()):
  ups            the UPS (NUT): battery, runtime, load, on mains or on battery
  ups:<n>        one of its outlets (UniFi's UPSes measure each): that outlet's watts
  esx:<name>     an ESXi host from vCenter: its state, alarms, CPU and memory, and the switch port it's on
  uf:<mac>       a UniFi gateway, switch or access point: online, clients, traffic and PoE
  tn:<id>        a TrueNAS server: its state
Sources keep the Servers tab's own keys (ups, esx:<name>, tn:<id>) so the page can open them there.
Traffic is Mb/s; "down" means toward the device."""
import json
import os
import re
import threading
import time

import collect
import store
import unifistats

FILE = os.path.join(collect.STATE_DIR, "rack.json")
PHOTO_DIR = os.path.join(collect.STATE_DIR, "rack-photos")
MAX_PHOTO = 1024 * 1024
MAX_LAYOUT = 400_000
MAX_DEVICES = 200
PHOTO_RE = re.compile(r"^[a-z0-9]{8,40}$")
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_lock = threading.Lock()

# UniFi model codes → the page's drawings
MODEL_LOOK = {"UDMPRO": "udmpro", "UDMPROSE": "udmpro", "UDMPROMAX": "udmpro", "USPM24": "uswpromax24", "USPM24P": "uswpromax24",
              "U7PRO": "u7pro", "U7PROWALL": "u7prowall", "U7PIW": "u7prowall", "U7LITE": "u7lite", "UCI": "uci"}


# ---- the layout

def get():
    d = store._read(FILE, None)
    if not isinstance(d, dict):
        return {"rack": None, "devs": []}
    return {"rack": d.get("rack"), "devs": d.get("devs") or [], "rev": d.get("rev", 0)}


def save(body, by=""):
    rk, devs = body.get("rack"), body.get("devs")
    if not isinstance(rk, dict) or not isinstance(devs, list) or len(devs) > MAX_DEVICES:
        raise ValueError("bad request")
    if not all(isinstance(d, dict) and ID_RE.match(str(d.get("id") or "")) for d in devs):
        raise ValueError("bad request")
    out = {"rack": rk, "devs": devs}
    if len(json.dumps(out)) > MAX_LAYOUT:
        raise ValueError("That rack layout is too big to save")
    with _lock:
        cur = get()
        out["rev"] = int(cur.get("rev") or 0) + 1
        out["by"] = by
        store._write(FILE, out, 0o640)
    _sweep(devs)
    return {"rev": out["rev"]}


# ---- photos (JPEG or PNG, made in the page)

def _photo_path(pid):
    return os.path.join(PHOTO_DIR, pid)


def save_photo(data):
    if not data or len(data) > MAX_PHOTO:
        raise ValueError("That picture is too big")
    if not (data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n"):
        raise ValueError("That isn't a JPEG or PNG picture")
    pid = os.urandom(12).hex()
    os.makedirs(PHOTO_DIR, exist_ok=True)
    tmp = _photo_path(pid) + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.chmod(tmp, 0o640)
    os.replace(tmp, _photo_path(pid))
    return pid


def photo(pid):
    if not PHOTO_RE.match(pid or ""):
        return None
    try:
        with open(_photo_path(pid), "rb") as f:
            data = f.read(MAX_PHOTO + 1)
    except OSError:
        return None
    return (data, "image/png" if data[:4] == b"\x89PNG" else "image/jpeg")


def _used_photos(devs):
    found = set()
    for v in json.dumps(devs).split('"'):
        m = re.match(r"^/api/rack/photo\?id=([a-z0-9]{8,40})$", v)
        if m:
            found.add(m.group(1))
    return found


def _sweep(devs):
    """Remove photos no device uses any more, once they've been unused for 30 days (an undo, or a layout
    loaded from a copy, can bring one back)."""
    keep = _used_photos(devs)
    for n in keep:                       # still in use: its 30 days start again
        try:
            os.utime(_photo_path(n))
        except OSError:
            pass
    try:
        for n in os.listdir(PHOTO_DIR):
            p = _photo_path(n)
            if PHOTO_RE.match(n) and n not in keep and time.time() - os.path.getmtime(p) > 30 * 86400:
                os.remove(p)
    except OSError:
        pass


def photo_files():
    """{"rack-photos/<id>": path} for the backup."""
    try:
        return {f"rack-photos/{n}": _photo_path(n) for n in os.listdir(PHOTO_DIR) if PHOTO_RE.match(n)}
    except OSError:
        return {}


# ---- live readings

_last_status = {}


def _status():
    """The collector's latest results; the last good copy if the file can't be read just now (it's being replaced)."""
    global _last_status
    try:
        with open(collect.OUT_FILE) as f:
            _last_status = json.load(f)
    except (OSError, ValueError):
        pass
    return _last_status


def _short(name):
    """esx-a.example.home → ESX-A"""
    first = str(name or "").split(".")[0]
    return "-".join(p[:1].upper() + p[1:] for p in first.split("-")) or str(name or "")


def _uptime(s):
    s = int(s or 0)
    if s <= 0:
        return ""
    d, h = s // 86400, s % 86400 // 3600
    return f"{d} day{'s' if d != 1 else ''}" if d else f"{h} h" if h else f"{s // 60} min"


def _ups(out):
    import ups
    u = ups.state()
    if not u.get("configured"):
        return None
    ok, st = u.get("ok"), u.get("status") or ""
    batt = st not in ("mains", "")
    if ok is False:
        lv, note = "bad", "Can't read the UPS"
    elif u.get("overload"):
        lv, note = "bad", "Overloaded"
    elif batt:
        lv, note = "warn", "On battery" + (f": {u['reason']}" if u.get("reason") else "")
    elif u.get("replace"):
        lv, note = "warn", "Battery needs replacing"
    else:
        lv, note = "ok", "On mains" + (" · charging" if u.get("charging") and (u.get("charge") or 100) < 99 else "")
    model = str(u.get("model") or u.get("name") or "UPS")
    out.append({"id": "ups", "item": "ups", "group": "UPS", "name": model, "short": u.get("label") or ("UPS 2U Pro" if "2U Pro" in model else "UPS"),
                "t": "ups2upro" if "2U Pro" in model else None, "kinds": ["ups"], "match": ["ups"],
                "status": lv, "note": note, "w": u.get("watts"),
                "ups": {"charge": u.get("charge"), "runtime": u.get("runtime"), "load": u.get("load"), "nominal": u.get("nominal"),
                        "battery": batt, "low": bool(u.get("low"))}})
    for o in u.get("outlets") or []:
        n = o.get("n")
        if n is None:
            continue
        out.append({"id": f"ups:{n}", "outlet": True, "group": "UPS outlet", "name": f"Outlet {n}" + (f" · {o['name']}" if o.get("name") else ""),
                    "short": o.get("name") or f"Outlet {n}", "kinds": [], "match": [], "status": "ok", "note": "", "w": o.get("watts")})
    return u


# where each wired address was last seen: UniFi drops a client that's been quiet from its list for a while,
# and a server's cable shouldn't vanish with it. Kept a day.
_seen = {}
SEEN_FOR = 86400


def _hosts(out, st, uf):
    v = st.get("vsphere") or {}
    now = time.time()
    for c in uf.get("clients") or []:
        if c.get("ip"):
            _seen[c["ip"]] = (c, now)
    for ip in [ip for ip, (_, t) in _seen.items() if now - t > SEEN_FOR]:
        del _seen[ip]
    by_ip = {ip: c for ip, (c, _) in _seen.items()}
    ports = {(d["mac"], p["idx"]): p for d in uf.get("devices") or [] for p in d.get("ports") or []}
    for h in v.get("hosts") or []:
        name = h.get("name") or ""
        down = h.get("connection") != "connected"
        alarms = [a.get("name") for a in h.get("alarms") or [] if a.get("name")]
        sensors = [s.get("name") for s in h.get("sensors") or [] if s.get("status") in ("yellow", "red")]
        if down:
            lv, note = "bad", "Disconnected from vCenter"
        elif h.get("status") == "red" or any(a.get("status") == "red" for a in h.get("alarms") or []):
            lv, note = "bad", "Alarm: " + (alarms or sensors or ["host problem"])[0]
        elif h.get("maintenance"):
            lv, note = "warn", "Maintenance mode"
        elif h.get("status") == "yellow" or alarms or sensors:
            lv, note = "warn", "Alarm: " + (alarms or sensors or ["host warning"])[0]
        else:
            lv, note = "ok", " · ".join(x for x in [str(h.get("version") or "").replace("VMware ", "").split(" build")[0], h.get("cluster") or "standalone"] if x)
        s = {"id": f"esx:{name}", "item": f"esx:{name}", "group": "vCenter", "name": name, "short": _short(name),
             "t": None, "kinds": ["server", "shelf", "other"], "match": [name.split(".")[0].lower()],
             "status": lv, "note": note, "cpu": h.get("cpu_pct"), "mem": h.get("mem_pct"), "up": _uptime(h.get("uptime"))}
        c = by_ip.get(h.get("mgmt_ip") or "")
        if c:                               # the switch port its management address is seen on
            s["via"], s["port"] = f"uf:{c['sw_mac']}", str(c.get("sw_port") or "")
            p = ports.get((c["sw_mac"], c.get("sw_port")))
            if p:
                s.update(m=p["down"], u=p["up_mbps"], speed=p["speed"] or None, linkup=p["up"])
        out.append(s)


def _unifi(out, uf):
    devs = uf.get("devices") or []
    by_mac = {d["mac"]: d for d in devs}
    for d in devs:
        kind = d["kind"]
        kinds = {"gateway": ["gateway"], "switch": ["switch"], "ap": ["ap", "other"]}.get(kind, ["modem", "other"])
        ports = [p for p in d.get("ports") or []]
        if not d.get("online"):
            lv, note = "bad", "Offline in UniFi"
        elif kind == "gateway":
            w = d.get("wan") or {}
            lv, note = ("ok", "Internet up") if w.get("up", True) else ("bad", "Internet down")
            note += f" · {d['clients']} clients" if d.get("clients") else ""
        elif kind == "switch":
            up = sum(1 for p in ports if p["up"])
            lv, note = "ok", f"{up} of {len(ports)} ports up"
        elif kind == "ap":
            lv, note = "ok", f"Online · {d.get('clients', 0)} client{'s' if d.get('clients') != 1 else ''}"
        else:
            lv, note = "ok", "Online"
        words = [x.lower() for x in (d["name"], d["model"]) if x]
        s = {"id": f"uf:{d['mac']}", "group": "UniFi", "name": d["name"], "short": d["name"],
             "t": MODEL_LOOK.get(d["model"].upper()), "kinds": kinds, "match": words,
             "status": lv, "note": note, "cpu": d.get("cpu"), "mem": d.get("mem"), "up": _uptime(d.get("uptime"))}
        ul = d.get("uplink") or {}
        if ul.get("mac") in by_mac:
            s["via"], s["port"] = f"uf:{ul['mac']}", str(ul.get("port") or "")
            parent = by_mac[ul["mac"]]
            pp = next((p for p in parent.get("ports") or [] if p["idx"] == ul.get("port")), None)
            if pp and pp.get("poe"):
                s["w"] = pp["poe"]                       # an AP's draw is its PoE
        if kind in ("gateway", "switch"):          # for picking the port a device is plugged into
            s["ports"] = [{k: p[k] for k in ("idx", "name", "up", "speed", "down", "up_mbps", "poe")} for p in ports]
        if kind == "gateway" and d.get("wan"):
            s.update(m=d["wan"]["down"], u=d["wan"]["up_mbps"], speed=d["wan"]["speed"] or None)
        elif ul:
            s.update(m=ul.get("down"), u=ul.get("up_mbps"), speed=ul.get("speed") or None)
        elif d.get("rate"):                          # no uplink UniFi knows of (a cable modem): its own counters, if it has them
            s.update(m=d["rate"]["down"], u=d["rate"]["up_mbps"])
        if kind == "switch" and d.get("poe_total"):
            s["poe"] = d["poe_total"]
        if not d.get("online"):
            s.update(m=0, u=0, down=True)
        out.append(s)


def _truenas(out):
    try:
        import truenas
        got = truenas.state()
    except Exception:
        return
    for t in (got or {}).get("servers") or []:
        if not isinstance(t, dict) or not t.get("id"):
            continue
        sysd = t.get("system") or {}
        name = t.get("label") or sysd.get("hostname") or "TrueNAS"
        bad_pools = [p.get("name") for p in t.get("pools") or [] if not p.get("healthy")]
        alerts = [a for a in t.get("alerts") or [] if a.get("level") in ("warn", "bad")]
        if t.get("ok") is False:
            lv, note = ("warn", "Off") if t.get("often_off") else ("bad", "Can't reach it")
        elif bad_pools:
            lv, note = "bad", f"Pool {bad_pools[0]} isn't healthy"
        elif alerts:
            lv, note = ("bad" if any(a["level"] == "bad" for a in alerts) else "warn"), f"{len(alerts)} alert{'s' if len(alerts) != 1 else ''}"
        else:
            lv, note = "ok", f"TrueNAS {sysd.get('version') or ''}".strip()
        out.append({"id": f"tn:{t['id']}", "item": f"tn:{t['id']}", "group": "TrueNAS", "name": name,
                    "short": name, "t": None, "kinds": ["server", "shelf", "other"],
                    "match": [w for w in {name.lower(), str(sysd.get("hostname") or "").lower()} if w], "status": lv,
                    "note": note, "up": _uptime(sysd.get("uptime"))})


def live():
    """{"sources": [...], "linked": {"ups", "vcenter", "unifi", "truenas"}, "errors": [...]} for the page."""
    out, errors = [], []
    st = _status()
    try:
        uf = unifistats.state()
    except Exception as e:      # never let one integration take the rack down
        uf, errors = {"linked": True, "devices": [], "clients": []}, [f"UniFi: {e}"]
    if uf.get("error"):
        errors.append(f"UniFi: {uf['error']}")
    try:
        u = _ups(out)
    except Exception as e:
        u, errors = None, errors + [f"UPS: {e}"]
    _hosts(out, st, uf)
    _unifi(out, uf)
    _truenas(out)
    return {"sources": out, "errors": errors,
            "linked": {"ups": bool(u), "vcenter": bool((st.get("vsphere") or {}).get("ok")), "unifi": bool(uf.get("linked")),
                       "truenas": any(s["id"].startswith("tn:") for s in out)}}
