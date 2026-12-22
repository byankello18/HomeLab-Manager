"""Automatic backups (Settings → Backup): the same encrypted file as Download backup, made on a
schedule and copied to an SMB share, like a folder on a TrueNAS. Older copies beyond "keep" are
deleted from that folder; only files this makes (homelabmgr-backup-YYYY-MM-DD-HHMM.bin) are touched.

It talks to the share with smbclient (install.sh installs it). The password goes to smbclient in a
private auth file, never on its command line.

Settings in autobackup.json (mode 600, since it runs unattended it keeps the passphrase):
  {"enabled": true, "path": "//nas.example.lan/backups/homelab", "username": "...", "password": "...",
   "domain": "", "passphrase": "...", "every": "daily" | "weekly", "day": 0-6 (Monday 0), "at": "03:15",
   "keep": 14}
Its last run is in autobackup-state.json; a failed or overdue backup is an alert (Backups)."""
import json, os, re, subprocess, tempfile, threading, time

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
CONF_FILE = os.path.join(STATE_DIR, "autobackup.json")
STATE_FILE = os.path.join(STATE_DIR, "autobackup-state.json")
SMBCLIENT = os.environ.get("HOMELABMGR_SMBCLIENT", "smbclient")
NAME_RE = re.compile(r"\bhomelabmgr-backup-\d{4}-\d{2}-\d{2}-\d{4}\.bin\b")
HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9.-]{0,252})$")
PART_RE = re.compile(r"^[^\x00-\x1f\"*:<>?|\\/;]{1,120}$")
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

_lock = threading.Lock()
_run_lock = threading.Lock()
_wake = threading.Event()
_started = False
DEFAULTS = {"enabled": False, "path": "", "username": "", "password": "", "domain": "", "passphrase": "",
            "every": "daily", "day": 6, "at": "03:15", "keep": 14}


# ---------------------------------------------------------------- settings
def load_conf():
    try:
        with open(CONF_FILE) as f:
            c = json.load(f)
        if isinstance(c, dict):
            return {**DEFAULTS, **{k: c[k] for k in DEFAULTS if k in c}}
    except (OSError, ValueError):
        pass
    return dict(DEFAULTS)


def public_conf(c=None):
    c = c or load_conf()
    out = {k: c[k] for k in ("enabled", "path", "username", "domain", "every", "day", "at", "keep")}
    out.update(has_password=bool(c["password"]), has_passphrase=bool(c["passphrase"]))
    return out


def split_path(path):
    """'//nas/share/a/b', '\\\\nas\\share\\a', 'smb://nas/share/a' -> ('nas', 'share', ['a', 'b'])"""
    p = re.sub(r"^smb:", "", str(path or "").strip(), flags=re.I).replace("\\", "/").strip("/")
    parts = [x for x in p.split("/") if x]
    if len(parts) < 2:
        raise ValueError("Enter the share like //nas.example.lan/backups or //nas.example.lan/backups/homelab")
    host, share, folder = parts[0], parts[1], parts[2:]
    if not HOST_RE.match(host):
        raise ValueError("The server name in the share path can't be used")
    for x in [share] + folder:
        if not PART_RE.match(x) or x in (".", ".."):
            raise ValueError(f"\"{x}\" can't be used in the share path")
    return host, share, folder


