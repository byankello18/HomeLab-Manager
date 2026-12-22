"""Plex: what's playing on a Plex Media Server, who's watching, and a week of playback for the weekly summary.

plex.json (mode 600) keeps {"url": "http://192.168.1.20:32400", "token": "...", "verify": false, "vm": "<the
Servers tab's key for the VM Plex runs on: its host name, or vc:<id>>", "client_id": "..."}. The token comes from
signing in with Plex (a PIN approved on plex.tv), so the dashboard is its own entry in Plex's Authorized Devices
and can be removed there. It never goes back to the page.

A background thread asks the server's own API (/status/sessions, on your network) every 30 seconds, and the page
can ask for a fresher answer while Now Playing is on screen. Each play is recorded in plex-plays.json (kept 60
days): who, what, on which device, how long it actually played (paused time doesn't count), and whether it was
played directly, direct streamed (repackaged) or transcoded. Posters come through /api/plex/thumb, so the token
stays here."""
import json, os, re, secrets, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
from collections import OrderedDict

import collect
import tlsctx

CONF_FILE = os.path.join(collect.STATE_DIR, "plex.json")
PLAYS_FILE = os.path.join(collect.STATE_DIR, "plex-plays.json")
EVERY = 30                  # seconds between background checks
FRESH = 8                   # the page's answer is at most this old
KEEP_DAYS = 60
MIN_PLAY = 60               # shorter than this (seconds actually played) isn't a play
PLEXTV = os.environ.get("HOMELABMGR_PLEXTV", "https://plex.tv")           # (the tests point these at a fake)
PLEXAUTH = os.environ.get("HOMELABMGR_PLEXAUTH", "https://app.plex.tv/auth")
THUMB_RE = re.compile(r"^/library/metadata/\d+/(thumb|art)/\d+$")

_lock = threading.Lock()            # the state and the plays
_poll_lock = threading.Lock()       # one request to Plex at a time
_state = {"configured": False}
_open = {}                          # play id -> play being recorded
_plays = None
_last_write = 0
_thumbs = OrderedDict()             # (path, width) -> bytes, a few dozen small posters
_started = False


class PlexError(Exception):
    pass


# ---------------------------------------------------------------- settings
def load():
    try:
        with open(CONF_FILE) as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_json(path, obj, mode):
    os.makedirs(collect.STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=collect.STATE_DIR, prefix=".plex-")
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def public():
    c = load()
    return {"url": c.get("url", ""), "verify": bool(c.get("verify")), "vm": c.get("vm", ""),
            "signed_in": bool(c.get("token")), "configured": bool(c.get("url") and c.get("token"))}


def _client_id(c=None):
    """This dashboard's own Plex client id: made once, so its sign-in shows as one entry in Authorized Devices."""
    c = c if c is not None else load()
    if not re.match(r"^[a-f0-9]{32}$", str(c.get("client_id") or "")):
        c["client_id"] = secrets.token_hex(16)
        _write_json(CONF_FILE, c, 0o600)
    return c["client_id"]


def _product():
    try:
        import brand
        return (brand.get().get("name") or "HomeLab Manager")[:60]
    except Exception:
        return "HomeLab Manager"


def clean(body):
    url = str(body.get("url") or "").strip().rstrip("/")
    if url and "://" not in url:
        url = "http://" + url
    u = urllib.parse.urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname or u.path not in ("", "/") or u.query or u.username:
        raise ValueError("Enter the Plex server's address, like http://192.168.1.20:32400")
    if not u.port and not re.search(r":\d+$", u.netloc):
        url += ":32400"
    vm = str(body.get("vm") or "").strip()
    if len(vm) > 255 or any(ch in vm for ch in "\r\n<>\""):
        raise ValueError("That VM can't be used")
    return {"url": url, "verify": bool(body.get("verify")) and url.startswith("https"), "vm": vm}


