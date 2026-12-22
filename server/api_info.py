"""The API's settings, the app's own version and web address, and requests for root (see selfupgrade.py).
Also the sign-in state shared by the request handlers."""
import json, os, re, secrets, tarfile, threading, time

import archive
import auth
import collect
import dns
import sites
import tailscale


BIND = os.environ.get("HOMELABMGR_BIND", "127.0.0.1")
PORT = int(os.environ.get("HOMELABMGR_PORT", "8088"))
# ---- web upgrades (see selfupgrade.py, which does the actual install as root)
UPGRADE_INBOX = os.environ.get("HOMELABMGR_UPGRADE_INBOX", os.path.join(collect.STATE_DIR, "upgrade"))
UPGRADE_OUT = os.environ.get("HOMELABMGR_UPGRADE_OUT", "/var/lib/homelabmgr-upgrade")
UPGRADE_MAX = 30 * 1024 * 1024
WEB_ROOT = os.environ.get("HOMELABMGR_WEB", "/var/www/homelabmgr")
CONF_FILE = os.environ.get("HOMELABMGR_CONF", "/etc/homelabmgr.conf")
VERSION_RE = archive.VERSION_RE

def _first_existing(*paths):
    return next((p for p in paths if os.path.exists(p)), paths[0])
VERSION_FILE = os.environ.get("HOMELABMGR_VERSION_FILE") or _first_existing(os.path.join(collect.HERE, "VERSION"), os.path.join(collect.HERE, "..", "VERSION"))
CHANGELOG_FILE = _first_existing(os.path.join(collect.HERE, "CHANGELOG.md"), os.path.join(collect.HERE, "..", "CHANGELOG.md"))

def _read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None

def current_version():
    v = (_read(VERSION_FILE) or "").strip()
    return v if VERSION_RE.match(v) else "unknown"

_runs_in = None


def runs_in():
    """Where the dashboard runs, for About: "LXC container", "VM (kvm)", "bare metal"… (asked once)."""
    global _runs_in
    if _runs_in is None:
        import subprocess
        def detect(*args):
            try:
                r = subprocess.run(["systemd-detect-virt", *args], capture_output=True, text=True, timeout=5)
                return r.stdout.strip() if r.returncode == 0 else "none"
            except (OSError, subprocess.SubprocessError):
                return ""
        cont, virt = detect("--container"), detect("--vm")
        _runs_in = f"{ {'lxc': 'LXC', 'docker': 'Docker', 'podman': 'Podman', 'systemd-nspawn': 'nspawn'}.get(cont, cont) } container" if cont not in ("", "none") else \
            f"VM ({ {'vmware': 'VMware', 'kvm': 'KVM', 'qemu': 'QEMU', 'microsoft': 'Hyper-V', 'oracle': 'VirtualBox'}.get(virt, virt) })" \
            if virt not in ("", "none") else "bare metal" if virt == "none" else ""
    return _runs_in


def changelog_for(version):
    """The CHANGELOG.md section for this version (plain text)."""
    m = re.search(r"^## " + re.escape(version) + r"\b.*?$(.*?)(?=^## |\Z)", _read(CHANGELOG_FILE) or "", re.M | re.S)
    return m.group(1).strip() if m else ""

def conf_value(key):
    """A setting from /etc/homelabmgr.conf (written by install.sh), or ""."""
    m = re.search(rf"^{key}=['\"]?([^'\"\n]*)", _read(CONF_FILE) or "", re.M)
    return m.group(1).strip() if m else ""

def server_names():
    return conf_value("SERVER_NAME").split()

def site_aliases_soon():
    """Give the Sites tab's sites their DNS aliases (in the background: it may log in to the DC)."""
    def run():
        try:
            if not os.path.exists(sites.SITES_FILE):
                return
            names = server_names()
            dns.sync_site_aliases(sites.load(), names[0] if names else "")
        except Exception as e:
            print("site aliases:", e, flush=True)
    threading.Thread(target=run, daemon=True).start()

