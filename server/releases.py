"""New versions from a GitHub repository (About & updates).

Each release on GitHub is built and signed by the repository's own workflow
(.github/workflows/release.yml) when a version tag (v1.2.3) is pushed. It carries
  homelab-manager-1.2.3.tar.gz        the same file as a manual upgrade
  homelab-manager-1.2.3.tar.gz.sig    an Ed25519 signature of it
Release candidates (1.2.3-rc.1) are GitHub pre-releases, offered only when "rc" is on.
The dashboard installs a release only if the signature checks out against release-key.pem,
which ships with the dashboard: a GitHub account alone can't push an update to it.

Settings in releases.json (mode 600): {"repo": "owner/name", "token": "...", "check": true, "rc": false}
A token is only needed for a private repository: a fine-grained token with Contents: Read on
that one repository. A background thread looks for a new version every 6 hours (and at once
after Check now or a settings change); the page gets the last answer from memory."""
import json, os, re, subprocess, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
import archive, tlsctx

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
CONF_FILE = os.path.join(STATE_DIR, "releases.json")
KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "release-key.pem")
API = os.environ.get("HOMELABMGR_GITHUB_API", "https://api.github.com")
EVERY = 6 * 3600
MAX_BYTES = 30 * 1024 * 1024
REPO_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9._-]{1,100}$")
TAG_RE = re.compile(r"^v?(\d{1,3}\.\d{1,3}\.\d{1,3}(?:-rc\.\d{1,2})?)$")
NAME = "homelab-manager-{}.tar.gz"         # the release file

_lock = threading.Lock()
_wake = threading.Event()
_last = {"at": 0, "error": "", "releases": []}      # newest first: [{version, tag, notes, published, url, assets}]
_started = False


# ---------------------------------------------------------------- settings
def load_conf():
    try:
        with open(CONF_FILE) as f:
            c = json.load(f)
        if isinstance(c, dict):
            return {"repo": str(c.get("repo") or ""), "token": str(c.get("token") or ""), "check": c.get("check", True) is not False,
                    "rc": c.get("rc") is True}
    except (OSError, ValueError):
        pass
    return {"repo": "", "token": "", "check": True, "rc": False}


def public_conf():
    c = load_conf()
    return {"repo": c["repo"], "has_token": bool(c["token"]), "check": c["check"], "rc": c["rc"]}


def save_conf(body):
    """{repo, token (blank keeps the saved one), clear_token, check, rc}"""
    old = load_conf()
    repo = str(body.get("repo") or "").strip()
    repo = re.sub(r"^(https?://)?(www\.)?github\.com/", "", repo, flags=re.I).strip("/")
    repo = re.sub(r"\.git$", "", repo)
    if repo and not REPO_RE.match(repo):
        raise ValueError("Enter the repository as owner/name, like example-user/homelab-dashboard")
    token = str(body.get("token") or "").strip()
    if token and (len(token) > 255 or not re.match(r"^[A-Za-z0-9_]+$", token)):
        raise ValueError("That doesn't look like a GitHub token")
    if not token and not body.get("clear_token") and repo == old["repo"]:
        token = old["token"]                    # left blank: keep it (a new repository needs its own)
    c = {"repo": repo, "token": token, "check": body.get("check", True) is not False, "rc": body.get("rc") is True}
    os.makedirs(STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".releases-")
    with os.fdopen(fd, "w") as f:
        json.dump(c, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONF_FILE)
    with _lock:
        _last.update(at=0, error="", releases=[])
    _wake.set()
    return public_conf()


