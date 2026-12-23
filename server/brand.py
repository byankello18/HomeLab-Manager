"""
The app's name and logo as people see them (title bar, sign-in page, browser tab).
Changed in Settings → Appearance; the defaults are "HomeLab Manager" and web/logo.svg (with
web/logo-small.svg, a simpler drawing, for the top bar and the browser tab).
"""
import json, os, re, tempfile

import collect

BRAND_FILE = os.path.join(collect.STATE_DIR, "brand.json")
LOGO_FILE = os.path.join(collect.STATE_DIR, "brand-logo")
DEFAULT_NAME = "HomeLab Manager"
DEFAULT_LOGO_VERSION = "2"      # raise when web/logo.svg changes: browsers fetch it again, and app icons are remade
DEFAULT_LOGO = f"logo.svg?v={DEFAULT_LOGO_VERSION}"
DEFAULT_LOGO_SMALL = f"logo-small.svg?v={DEFAULT_LOGO_VERSION}"
MAX_LOGO = 1024 * 1024
MAX_NAME = 40
# the phone/desktop app icons (made by the page from the logo, so no image library is needed here)
APP_ICONS = {"192": 192, "512": 512, "m512": 512,      # m512: "maskable", with room for the phone to round it
             "badge": 96}                               # badge: the logo's outline, for the phone's status bar
ICONS_META = os.path.join(collect.STATE_DIR, "brand-icons.json")
BG = "#0e1115"

# picture formats a browser shows as an image and never runs as a page or script (so no SVG)
_TYPES = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF87a", "image/gif"),
          (b"GIF89a", "image/gif"))


def _write(path, data, mode=0o644):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".brand-")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def logo_type(data):
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return next((t for magic, t in _TYPES if data.startswith(magic)), None)


def name():
    try:
        with open(BRAND_FILE) as f:
            n = json.load(f).get("name")
        return n if isinstance(n, str) and n.strip() else DEFAULT_NAME
    except (OSError, ValueError, AttributeError):
        return DEFAULT_NAME


def logo_key():
    """Changes whenever the logo does: the uploaded logo's time, or the default logo's version."""
    try:
        return str(int(os.path.getmtime(LOGO_FILE)))
    except OSError:
        return "default-" + DEFAULT_LOGO_VERSION


def icons_from():
    """Which logo the app icons were made from (None: not made yet)."""
    try:
        with open(ICONS_META) as f:
            k = json.load(f).get("from")
        return k if isinstance(k, str) and all(os.path.exists(_icon_path(s)) for s in APP_ICONS) else None
    except (OSError, ValueError, AttributeError):
        return None


THEMES = ("default", "glass")      # Settings → Appearance → Theme
OPTIONAL_TABS = ("apps", "rack", "network")   # Settings → Appearance → Tabs: the ones that can be hidden


def _conf():
    try:
        with open(BRAND_FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def theme():
    t = _conf().get("theme")
    return t if t in THEMES else "default"


def set_theme(t):
    if t not in THEMES:
        raise ValueError("Unknown theme")
    _write(BRAND_FILE, json.dumps(dict(_conf(), theme=t)).encode())


def hidden_tabs():
    """The tabs hidden from the top bar. Hiding one only takes it off the bar: what's in it stays. Until someone
    picks, the Rack is hidden."""
    h = _conf().get("hidden_tabs")
    if isinstance(h, list):
        return [t for t in OPTIONAL_TABS if t in h]
    return ["rack"]


def set_hidden_tabs(tabs):
    if not isinstance(tabs, list) or not all(isinstance(t, str) and t in OPTIONAL_TABS for t in tabs):
        raise ValueError("Unknown tab")
    _write(BRAND_FILE, json.dumps(dict(_conf(), hidden_tabs=[t for t in OPTIONAL_TABS if t in tabs])).encode())


def get():
    """What the page needs: the name, the theme and where to load the logo from (changes when it does)."""
    key = logo_key()
    custom = not key.startswith("default")
    logo = f"/api/brand/logo?v={key}" if custom else DEFAULT_LOGO
    return {"name": name(), "logo": logo, "logo_small": logo if custom else DEFAULT_LOGO_SMALL, "custom_logo": custom,
            "default_name": DEFAULT_NAME,
            "logo_key": key, "icons_from": icons_from(), "theme": theme(), "hidden_tabs": hidden_tabs()}


def _icon_path(size):
    return os.path.join(collect.STATE_DIR, f"brand-icon-{size}.png")


def _png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def set_app_icon(size, data, made_from):
    """One app icon (a square PNG of the exact size) made from the logo `made_from`."""
    if size not in APP_ICONS:
        raise ValueError("bad size")
    px = APP_ICONS[size]
    if len(data) > 512 * 1024 or _png_size(data) != (px, px):
        raise ValueError(f"Expected a {px}x{px} PNG")
    if not re.fullmatch(r"default(-\d{1,4})?|\d{1,12}", made_from or ""):
        raise ValueError("bad request")
    _write(_icon_path(size), data)
    _write(ICONS_META, json.dumps({"from": made_from}).encode())


def app_icon(size):
    if size not in APP_ICONS:
        return None
    try:
        with open(_icon_path(size), "rb") as f:
            return f.read(512 * 1024)
    except OSError:
        return None


def manifest():
    """The web app manifest, so phones and computers can install the app (home screen icon, its own window)."""
    n = name()
    made = icons_from()
    if made:
        icons = [{"src": f"/api/brand/icon?s=192&v={made}", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                 {"src": f"/api/brand/icon?s=512&v={made}", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                 {"src": f"/api/brand/icon?s=m512&v={made}", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]
    else:
        icons = [{"src": "/" + DEFAULT_LOGO, "sizes": "any", "type": "image/svg+xml"}]
    return {"id": "/", "name": n, "short_name": n, "start_url": "/", "scope": "/", "display": "standalone",
            "background_color": BG, "theme_color": BG, "icons": icons}


def set_name(new):
    new = re.sub(r"\s+", " ", str(new or "")).strip()
    if not new:
        new = DEFAULT_NAME
    if len(new) > MAX_NAME or any(ord(c) < 32 for c in new):
        raise ValueError(f"Keep the name to {MAX_NAME} characters")
    _write(BRAND_FILE, json.dumps(dict(_conf(), name=new)).encode())


def set_logo(data):
    if not data:
        raise ValueError("That file is empty")
    if len(data) > MAX_LOGO:
        raise ValueError("Use a picture under 1 MB")
    if not logo_type(data):
        raise ValueError("Use a PNG, JPEG, GIF or WebP picture")
    _write(LOGO_FILE, data)


def reset_logo():
    try:
        os.remove(LOGO_FILE)
    except FileNotFoundError:
        pass


def logo():
    """(bytes, content type) of the uploaded logo, or None."""
    try:
        with open(LOGO_FILE, "rb") as f:
            data = f.read(MAX_LOGO + 1)
    except OSError:
        return None
    t = logo_type(data)
    return (data, t) if t else None