def clean(body, old=None):
    old = old or load_conf()
    c = dict(old)
    c["enabled"] = body.get("enabled") is True
    path = str(body.get("path") or "").strip()
    if path or c["enabled"]:
        host, share, folder = split_path(path)
        path = "//" + "/".join([host, share] + folder)
    c["path"] = path
    user = str(body.get("username") or "").strip()
    if len(user) > 100 or re.search(r"[\x00-\x1f]", user):
        raise ValueError("That username can't be used")
    dom = str(body.get("domain") or "").strip()
    if len(dom) > 100 or not re.match(r"^[A-Za-z0-9._-]*$", dom):
        raise ValueError("That domain can't be used")
    if (path, user, dom) != (old["path"], old["username"], old["domain"]) and not body.get("password"):
        if old["password"] and (path.split("/")[2:3] != old["path"].split("/")[2:3] or user != old["username"]):
            c["password"] = ""          # a different server or account needs its own password
    c["username"], c["domain"] = user, dom
    pw = body.get("password")
    if isinstance(pw, str) and pw:
        if len(pw) > 256 or "\n" in pw:
            raise ValueError("That password can't be used")
        c["password"] = pw
    pp = body.get("passphrase")
    if isinstance(pp, str) and pp:
        if len(pp) < 8:
            raise ValueError("Use a passphrase of at least 8 characters")
        c["passphrase"] = pp
    c["every"] = "weekly" if body.get("every") == "weekly" else "daily"
    try:
        c["day"] = min(6, max(0, int(body.get("day", c["day"]))))
        c["keep"] = min(365, max(1, int(body.get("keep", c["keep"]))))
    except (TypeError, ValueError):
        raise ValueError("Keep should be a number of backups")
    at = str(body.get("at") or c["at"])
    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", at):
        raise ValueError("Set the time like 03:15")
    c["at"] = at
    if c["enabled"]:
        if not c["username"] or not c["password"]:
            raise ValueError("Enter the username and password for the share")
        if not c["passphrase"]:
            raise ValueError("Set a passphrase: the backups are encrypted with it")
    return c


def save_conf(body):
    old = load_conf()
    c = clean(body, old)
    if c["enabled"] and not old["enabled"]:          # the schedule starts now: no catching up on today's time
        st = load_state()
        st["enabled_at"] = int(time.time())
        _save_state(st)
    os.makedirs(STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".autobackup-")
    with os.fdopen(fd, "w") as f:
        json.dump(c, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONF_FILE)
    _wake.set()
    return public_conf(c)


def load_state():
    try:
        with open(STATE_FILE) as f:
            s = json.load(f)
            return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(s):
    os.makedirs(STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".autobackup-st-")
    with os.fdopen(fd, "w") as f:
        json.dump(s, f)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE_FILE)


# ---------------------------------------------------------------- smbclient
class ShareError(RuntimeError):
    pass


STATUS = [  # what smbclient says -> a plain message
    ("NT_STATUS_LOGON_FAILURE", "The share's username or password isn't right"),
    ("NT_STATUS_ACCOUNT_DISABLED", "That account is disabled on the server"),
    ("NT_STATUS_BAD_NETWORK_NAME", "The server has no share by that name"),
    ("NT_STATUS_ACCESS_DENIED", "That account isn't allowed to write to the folder"),
    ("NT_STATUS_OBJECT_PATH_NOT_FOUND", "The folder isn't on the share, and couldn't be made"),
    ("NT_STATUS_OBJECT_NAME_NOT_FOUND", "The folder isn't on the share, and couldn't be made"),
    ("NT_STATUS_DISK_FULL", "The share is full"),
    ("NT_STATUS_HOST_UNREACHABLE", "Can't reach the server"),
    ("NT_STATUS_IO_TIMEOUT", "The server didn't answer"),
    ("NT_STATUS_CONNECTION_REFUSED", "The server refused the connection (is SMB turned on?)"),
    ("NT_STATUS_UNSUCCESSFUL", "Can't reach the server"),
    ("NT_STATUS_PROTOCOL_UNREACHABLE", "The server doesn't speak SMB 2 or 3"),
]