# ---------------------------------------------------------------- GitHub
class _NoAuthOnRedirect(urllib.request.HTTPRedirectHandler):
    """GitHub sends a release file from another host (a signed link): don't send the token there."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlparse(newurl).netloc != urllib.parse.urlparse(req.full_url).netloc:
            new.headers.pop("Authorization", None)
            new.unredirected_hdrs.pop("Authorization", None)
        return new


_opener = urllib.request.build_opener(_NoAuthOnRedirect, urllib.request.HTTPSHandler(context=tlsctx.verified()))


def _get(url, c, accept="application/vnd.github+json", limit=2 * 1024 * 1024):
    h = {"Accept": accept, "User-Agent": "homelabmgr", "X-GitHub-Api-Version": "2022-11-28"}
    if c.get("token"):
        h["Authorization"] = f"Bearer {c['token']}"
    try:
        with _opener.open(urllib.request.Request(url, headers=h), timeout=60) as r:
            data = r.read(limit + 1)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403) and c.get("token"):
            raise RuntimeError("GitHub refused the token: check it hasn't expired and can read this repository")
        if e.code == 404:
            raise RuntimeError("GitHub can't find that repository" + ("" if c.get("token") else
                               ": if it's private, add a token that can read it"))
        if e.code == 403:
            raise RuntimeError("GitHub is limiting requests right now; try again later")
        raise RuntimeError(f"GitHub answered {e.code}")
    except (urllib.error.URLError, OSError) as e:
        raise RuntimeError(f"Couldn't reach GitHub ({getattr(e, 'reason', e)})")
    if len(data) > limit:
        raise RuntimeError("A release file is too large")
    return data


def _releases(c):
    rs = json.loads(_get(f"{API}/repos/{c['repo']}/releases?per_page=20", c))
    out = []
    for r in rs if isinstance(rs, list) else []:
        m = TAG_RE.match(r.get("tag_name") or "")
        if not m or r.get("draft"):
            continue
        v = m.group(1)
        if (r.get("prerelease") or "-rc." in v) and not c.get("rc"):
            continue                            # a release candidate: only when asked for
        assets = {a.get("name"): a for a in r.get("assets") or []}
        name = NAME.format(v)
        if name not in assets or name + ".sig" not in assets:
            continue                            # not built yet, or not by the release workflow
        out.append({"version": v, "tag": r["tag_name"], "notes": (r.get("body") or "")[:20000],
                    "published": r.get("published_at") or "", "url": r.get("html_url") or "",
                    "size": assets[name].get("size") or 0,
                    "assets": {"tar": assets[name]["url"], "sig": assets[name + ".sig"]["url"]}})
    out.sort(key=lambda x: archive.version_key(x["version"]), reverse=True)
    return out


def check_now():
    c = load_conf()
    if not c["repo"]:
        with _lock:
            _last.update(at=0, error="", releases=[])
        return
    try:
        rs = _releases(c)
        with _lock:
            _last.update(at=int(time.time()), error="", releases=rs)
    except (RuntimeError, ValueError) as e:
        with _lock:
            _last.update(at=int(time.time()), error=str(e))


def state(current):
    """For the About & updates window."""
    cur = _vt(current)
    with _lock:
        rs = list(_last["releases"])
        st = {"conf": public_conf(), "checked": _last["at"] or None, "error": _last["error"]}
    newer = [r for r in rs if _vt(r["version"]) > cur]
    st["latest"] = _pub(rs[0]) if rs else None
    st["available"] = _pub(newer[0]) if newer else None
    st["newer"] = [{"version": r["version"], "notes": r["notes"]} for r in newer]   # every one you'd skip over
    return st


def _pub(r):
    return {k: r[k] for k in ("version", "tag", "notes", "published", "url", "size")}


def _vt(v):
    return archive.version_key(v)


def download(version, dest_dir):
    """Download a release and check its signature. Returns (path of the verified .tar.gz in dest_dir,
    signature); raises RuntimeError with a plain message otherwise."""
    c = load_conf()
    if not c["repo"]:
        raise RuntimeError("Set the GitHub repository first")
    rs = _releases(c)
    with _lock:
        _last.update(at=int(time.time()), error="", releases=rs)
    r = next((x for x in rs if x["version"] == version), None)
    if not r:
        raise RuntimeError(f"Version {version} isn't on GitHub (any more)")
    data = _get(r["assets"]["tar"], c, "application/octet-stream", MAX_BYTES)
    sig = _get(r["assets"]["sig"], c, "application/octet-stream", 4096)
    fd, path = tempfile.mkstemp(dir=dest_dir, prefix=".github-")
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    try:
        if not verify(path, sig):
            raise RuntimeError("The download's signature doesn't match. It wasn't installed.")
    except BaseException:
        os.unlink(path)
        raise
    return path, sig


def verify(path, sig):
    """Is sig an Ed25519 signature of the file at path, by the release key?"""
    if not os.path.exists(KEY_FILE):
        raise RuntimeError("This dashboard has no release key (release-key.pem), so it can't check downloads")
    with tempfile.NamedTemporaryFile(prefix="hlm-sig-") as s:
        s.write(sig)
        s.flush()
        try:
            p = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", KEY_FILE, "-rawin",
                                "-in", path, "-sigfile", s.name], capture_output=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            raise RuntimeError("Couldn't run openssl to check the download's signature")
    return p.returncode == 0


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
        time.sleep(20)
        while True:
            try:
                if load_conf()["check"] or _wake.is_set():
                    _wake.clear()
                    check_now()
            except Exception as e:  # noqa
                print(f"releases: {type(e).__name__}: {e}", flush=True)
            _wake.wait(EVERY)
    threading.Thread(target=loop, daemon=True).start()