def save(body):
    """Change the address or the VM, keeping the sign-in."""
    old = load()
    if not old.get("token"):
        raise ValueError("Sign in with Plex first")
    c = dict(old, **clean(body))
    info = Client(c).identity()          # refuses an address that isn't this account's Plex server
    _write_json(CONF_FILE, c, 0o600)
    with _lock:
        _state.clear()
        _state.update(configured=True)
    threading.Thread(target=poll, daemon=True).start()
    return dict(public(), server=info)


def test(body):
    old = load()
    if not old.get("token"):
        raise ValueError("Sign in with Plex first")
    return Client(dict(old, **clean(body))).identity()


def remove():
    c = load()
    keep = {"client_id": c["client_id"]} if c.get("client_id") else None
    if keep:
        _write_json(CONF_FILE, keep, 0o600)
    else:
        try:
            os.remove(CONF_FILE)
        except FileNotFoundError:
            pass
    with _lock:
        _state.clear()
        _state.update(configured=False)
        _open.clear()
    return public()


# ---------------------------------------------------------------- signing in with Plex (a PIN that you approve on plex.tv)
_pin = {}


def _plextv(method, path, data=None):
    req = urllib.request.Request(PLEXTV + path, method=method, data=urllib.parse.urlencode(data).encode() if data else None, headers={
        "Accept": "application/json", "X-Plex-Product": _product(), "X-Plex-Client-Identifier": _client_id(),
        "X-Plex-Device-Name": _product(), "X-Plex-Platform": "Web"})
    try:
        with urllib.request.urlopen(req, timeout=15, context=tlsctx.verified() if PLEXTV.startswith("https") else None) as r:
            return json.loads(r.read(1 << 20) or b"{}")
    except urllib.error.HTTPError as e:
        raise PlexError(f"plex.tv answered HTTP {e.code}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise PlexError(f"Can't reach plex.tv: {getattr(getattr(e, 'reason', None), 'strerror', None) or getattr(e, 'reason', None) or e}") from None


def signin(body):
    """Start a sign-in: returns the plex.tv page to open. The address and VM are checked and kept for when it's done."""
    want = clean(body)
    p = _plextv("POST", "/api/v2/pins", {"strong": "true"})
    if not p.get("id") or not p.get("code"):
        raise PlexError("plex.tv didn't give a sign-in code")
    with _lock:
        _pin.clear()
        _pin.update(id=int(p["id"]), code=str(p["code"]), at=time.time(), want=want)
    q = urllib.parse.urlencode({"clientID": _client_id(), "code": p["code"], "context[device][product]": _product()})
    return {"link": f"{PLEXAUTH}#?{q}", "expires": 600}


def signin_check():
    """Has the sign-in been approved? When it has, the token is checked against the Plex server and saved."""
    with _lock:
        pin = dict(_pin)
    if not pin:
        return {"state": "none"}
    if time.time() - pin["at"] > 600:
        with _lock:
            _pin.clear()
        return {"state": "expired"}
    p = _plextv("GET", f"/api/v2/pins/{pin['id']}?" + urllib.parse.urlencode({"code": pin["code"]}))
    token = p.get("authToken")
    if not token:
        return {"state": "waiting"}
    with _lock:
        _pin.clear()
    c = dict(load(), **pin["want"], token=str(token))
    try:
        info = Client(c).identity()
    except PlexError as e:
        return {"state": "failed", "error": f"Signed in, but couldn't use the Plex server: {e}"}
    _write_json(CONF_FILE, c, 0o600)
    with _lock:
        _state.clear()
        _state.update(configured=True)
    threading.Thread(target=poll, daemon=True).start()
    return {"state": "done", "server": info, "conf": public()}


# ---------------------------------------------------------------- talking to Plex
class Client:
    def __init__(self, c):
        self.base, self.token, self.client_id = c["url"].rstrip("/"), c["token"], c.get("client_id") or "homelabmgr"
        self.ctx = tlsctx.for_(c.get("verify")) if self.base.startswith("https") else None

    def get(self, path, accept="application/json", timeout=10):
        req = urllib.request.Request(self.base + path, headers={
            "Accept": accept, "X-Plex-Token": self.token, "X-Plex-Product": _product(),
            "X-Plex-Client-Identifier": self.client_id})
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self.ctx) as r:
                return r.read(8 << 20), r.headers.get("Content-Type", "")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise PlexError("Plex refused the token") from None
            raise PlexError(f"Plex answered HTTP {e.code}") from None
        except urllib.error.URLError as e:
            r = e.reason
            if "CERTIFICATE_VERIFY_FAILED" in str(r):
                raise PlexError("Its certificate isn't trusted (turn off Check certificate)") from None
            raise PlexError(f"Can't reach it: {getattr(r, 'strerror', None) or r}") from None
        except (TimeoutError, OSError) as e:
            raise PlexError(f"Can't reach it: {getattr(e, 'strerror', None) or e or 'timed out'}") from None

    def json(self, path):
        raw, _ = self.get(path)
        try:
            return json.loads(raw).get("MediaContainer") or {}
        except (ValueError, AttributeError):
            raise PlexError("That doesn't answer like a Plex server") from None

    def identity(self):
        mc = self.json("/")                  # needs the token; /identity alone wouldn't check it
        if not mc.get("machineIdentifier"):
            raise PlexError("That doesn't answer like a Plex server")
        return {"name": mc.get("friendlyName") or "Plex", "version": str(mc.get("version") or "").split("-")[0],
                "platform": mc.get("platform") or ""}


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _session(m):
    """One stream, as the page shows it."""
    kind = m.get("type") or ""
    if kind == "episode":
        show, title = m.get("grandparentTitle") or "", m.get("title") or ""
        s, e = m.get("parentIndex"), m.get("index")
        sub = " · ".join(x for x in (f"S{s} E{e}" if s is not None and e is not None else "", title) if x)
        name, thumb = show or title, m.get("grandparentThumb") or m.get("parentThumb") or m.get("thumb")
    elif kind == "track":
        name = m.get("title") or ""
        sub = " · ".join(x for x in (m.get("grandparentTitle"), m.get("parentTitle")) if x)
        thumb = m.get("parentThumb") or m.get("thumb")
    else:
        name, sub = m.get("title") or "", str(m.get("year") or "")
        thumb = m.get("thumb")
    user, player, sess = m.get("User") or {}, m.get("Player") or {}, m.get("Session") or {}
    media = next((x for x in (m.get("Media") or []) if x.get("selected")), (m.get("Media") or [{}])[0]) or {}
    tc = m.get("TranscodeSession") or {}
    if tc and (tc.get("videoDecision") == "transcode" or (kind == "track" and tc.get("audioDecision") == "transcode")):
        decision = "transcode"
    elif tc:
        decision = "direct stream"
    else:
        decision = "direct play"
    hw = bool(tc.get("transcodeHwEncoding") or tc.get("transcodeHwDecoding") or tc.get("transcodeHwFullPipeline"))
    res = str(media.get("videoResolution") or "")
    res = "4K" if res.lower() == "4k" else (res + "p" if res.isdigit() else res.upper() if res else "")
    dur, pos = _num(m.get("duration")) or 0, _num(m.get("viewOffset")) or 0
    reason = ""
    if decision == "transcode":
        src, dst = str(tc.get("sourceVideoCodec") or "").upper(), str(tc.get("videoCodec") or "").upper()
        if src and dst and src != dst:
            reason = f"{src} → {dst}"
        elif tc.get("videoDecision") == "transcode":
            reason = "quality"
    return {"id": str(m.get("sessionKey") or sess.get("id") or ""), "key": str(m.get("ratingKey") or ""),
            "kind": kind, "name": name, "sub": sub, "thumb": thumb if isinstance(thumb, str) and THUMB_RE.match(thumb) else "",
            "user": user.get("title") or "Someone", "device": player.get("title") or player.get("product") or "",
            "product": player.get("product") or "", "state": player.get("state") or "playing",
            "local": player.get("local") is not False and sess.get("location") != "wan",
            "pos": int(pos / 1000), "duration": int(dur / 1000), "decision": decision, "hw": hw, "reason": reason,
            "res": res, "bandwidth": int(_num(sess.get("bandwidth")) or 0)}


