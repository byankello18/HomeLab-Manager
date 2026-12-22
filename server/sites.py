"""
The Sites tab: reverse proxies, each an address (e.g. example.home.lan) that nginx
forwards to a server on the LAN (e.g. 192.168.1.50:8080), with HTTPS from the app's
certificate authority.

The API (this module, as the homelabmgr user) keeps the list in sites.json and asks the
root service to apply it; nginxsite.py (as root) checks every entry again, writes nginx's
config and certificates, tests and reloads. The result lands in sites-status.json.
"""
import json, os, secrets, socket, ssl, tempfile, threading, time
import tlsctx
from concurrent.futures import ThreadPoolExecutor

import collect
import nginxsite

SITES_FILE = os.environ.get("HOMELABMGR_SITES", os.path.join(collect.STATE_DIR, "sites.json"))
_lock = threading.Lock()


def load():
    """The saved sites, with the same defaults nginxsite.clean_site uses (on, LAN only, plain HTTP)."""
    try:
        with open(SITES_FILE) as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return [dict(x, enabled=x.get("enabled") is not False, lan_only=x.get("lan_only") is not False,
                 https=x.get("https") is True) for x in data if isinstance(x, dict)] if isinstance(data, list) else []


def _save(sites):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(SITES_FILE), prefix=".sites-")
    with os.fdopen(fd, "w") as f:
        json.dump(sites, f, indent=1)
    os.chmod(tmp, 0o644)              # root reads it (and checks it) to write nginx's config
    os.replace(tmp, SITES_FILE)


def resolves(host):
    try:
        socket.getaddrinfo(host, None, socket.AF_INET)
        return True
    except OSError:
        return False


def save(entry, conf):
    """Add (no id) or change (id) a site. Returns the saved site; ValueError with a message."""
    if not isinstance(entry, dict):
        raise ValueError("bad request")
    with _lock:
        sites = load()
        sid = str(entry.get("id") or "")
        others = [s for s in sites if s.get("id") != sid]
        if sid and len(others) == len(sites):
            raise ValueError("That site no longer exists")
        taken = {n.lower() for n in nginxsite.names_of(conf)} | {s.get("name", "") for s in others}
        if str(entry.get("name") or "").strip().lower() in {n.lower() for n in nginxsite.names_of(conf)}:
            raise ValueError("That's the app's own address")
        site = nginxsite.clean_site(dict(entry, id=sid or secrets.token_hex(6)), nginxsite.site_domains(conf), taken)
        if not resolves(site["host"]):
            raise ValueError(f"{site['host']} doesn't resolve from this VM. Use its IP address, or check DNS.")
        site["added"] = next((s.get("added") for s in sites if s.get("id") == sid), None) or int(time.time())
        _save(others + [site] if not sid else [site if s.get("id") == sid else s for s in sites])
        return site


def set_enabled(sid, on):
    with _lock:
        sites = load()
        if not any(s.get("id") == sid for s in sites):
            raise ValueError("That site no longer exists")
        for s in sites:
            if s.get("id") == sid:
                s["enabled"] = bool(on)
        _save(sites)


def delete(sid):
    with _lock:
        sites = load()
        rest = [s for s in sites if s.get("id") != sid]
        if len(rest) == len(sites):
            raise ValueError("That site no longer exists")
        _save(rest)


# ---------- checking a destination ----------

def probe(host, port, timeout=3.0):
    """Is something answering at host:port, and does it want HTTPS? {"reachable", "https", "error"}"""
    try:
        port = int(port)
        if not (collect.valid_host(str(host)) and 1 <= port <= 65535):
            raise ValueError
    except (TypeError, ValueError):
        return {"reachable": False, "https": False, "error": "Enter a hostname or IP and a port"}
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            ctx = tlsctx.insecure()           # just asking whether it speaks TLS at all
            try:
                with ctx.wrap_socket(sock, server_hostname=host if not collect.IP_RE.match(host) else None):
                    return {"reachable": True, "https": True, "error": None}
            except (ssl.SSLError, OSError):
                return {"reachable": True, "https": False, "error": None}
    except socket.gaierror:
        return {"reachable": False, "https": False, "error": f"{host} doesn't resolve from this VM"}
    except OSError as e:
        return {"reachable": False, "https": False,
                "error": "Nothing answered there" if isinstance(e, (ConnectionRefusedError, TimeoutError, socket.timeout))
                else str(e)}


def reachable(sites):
    """{id: True/False}: whether each destination accepts a connection (checked in parallel)."""
    def one(s):
        try:
            with socket.create_connection((s["host"], int(s["port"])), timeout=2):
                return True
        except (OSError, ValueError, KeyError):
            return False
    if not sites:
        return {}
    with ThreadPoolExecutor(max_workers=min(32, len(sites))) as ex:      # all at once: each can wait 2 seconds
        return dict(zip([s.get("id") for s in sites], ex.map(one, sites)))


def addresses(name):
    try:
        return {ai[4][0] for ai in socket.getaddrinfo(name, None, socket.AF_INET)}
    except OSError:
        return set()


def dns_check(lst, app_names, vm_ip):
    """{id: True/False}: does each site's address already lead to this VM (its IP, or the same
    place the app's own address goes)? Until it does, the page shows the DNS record to add."""
    if not lst:
        return {}
    # look every name up at once (the app's own names and each site's), since each can wait on DNS
    names = list(dict.fromkeys(list(app_names) + [s.get("name", "") for s in lst]))
    with ThreadPoolExecutor(max_workers=min(32, len(names))) as ex:
        found = dict(zip(names, ex.map(addresses, names)))
    mine = {vm_ip} if vm_ip else set()
    for n in app_names:
        mine |= found[n]
    mine.discard("127.0.0.1")
    def one(s):
        got = found[s.get("name", "")]
        return bool(got & mine) or "127.0.0.1" in got
    return {s.get("id"): one(s) for s in lst}


def this_vm():
    """What a site's DNS record should point at: the app's own address, and this VM's IP."""
    ip = ""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))          # picks the outgoing interface; sends nothing
            ip = s.getsockname()[0]
    except OSError:
        pass
    return {"ip": ip}