def web_upgrade_enabled():
    return conf_value("ALLOW_WEB_UPGRADE")[:1].lower() == "y"

def https_info():
    """What the Settings page shows about HTTPS."""
    own = bool(conf_value("CERT_FILE") and conf_value("KEY_FILE"))
    return {"on": conf_value("HTTPS")[:1].lower() == "y", "own_cert": own,
            "ca": os.path.exists(os.path.join(WEB_ROOT, "homelabmgr-ca.crt")) and not own}

def _tail(path, nbytes):
    """The last nbytes of a file as text ("" if it's missing)."""
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.fstat(f.fileno()).st_size - nbytes))
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""

def _stamp(path):
    """A file's modification time and size, for an ETag ("0" when it's missing)."""
    try:
        st = os.stat(path)
        return f"{st.st_mtime_ns:x}.{st.st_size:x}"
    except OSError:
        return "0"

def _read_json(path, default):
    try:
        return json.loads(_read(path) or "")
    except ValueError:
        return default

def upgrade_state():
    st = _read_json(os.path.join(UPGRADE_OUT, "status.json"), {"state": "idle"})
    # an uploaded request that the root service hasn't picked up yet (Sites tab changes aside)
    req = _read_json(os.path.join(UPGRADE_INBOX, "request.json"), None)
    if isinstance(req, dict) and req.get("type") not in ("sites", "tailscale"):
        st = {"state": "queued", "id": req.get("id"), "to": req.get("version"), "frm": current_version()}
    return st, _tail(os.path.join(UPGRADE_OUT, "upgrade.log"), 12000)

def sites_state():
    """Where the last Sites tab change stands: idle, queued, running, done or failed."""
    st = _read_json(os.path.join(UPGRADE_OUT, "sites-status.json"), {"state": "idle"})
    req = _read_json(os.path.join(UPGRADE_INBOX, "request.json"), None)
    if isinstance(req, dict) and req.get("type") == "sites":
        st = dict(st, state="queued")
    if st.get("state") == "failed":
        st["log"] = _tail(os.path.join(UPGRADE_OUT, "sites.log"), 6000)
    return st

def sites_pending():
    """Saved changes that haven't reached nginx (the last apply failed or never got asked)."""
    st = sites_state()
    if st.get("state") in ("queued", "running"):
        return False
    try:
        changed = os.path.getmtime(sites.SITES_FILE)
    except OSError:
        return False
    try:        # the status file's own time: root writes it after reading sites.json
        applied = os.path.getmtime(os.path.join(UPGRADE_OUT, "sites-status.json"))
    except OSError:
        applied = 0
    return st.get("state") != "done" or changed > applied

def request_sites_apply(user):
    """Ask the root service to rewrite nginx from sites.json. One request covers any number
    of edits, since root reads the file as it is when it runs. Returns an error or None."""
    if not web_upgrade_enabled():
        return ("Changes from the web page are turned off, so nginx can't be updated. "
                "Run sudo ./install.sh --reconfigure to turn them on.")
    req = _read_json(os.path.join(UPGRADE_INBOX, "request.json"), None)
    if isinstance(req, dict):
        return None if req.get("type") == "sites" else "An upgrade or change is in progress; try again in a minute."
    os.makedirs(UPGRADE_INBOX, mode=0o700, exist_ok=True)
    tmp = os.path.join(UPGRADE_INBOX, ".request.tmp")
    with open(tmp, "w") as f:
        json.dump({"type": "sites", "id": secrets.token_hex(16), "by": user, "at": int(time.time())}, f)
    os.replace(tmp, os.path.join(UPGRADE_INBOX, "request.json"))   # wakes the root service
    return None