# ---------------------------------------------------------------- polling and recording plays
def poll():
    c = load()
    if not (c.get("url") and c.get("token")):
        with _lock:
            _state.clear()
            _state.update(configured=False)
        return
    if not _poll_lock.acquire(blocking=False):
        return
    try:
        cl = Client(c)
        try:
            if not _state.get("server") or time.time() - _state.get("server_at", 0) > 3600:
                server = cl.identity()
                with _lock:
                    _state.update(server=server, server_at=time.time())
            mc = cl.json("/status/sessions")
            sessions = [_session(m) for m in (mc.get("Metadata") or []) if isinstance(m, dict)]
            with _lock:
                _state.update(configured=True, ok=True, error="", at=int(time.time()), sessions=sessions)
            _record(sessions)
        except PlexError as e:
            with _lock:
                _state.update(configured=True, ok=False, error=str(e), at=int(time.time()), sessions=[])
            _record([])
    finally:
        _poll_lock.release()


def _load_plays():
    global _plays
    if _plays is None:
        try:
            with open(PLAYS_FILE) as f:
                d = json.load(f)
            _plays = d if isinstance(d, dict) and isinstance(d.get("plays"), list) else {"plays": [], "peaks": {}}
        except (OSError, ValueError):
            _plays = {"plays": [], "peaks": {}}
        _plays.setdefault("peaks", {})
    return _plays


