#!/usr/bin/env python3
"""
HomeLab Manager sign-in: user accounts with passwords stored as salted PBKDF2
hashes, and session tokens for the browser cookie (only a hash of each token is kept
on disk, so the sessions file can't be used to sign in).

Every account can use the whole app. Super admins (the account made by the installer,
and anyone a super admin marks as one) can also add, delete and reset other accounts;
everyone else can only change their own password.

CLI (used by install.sh, run as the homelabmgr user):
    printf '%s' "$PASSWORD" | python3 auth.py set <username>   # create or reset a super admin
    python3 auth.py has <username>                             # exit 0 if that user exists
"""
import hashlib, hmac, json, os, re, secrets, sys, tempfile, threading, time

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
USERS_FILE = os.path.join(STATE_DIR, "users.json")
SESSIONS_FILE = os.path.join(STATE_DIR, "sessions.json")
ITERATIONS = 310_000
SESSION_TTL = 30 * 86400          # stay signed in for 30 days
_DUMMY_SALT = b"\0" * 16


def _write_json(path, data):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _read_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _pbkdf2(password, salt, iterations):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)


USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$")
MIN_PASSWORD = 8
_users_lock = threading.Lock()


def _hashed(password):
    salt = secrets.token_bytes(16)
    return {"salt": salt.hex(), "iter": ITERATIONS, "hash": _pbkdf2(password, salt, ITERATIONS).hex()}


def set_user(username, password, super_admin=True):
    """Create an account, or give an existing one a new password (keeping its role)."""
    with _users_lock:
        users = _read_json(USERS_FILE)
        rec = users.get(username) or {"super": super_admin, "created": int(time.time())}
        rec.update(_hashed(password))
        users[username] = rec
        _write_json(USERS_FILE, users)


def has_user(username):
    return username in _read_json(USERS_FILE)


def is_super(username):
    rec = _read_json(USERS_FILE).get(username)
    return bool(rec) and rec.get("super", True) is not False


def list_users():
    return sorted(({"name": n, "super": r.get("super", True) is not False, "created": r.get("created"),
                    "last_login": r.get("last_login")} for n, r in _read_json(USERS_FILE).items()),
                  key=lambda u: (not u["super"], u["name"].lower()))


def create_user(username, password, super_admin=False):
    if not USERNAME_RE.match(username or ""):
        raise ValueError("Usernames are up to 32 letters, numbers, dots, dashes or underscores")
    if has_user(username):
        raise ValueError(f"{username} already exists")
    check_new_password(password)
    set_user(username, password, super_admin)


def check_new_password(password):
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise ValueError(f"Use a password of at least {MIN_PASSWORD} characters")


def _change(username, fn):
    with _users_lock:
        users = _read_json(USERS_FILE)
        if username not in users:
            raise ValueError(f"{username} doesn't exist")
        fn(users)
        _write_json(USERS_FILE, users)


def _supers_left(users, without):
    return [n for n, r in users.items() if n != without and r.get("super", True) is not False]


def delete_user(username):
    def fn(users):
        if users[username].get("super", True) is not False and not _supers_left(users, username):
            raise ValueError("That's the only super admin; make someone else one first")
        del users[username]
    _change(username, fn)


def set_super(username, on):
    def fn(users):
        if not on and not _supers_left(users, username):
            raise ValueError("There has to be at least one super admin")
        users[username]["super"] = bool(on)
    _change(username, fn)


def note_login(username):
    try:
        _change(username, lambda users: users[username].update(last_login=int(time.time())))
    except ValueError:
        pass


def check_password(username, password):
    rec = _read_json(USERS_FILE).get(username)
    if not rec:
        _pbkdf2(password, _DUMMY_SALT, ITERATIONS)   # same timing as a real check
        return False
    dk = _pbkdf2(password, bytes.fromhex(rec["salt"]), int(rec["iter"]))
    return hmac.compare_digest(dk.hex(), rec["hash"])


def _token_key(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Sessions:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = _read_json(SESSIONS_FILE)   # sha256(token) -> {"user", "exp"}

    def create(self, user):
        token = secrets.token_urlsafe(32)
        with self.lock:
            now = time.time()
            self.data = {k: v for k, v in self.data.items() if v["exp"] > now}
            self.data[_token_key(token)] = {"user": user, "exp": int(now + SESSION_TTL)}
            _write_json(SESSIONS_FILE, self.data)
        return token

    def user(self, token):
        if not token:
            return None
        with self.lock:
            s = self.data.get(_token_key(token))
            if s and s["exp"] > time.time() and has_user(s["user"]):
                return s["user"]
        return None

    def delete(self, token):
        with self.lock:
            if self.data.pop(_token_key(token or ""), None) is not None:
                _write_json(SESSIONS_FILE, self.data)

    def drop_user(self, user, keep=None):
        """Sign a user out everywhere (except the session `keep`, e.g. the one changing its own password)."""
        keep = _token_key(keep) if keep else None
        with self.lock:
            self.data = {k: v for k, v in self.data.items() if v["user"] != user or k == keep}
            _write_json(SESSIONS_FILE, self.data)


class RateLimit:
    """At most `limit` failed sign-ins per IP in `window` seconds."""
    def __init__(self, limit=5, window=300):
        self.limit, self.window, self.fails, self.lock = limit, window, {}, threading.Lock()

    def blocked(self, ip):
        with self.lock:
            now = time.time()
            self.fails[ip] = [t for t in self.fails.get(ip, []) if now - t < self.window]
            return len(self.fails[ip]) >= self.limit

    def fail(self, ip):
        with self.lock:
            self.fails.setdefault(ip, []).append(time.time())

    def clear(self, ip):
        with self.lock:
            self.fails.pop(ip, None)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "set":
        pw = sys.stdin.read()
        if not pw:
            sys.exit("empty password")
        set_user(sys.argv[2], pw)
        print(f"Password set for {sys.argv[2]}.")
    elif len(sys.argv) == 3 and sys.argv[1] == "has":
        sys.exit(0 if has_user(sys.argv[2]) else 1)
    else:
        sys.exit(__doc__)