def _smb(c, commands, ok_status=()):
    """Run smbclient commands on the share; returns its output. Raises ShareError."""
    host, share, _ = split_path(c["path"])
    with tempfile.NamedTemporaryFile("w", prefix="hlm-smb-", delete=True) as a:
        os.chmod(a.name, 0o600)
        a.write(f"username = {c['username']}\npassword = {c['password']}\n" + (f"domain = {c['domain']}\n" if c["domain"] else ""))
        a.flush()
        try:
            p = subprocess.run([SMBCLIENT, f"//{host}/{share}", "-A", a.name, "-m", "SMB3", "-t", "60", "-c", "; ".join(commands)],
                               capture_output=True, text=True, timeout=300)
        except FileNotFoundError:
            raise ShareError("smbclient isn't installed on the dashboard's VM. Install this version again from a file "
                             "(or run sudo apt install smbclient) and try again.")
        except subprocess.TimeoutExpired:
            raise ShareError("The server took too long to answer")
    out = (p.stdout or "") + (p.stderr or "")
    for code in re.findall(r"NT_STATUS_[A-Z_]+", out):
        if code in ok_status:
            continue
        raise ShareError(next((m for s, m in STATUS if s == code), f"The share answered {code}"))
    if p.returncode != 0 and not re.search(r"NT_STATUS_", out):
        raise ShareError(out.strip().splitlines()[-1][:200] if out.strip() else f"smbclient failed ({p.returncode})")
    return out


def _q(x):
    return '"' + x + '"'


def _folder(c):
    return split_path(c["path"])[2]


def _ensure_folder(c):
    folder = _folder(c)
    if not folder:
        return
    cmds, cur = [], []
    for part in folder:
        cur.append(part)
        cmds.append("mkdir " + _q("\\".join(cur)))
    _smb(c, cmds, ok_status=("NT_STATUS_OBJECT_NAME_COLLISION",))


def _cd(c):
    folder = _folder(c)
    return ["cd " + _q("\\".join(folder))] if folder else []


def list_backups(c):
    out = _smb(c, _cd(c) + ['ls "homelabmgr-backup-*.bin"'], ok_status=("NT_STATUS_NO_SUCH_FILE",))
    return sorted(set(NAME_RE.findall(out)))


def test(body):
    """Settings → Test: can it log in and write to the folder? (Writes a small file, then deletes it.)"""
    c = clean(dict(body, enabled=False), load_conf())
    if not c["path"]:
        raise ValueError("Enter the share first")
    if not c["username"] or not c["password"]:
        raise ValueError("Enter the username and password for the share")
    _ensure_folder(c)
    with tempfile.NamedTemporaryFile("w", prefix="hlm-test-", delete=True) as t:
        t.write("This file is written and deleted by the dashboard's backup test.\n")
        t.flush()
        _smb(c, _cd(c) + [f"put {_q(t.name)} homelabmgr-write-test.txt", "del homelabmgr-write-test.txt"])
    n = len(list_backups(c))
    return {"ok": True, "text": f"Connected and wrote to {c['path']}" + (f" · {n} backup{'s' if n != 1 else ''} there" if n else "")}


# ---------------------------------------------------------------- running
def run(by="schedule"):
    """Make a backup and copy it to the share; then delete the oldest beyond keep."""
    import backup
    if not _run_lock.acquire(blocking=False):
        raise ShareError("A backup is already running")
    try:
        c = load_conf()
        st = load_state()
        st.update(running=True, started=int(time.time()), by=by)
        _save_state(st)
        name = time.strftime("homelabmgr-backup-%Y-%m-%d-%H%M.bin")
        try:
            if not c["path"] or not c["passphrase"]:
                raise ShareError("Automatic backups aren't set up")
            data = backup.make(c["passphrase"], _version())
            _ensure_folder(c)
            with tempfile.NamedTemporaryFile(prefix="hlm-bk-", delete=True) as t:
                t.write(data)
                t.flush()
                _smb(c, _cd(c) + [f"put {_q(t.name)} {name}"])
            have = list_backups(c)
            if name not in have:
                raise ShareError("The file didn't show up in the folder after copying it")
            gone = have[:-c["keep"]] if len(have) > c["keep"] else []
            if gone:
                _smb(c, _cd(c) + [f"del {g}" for g in gone])
            res = {"ok": True, "file": name, "size": len(data), "kept": len(have) - len(gone), "deleted": len(gone)}
        except (ShareError, ValueError, RuntimeError, OSError) as e:
            res = {"ok": False, "error": str(e)}
        now = int(time.time())
        st = load_state()
        st.update(running=False, last=dict(res, at=now, by=by))
        if res["ok"]:
            st["last_ok"] = st["last"]
        _save_state(st)
        return st
    finally:
        _run_lock.release()