def _record(sessions, now=None):
    """Add the time since the last check to each stream that's playing; a stream that's gone is a finished play."""
    global _last_write
    now = now or time.time()
    with _lock:
        d = _load_plays()
        changed = False
        seen = set()
        for s in sessions:
            pid = f"{s['id']}:{s['key']}:{s['user']}"
            seen.add(pid)
            p = _open.get(pid)
            if not p:
                # carry on a play from before a restart rather than counting it twice
                p = next((x for x in reversed(d["plays"][-50:]) if x.get("id") == pid and now - x.get("end", 0) < 600), None)
                if not p:
                    p = {"id": pid, "at": int(now), "end": int(now), "secs": 0, "user": s["user"], "kind": s["kind"],
                         "name": s["name"], "sub": s["sub"], "device": s["device"], "decision": s["decision"],
                         "reason": s["reason"], "res": s["res"], "local": s["local"]}
                    d["plays"].append(p)
                p["_t"] = now
                _open[pid] = p
                changed = True
            if s["state"] == "playing":
                p["secs"] = int(p["secs"] + min(now - p.get("_t", now), EVERY * 3))
            if s["decision"] == "transcode" and p.get("decision") != "transcode":
                p.update(decision="transcode", reason=s["reason"])     # it counts as a transcode if it ever was one
            p["_t"], p["end"] = now, int(now)
        for pid in [k for k in _open if k not in seen]:
            _open.pop(pid).pop("_t", None)
            changed = True
        day = time.strftime("%Y-%m-%d", time.localtime(now))
        playing = sum(1 for s in sessions if s["state"] == "playing")
        if playing > d["peaks"].get(day, 0):
            d["peaks"][day] = playing
            changed = True
        if changed or now - _last_write >= 300:
            cut = now - KEEP_DAYS * 86400
            d["plays"] = [p for p in d["plays"] if p.get("end", 0) >= cut and (p.get("secs", 0) >= MIN_PLAY or p["id"] in _open)]
            keep = time.strftime("%Y-%m-%d", time.localtime(cut))
            d["peaks"] = {k: v for k, v in d["peaks"].items() if k >= keep}
            _write_json(PLAYS_FILE, {"plays": [{k: v for k, v in p.items() if k != "_t"} for p in d["plays"]], "peaks": d["peaks"]}, 0o640)
            _last_write = now


