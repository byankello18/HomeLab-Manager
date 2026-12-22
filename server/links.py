"""
The Home tab: your own links to everything in the homelab, shown as an icon grid,
grouped cards or tiles. Each link has a built-in icon and color, or an uploaded icon
(the page shrinks it to a small square before sending it).

Kept in links.json; uploaded icons in link-icons/<id>.
"""
import json, os, re, secrets, socket, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit

import brand, collect

LINKS_FILE = os.path.join(collect.STATE_DIR, "links.json")
ICON_DIR = os.path.join(collect.STATE_DIR, "link-icons")
MAX_ICON = 300 * 1024
MAX_LINKS, MAX_GROUPS, MAX_NAME, MAX_URL = 200, 30, 40, 500
LAYOUTS = ("icons", "groups", "tiles")
# must match GLYPHS in web/js/home.js
GLYPHS = ("server", "storage", "network", "globe", "shield", "lock", "play", "music", "photo", "camera",
          "home", "download", "cloud", "book", "chart", "sun", "printer", "chat", "terminal", "power",
          "film", "tv", "game", "key", "mail", "calendar", "code", "box", "cpu", "bolt")
DEFAULT_COLOR = "#3a7bd5"
ID_RE = re.compile(r"^[0-9a-f]{12}$")
_lock = threading.Lock()


def _blank():
    return {"layout": "icons", "status": True, "new_tab": True, "groups": [], "links": []}


def _read():
    try:
        with open(LINKS_FILE) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return _blank()
    if not isinstance(d, dict):
        return _blank()
    out = _blank()
    out["layout"] = d.get("layout") if d.get("layout") in LAYOUTS else "icons"
    out["status"] = d.get("status") is not False
    out["new_tab"] = d.get("new_tab") is not False
    out["groups"] = [g for g in d.get("groups") or [] if isinstance(g, dict) and ID_RE.match(str(g.get("id", "")))]
    gids = {g["id"] for g in out["groups"]}
    out["links"] = [dict(x, group=x.get("group") if x.get("group") in gids else "")
                    for x in d.get("links") or [] if isinstance(x, dict) and ID_RE.match(str(x.get("id", "")))]
    return out


def _write(d):
    os.makedirs(os.path.dirname(LINKS_FILE), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(LINKS_FILE), prefix=".links-")
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, LINKS_FILE)


def _icon_path(lid):
    return os.path.join(ICON_DIR, lid)


def get():
    """Everything the page needs; uploaded icons as URLs that change when the picture does."""
    d = _read()
    for x in d["links"]:
        try:
            x["icon_url"] = f"/api/links/icon?id={x['id']}&v={int(os.path.getmtime(_icon_path(x['id'])))}"
        except OSError:
            x["icon_url"] = None
    d["glyphs"] = list(GLYPHS)
    return d


def _name(v, what):
    v = re.sub(r"\s+", " ", str(v or "")).strip()
    if not v:
        raise ValueError(f"Give the {what} a name")
    if len(v) > MAX_NAME or any(ord(c) < 32 for c in v):
        raise ValueError(f"Keep the name to {MAX_NAME} characters")
    return v


def clean_url(v):
    """https://server.example.lan, 192.168.1.50:8080 or server.example.lan/admin; no scheme means http://."""
    v = str(v or "").strip()
    if not v:
        raise ValueError("Enter the address to open")
    if not re.match(r"^[a-z][a-z0-9+.-]*://", v, re.I):
        if re.match(r"^[a-z][a-z0-9+.-]*:(?!\d)", v, re.I):      # mailto:, javascript: and the like
            raise ValueError("Use an http:// or https:// address")
        v = "http://" + v
    u = urlsplit(v)
    if u.scheme.lower() not in ("http", "https") or not u.hostname:
        raise ValueError("Use an http:// or https:// address")
    try:
        u.port
    except ValueError:
        raise ValueError("That port isn't a number")
    if len(v) > MAX_URL or re.search(r"[\s<>\"]", v):
        raise ValueError("That address isn't valid")
    return v


def save_link(entry):
    """Add (no id) or change a link. Returns the saved link."""
    if not isinstance(entry, dict):
        raise ValueError("bad request")
    with _lock:
        d = _read()
        lid = str(entry.get("id") or "")
        old = next((x for x in d["links"] if x["id"] == lid), None)
        if lid and not old:
            raise ValueError("That link no longer exists")
        if not old and len(d["links"]) >= MAX_LINKS:
            raise ValueError(f"That's the most links the page holds ({MAX_LINKS})")
        color = str(entry.get("color") or DEFAULT_COLOR).lower()
        group = str(entry.get("group") or "")
        link = {"id": lid or secrets.token_hex(6), "name": _name(entry.get("name"), "link"),
                "url": clean_url(entry.get("url")),
                "glyph": entry.get("glyph") if entry.get("glyph") in GLYPHS else "globe",
                "color": color if re.fullmatch(r"#[0-9a-f]{6}", color) else DEFAULT_COLOR,
                "group": group if group in {g["id"] for g in d["groups"]} else "",
                "pinned": entry.get("pinned") is True,
                # website monitoring (webmon.py): on unless switched off; kept as it was when not sent
                "monitor": (entry["monitor"] is not False) if "monitor" in entry else (old or {}).get("monitor", True) is not False}
        if old:
            d["links"] = [link if x["id"] == lid else x for x in d["links"]]
        else:
            d["links"].append(link)
        _write(d)
    if entry.get("remove_icon"):
        remove_icon(link["id"])
    return link