def _version():
    import collect
    for p in (os.path.join(collect.HERE, "VERSION"), os.path.join(collect.HERE, "..", "VERSION")):
        try:
            with open(p) as f:
                return f.read().strip()
        except OSError:
            pass
    return "unknown"


def _slot(c, now=None):
    """The most recent scheduled time at or before now (epoch)."""
    now = now or time.time()
    h, m = (int(x) for x in c["at"].split(":"))
    lt = time.localtime(now)
    t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, m, 0, 0, 0, -1))
    if t > now:
        t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday - 1, h, m, 0, 0, 0, -1))
    if c["every"] == "weekly":
        while time.localtime(t).tm_wday != c["day"]:
            d = time.localtime(t)
            t = time.mktime((d.tm_year, d.tm_mon, d.tm_mday - 1, h, m, 0, 0, 0, -1))
    return t


def next_time(c=None, now=None):
    c = c or load_conf()
    now = now or time.time()
    s = _slot(c, now)
    for days in range(1, 9):
        lt = time.localtime(s)
        h, m = (int(x) for x in c["at"].split(":"))
        t = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday + days, h, m, 0, 0, 0, -1))
        if c["every"] == "daily" or time.localtime(t).tm_wday == c["day"]:
            return int(t)
    return None


def due(c=None, now=None):
    """Has a scheduled time passed since the last scheduled run (or since it was turned on)?"""
    c = c or load_conf()
    if not c["enabled"]:
        return False
    st = load_state()
    return max(st.get("last_sched") or 0, st.get("enabled_at") or 0) < _slot(c, now)


def state():
    c = load_conf()
    st = load_state()
    return {"conf": public_conf(c), "last": st.get("last"), "last_ok": st.get("last_ok"), "running": bool(st.get("running")) and _run_lock.locked(),
            "next": next_time(c) if c["enabled"] else None}


def health():
    """For Monitoring: a failed last backup, or none in too long."""
    c = load_conf()
    if not c["enabled"]:
        return []
    st = load_state()
    last, ok = st.get("last") or {}, st.get("last_ok") or {}
    out = []
    if last and not last.get("ok"):
        out.append({"key": "autobackup:failed", "level": "warn", "text": (f"Last backup failed: {last.get('error') or 'no reason given'}")[:200]})
    period = 86400 * (7 if c["every"] == "weekly" else 1)
    since = ok.get("at") or st.get("enabled_at") or 0
    if since and time.time() - since > 2 * period + 3600:
        out.append({"key": "autobackup:overdue", "level": "warn",
                    "text": f"No backup since {time.strftime('%b', time.localtime(ok['at']))} {time.localtime(ok['at']).tm_mday}" if ok.get("at") else "No backup has worked yet"})
    return out


# ---------------------------------------------------------------- background
def wake():
    _wake.set()


def start():
    global _started
    with _lock:
        if _started:
            return
        _started = True

    def loop():
        time.sleep(30)
        while True:
            _wake.clear()
            try:
                c = load_conf()
                if due(c):
                    st = load_state()
                    st["last_sched"] = int(time.time())
                    _save_state(st)
                    run("schedule")
            except Exception as e:  # noqa
                print(f"autobackup: {type(e).__name__}: {e}", flush=True)
            _wake.wait(60)
    threading.Thread(target=loop, daemon=True).start()