def state(fresh=False):
    """What's playing now. fresh: the page is showing it, so the answer should be at most FRESH seconds old."""
    if fresh and time.time() - (_state.get("at") or 0) > FRESH:
        poll()
    c = load()
    with _lock:
        out = {k: v for k, v in _state.items() if k != "server_at"}
    out.update(configured=bool(c.get("url") and c.get("token")), vm=c.get("vm", ""))
    return out


def thumb(path, width=160):
    """A small poster from Plex (the page can't ask Plex itself: that would need the token)."""
    if not THUMB_RE.match(path or ""):
        return None
    width = max(60, min(400, int(width)))
    k = (path, width)
    with _lock:
        if k in _thumbs:
            _thumbs.move_to_end(k)
            return _thumbs[k]
    c = load()
    if not c.get("token"):
        return None
    q = urllib.parse.urlencode({"width": width, "height": int(width * 1.5), "minSize": 1, "upscale": 1, "url": path})
    try:
        raw, ctype = Client(c).get(f"/photo/:/transcode?{q}", accept="image/*", timeout=8)
    except PlexError:
        return None
    if not ctype.startswith("image/") or len(raw) > 512 * 1024:
        return None
    with _lock:
        _thumbs[k] = (raw, ctype.split(";")[0])
        while len(_thumbs) > 40:
            _thumbs.popitem(last=False)
    return _thumbs[k]


# ---------------------------------------------------------------- the week, for the weekly summary
def week(start, end):
    """Playback between start and end: None if Plex isn't set up or nothing played."""
    if not public()["configured"]:
        return None
    with _lock:
        d = _load_plays()
        plays = [dict(p) for p in d["plays"] if p.get("secs", 0) >= MIN_PLAY and start <= p.get("end", 0) and p.get("at", 0) < end]
        peaks = [v for k, v in d["peaks"].items()
                 if time.strftime("%Y-%m-%d", time.localtime(start)) <= k <= time.strftime("%Y-%m-%d", time.localtime(end))]
    if not plays:
        return None
    users, titles, devices = {}, {}, {}
    for p in plays:
        u = users.setdefault(p["user"], {"name": p["user"], "secs": 0, "plays": 0})
        u["secs"] += p["secs"]; u["plays"] += 1
        t = titles.setdefault((p["kind"] == "episode", p["name"]), {"name": p["name"], "secs": 0, "plays": 0, "kind": p["kind"]})
        t["secs"] += p["secs"]; t["plays"] += 1
        if p["decision"] == "transcode":
            dv = devices.setdefault(f"{p['device']}|{p['user']}", {"device": p["device"] or "a device", "user": p["user"], "n": 0, "reasons": set()})
            dv["n"] += 1
            if p.get("reason"):
                dv["reasons"].add(p["reason"])
    n = len(plays)
    by = lambda k: sum(1 for p in plays if p["decision"] == k)
    return {"secs": sum(p["secs"] for p in plays), "plays": n, "users": sorted(users.values(), key=lambda u: -u["secs"]),
            "titles": sorted(titles.values(), key=lambda t: (-t["secs"], t["name"]))[:5],
            "direct_play": by("direct play"), "direct_stream": by("direct stream"), "transcode": by("transcode"),
            "remote": sum(1 for p in plays if not p.get("local", True)),
            "transcodes": [dict(v, reasons=sorted(v["reasons"])) for v in sorted(devices.values(), key=lambda v: -v["n"])][:5],
            "peak": max(peaks) if peaks else None}


def start():
    global _started
    if _started:
        return
    _started = True

    def loop():
        while True:
            try:
                poll()
            except Exception:
                pass
            time.sleep(EVERY)
    threading.Thread(target=loop, daemon=True, name="plex").start()