def request_root(req, user):
    """Ask the root service for something (see selfupgrade.py). Returns an error or None."""
    if not web_upgrade_enabled():
        return ("Changes from the web page are turned off. Run sudo ./install.sh --reconfigure on the "
                "dashboard's VM to turn them on.")
    if isinstance(_read_json(os.path.join(UPGRADE_INBOX, "request.json"), None), dict):
        return "Another change is in progress; try again in a minute."
    os.makedirs(UPGRADE_INBOX, mode=0o700, exist_ok=True)
    tmp = os.path.join(UPGRADE_INBOX, ".request.tmp")
    with open(tmp, "w") as f:
        json.dump(dict(req, id=secrets.token_hex(16), by=user, at=int(time.time())), f)
    os.replace(tmp, os.path.join(UPGRADE_INBOX, "request.json"))   # wakes the root service
    return None

def ip_forwarding():
    try:
        return open("/proc/sys/net/ipv4/ip_forward").read().strip() == "1"
    except OSError:
        return False

def tailscale_state():
    st = tailscale.status()
    job = _read_json(os.path.join(UPGRADE_OUT, "tailscale-status.json"), {})
    req = _read_json(os.path.join(UPGRADE_INBOX, "request.json"), None)
    if isinstance(req, dict) and req.get("type") == "tailscale":
        job = {"state": "queued", "action": req.get("action")}
    if job.get("state") == "failed":
        job["log"] = _tail(os.path.join(UPGRADE_OUT, "tailscale.log"), 4000)
    st.update(job=job, forwarding=ip_forwarding(), can_change=web_upgrade_enabled())
    return st

def unsigned_upgrades_allowed():
    """Root can allow upgrades not signed with the release key: ALLOW_UNSIGNED_UPGRADES='y' in /etc/homelabmgr.conf."""
    import nginxsite
    try:
        return nginxsite.read_conf(CONF_FILE).get("ALLOW_UNSIGNED_UPGRADES", "").lower() in ("y", "yes")
    except Exception:  # noqa
        return False


def queue_upgrade(tmp, user, sig=b""):
    """Hand a checked upgrade file (tmp, inside UPGRADE_INBOX) and its signature to the root service,
    which checks the signature again itself. Raises ValueError."""
    import releases
    try:
        to = archive.check(tmp)[1]
    except (tarfile.TarError, OSError, EOFError):
        raise ValueError("That file isn't a valid .tar.gz archive.")
    try:
        ok = bool(sig) and releases.verify(tmp, sig)
    except RuntimeError:
        ok = False
    if not ok and not unsigned_upgrades_allowed():
        raise ValueError("That file isn't signed with the release key. Choose the release's .tar.gz together "
                         "with its .tar.gz.sig (both are on its GitHub release page), or install from GitHub.")
    frm = current_version()
    sig_path = os.path.join(UPGRADE_INBOX, "pending.tar.gz.sig")
    if ok:
        with open(sig_path + ".tmp", "wb") as f:
            f.write(sig)
        os.replace(sig_path + ".tmp", sig_path)
    elif os.path.exists(sig_path):
        os.unlink(sig_path)
    os.replace(tmp, os.path.join(UPGRADE_INBOX, "pending.tar.gz"))
    rid = secrets.token_hex(16)
    req_tmp = os.path.join(UPGRADE_INBOX, ".request.tmp")
    with open(req_tmp, "w") as f:
        json.dump({"id": rid, "version": to, "by": user, "at": int(time.time())}, f)
    os.replace(req_tmp, os.path.join(UPGRADE_INBOX, "request.json"))   # wakes the root service
    kind = ("upgrade" if version_tuple(to) > version_tuple(frm) else
            "reinstall" if to == frm else "downgrade")
    return {"id": rid, "from": frm, "to": to, "kind": kind}

def version_tuple(v):
    return archive.version_key(v)
sessions = auth.Sessions()
request_ctx = threading.local()       # .user: who made the request being handled (for job history)
login_limit = auth.RateLimit(limit=5, window=300)
COOKIE = "homelabmgr_session"
setup_tokens = {}                # token -> expiry, for the manual setup download
SETUP_TOKEN_TTL = 1800