def delete_link(lid):
    with _lock:
        d = _read()
        d["links"] = [x for x in d["links"] if x["id"] != lid]
        _write(d)
    remove_icon(lid)


def arrange(order):
    """The links' new order and groups after a drag: [{id, group}, ...]. Links not named keep
    their place at the end."""
    if not isinstance(order, list):
        raise ValueError("bad request")
    with _lock:
        d = _read()
        gids = {g["id"] for g in d["groups"]}
        by_id = {x["id"]: x for x in d["links"]}
        out = []
        for o in order:
            x = by_id.pop(str((o or {}).get("id") or ""), None) if isinstance(o, dict) else None
            if x:
                g = str(o.get("group") or "")
                out.append(dict(x, group=g if g in gids else ""))
        d["links"] = out + [x for x in d["links"] if x["id"] in by_id]
        _write(d)


def save_group(entry):
    if not isinstance(entry, dict):
        raise ValueError("bad request")
    with _lock:
        d = _read()
        gid = str(entry.get("id") or "")
        name = _name(entry.get("name"), "group")
        if gid:
            if not any(g["id"] == gid for g in d["groups"]):
                raise ValueError("That group no longer exists")
            d["groups"] = [dict(g, name=name) if g["id"] == gid else g for g in d["groups"]]
        else:
            if len(d["groups"]) >= MAX_GROUPS:
                raise ValueError(f"That's the most groups the page holds ({MAX_GROUPS})")
            gid = secrets.token_hex(6)
            d["groups"].append({"id": gid, "name": name})
        _write(d)
    return gid


def delete_group(gid):
    """The group's links stay, under Other."""
    with _lock:
        d = _read()
        d["groups"] = [g for g in d["groups"] if g["id"] != gid]
        d["links"] = [dict(x, group="") if x.get("group") == gid else x for x in d["links"]]
        _write(d)


def order_groups(ids):
    if not isinstance(ids, list):
        raise ValueError("bad request")
    with _lock:
        d = _read()
        by_id = {g["id"]: g for g in d["groups"]}
        out = [by_id.pop(str(i)) for i in ids if str(i) in by_id]
        d["groups"] = out + list(by_id.values())
        _write(d)


def set_options(body):
    with _lock:
        d = _read()
        if "layout" in body:
            if body["layout"] not in LAYOUTS:
                raise ValueError("bad request")
            d["layout"] = body["layout"]
        for k in ("status", "new_tab"):
            if k in body:
                d[k] = body[k] is True
        _write(d)


def set_icon(lid, data):
    if not any(x["id"] == lid for x in _read()["links"]):
        raise ValueError("That link no longer exists")
    if not data:
        raise ValueError("That file is empty")
    if len(data) > MAX_ICON:
        raise ValueError("That picture is too big")
    if not brand.logo_type(data):
        raise ValueError("Use a picture (PNG, JPEG, GIF or WebP)")
    os.makedirs(ICON_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ICON_DIR, prefix=".icon-")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(tmp, 0o644)
    os.replace(tmp, _icon_path(lid))


def remove_icon(lid):
    if ID_RE.match(lid or ""):
        try:
            os.remove(_icon_path(lid))
        except FileNotFoundError:
            pass


def icon(lid):
    if not ID_RE.match(lid or ""):
        return None
    try:
        with open(_icon_path(lid), "rb") as f:
            data = f.read(MAX_ICON + 1)
    except OSError:
        return None
    t = brand.logo_type(data)
    return (data, t) if t else None


def icon_files():
    """{"link-icons/<id>": path} for the backup."""
    try:
        return {f"link-icons/{n}": os.path.join(ICON_DIR, n) for n in os.listdir(ICON_DIR) if ID_RE.match(n)}
    except OSError:
        return {}


# ---- is each link answering? (a TCP connection to its host and port, cached briefly)
_status, _status_at = {}, 0.0
_status_lock = threading.Lock()


def _target(url):
    u = urlsplit(url)
    return u.hostname, u.port or (443 if u.scheme == "https" else 80)


def status():
    """{link id: answering?}. A monitored link uses the website check's verdict (webmon.py); the others
    get a quick connection to their host and port."""
    import webmon
    web = webmon.state()
    out = dict(_tcp_status())
    for lid, r in web.items():
        if lid in out:
            out[lid] = bool(r.get("up"))
    return out


_refreshing = False


def _tcp_status():
    """The last result straight away; when it's over 20 seconds old a fresh check runs in the background
    (so the Apps tab never waits on it). Only the very first check, or one after a link changed, waits."""
    global _refreshing
    if _status_at and time.time() - _status_at >= 20 and not _refreshing:
        _refreshing = True
        threading.Thread(target=_tcp_refresh, daemon=True).start()
    if _status_at:
        return dict(_status)
    return _tcp_refresh()


def _tcp_refresh():
    global _status, _status_at, _refreshing
    with _status_lock:
        if _status_at and time.time() - _status_at < 20:      # another request just did it while we waited
            _refreshing = False
            return dict(_status)
        lst = _read()["links"]

        def one(x):
            try:
                with socket.create_connection(_target(x["url"]), timeout=2):
                    return True
            except (OSError, ValueError):
                return False
        with ThreadPoolExecutor(max_workers=16) as ex:
            _status = dict(zip([x["id"] for x in lst], ex.map(one, lst))) if lst else {}
        _status_at = time.time()
        _refreshing = False
        return dict(_status)


def warm():
    """Check the links once in the background when the dashboard starts, so the first visit has dots."""
    threading.Thread(target=_tcp_refresh, daemon=True).start()


def forget_status():
    global _status_at
    _status_at = 0.0
