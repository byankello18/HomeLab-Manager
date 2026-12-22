"""
homelabmgr settings and saved credentials (files in /var/lib/homelabmgr).

settings.json     default timezone / NTP / DNS servers for VMs (no secrets)
credentials.json  saved SSH logins for adding VMs. Mode 0600, owned by the
                  homelabmgr user. Passwords are only ever read by the API to log
                  in to a VM; they are never sent back to the browser.
"""
import ipaddress, json, os, re, secrets, tempfile, threading, time

import collect

SETTINGS_FILE = os.path.join(collect.STATE_DIR, "settings.json")
CREDS_FILE = os.path.join(collect.STATE_DIR, "credentials.json")
_lock = threading.Lock()
TZ_RE = re.compile(r"^[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+){0,2}$")


def _read(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, data, mode):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


_tz = []


def timezones():
    """The timezone names (read once: listing them walks the whole zoneinfo folder)."""
    if not _tz:
        try:
            import zoneinfo
            _tz[:] = sorted(z for z in zoneinfo.available_timezones() if "/" in z or z == "UTC")
        except Exception:
            return []
    return list(_tz)


# ---------- default settings ----------

def get_settings():
    s = _read(SETTINGS_FILE, {})
    return {"timezone": s.get("timezone") or "", "ntp_servers": s.get("ntp_servers") or [],
            "dns_primary": s.get("dns_primary") or "", "dns_secondary": s.get("dns_secondary") or "",
            "win_task_folder": s.get("win_task_folder") or "\\Custom\\"}


def dns_list(s):
    return [x for x in (s.get("dns_primary"), s.get("dns_secondary")) if x]


def save_settings(body):
    tz = (body.get("timezone") or "").strip()
    if tz and (not TZ_RE.match(tz) or tz not in timezones()):
        raise ValueError(f"Unknown timezone: {tz}")
    ntp = body.get("ntp_servers") or []
    if isinstance(ntp, str):
        ntp = ntp.replace(",", " ").split()
    if len(ntp) > 5 or not all(isinstance(s, str) and collect.valid_host(s) for s in ntp):
        raise ValueError("NTP servers must be up to 5 hostnames or IP addresses")
    dns = {}
    for key, label in (("dns_primary", "Primary DNS"), ("dns_secondary", "Secondary DNS")):
        v = (body.get(key) or "").strip()
        if v:
            try:
                v = str(ipaddress.ip_address(v))
            except ValueError:
                raise ValueError(f"{label} must be an IP address")
        dns[key] = v
    if dns["dns_secondary"] and not dns["dns_primary"]:
        raise ValueError("Set a primary DNS server before a secondary one")
    import wintasks
    folder = wintasks.clean_folder(body["win_task_folder"] if "win_task_folder" in body else get_settings()["win_task_folder"])
    data = {"timezone": tz, "ntp_servers": ntp, **dns, "win_task_folder": folder}
    with _lock:
        _write(SETTINGS_FILE, data, 0o644)
    return data


def same_servers(have, want, names):
    """Same NTP servers, in any order, counting a name and an address it resolves to as the same
    server. names: {hostname: [IPs]} (status.json's "names")."""
    ids = lambda x: {x.lower(), *(names or {}).get(x.lower(), [])}
    return all(any(ids(a) & ids(b) for b in want) for a in have) and \
        all(any(ids(a) & ids(b) for a in have) for b in want)


def differs(host_status, settings=None, names=None):
    """Which of this VM's settings differ from the defaults: ['timezone', 'ntp', 'dns']."""
    s = settings or get_settings()
    out = []
    if s["timezone"] and host_status.get("timezone") and host_status["timezone"] != s["timezone"]:
        out.append("timezone")
    if s["ntp_servers"] and not host_status.get("container") and \
            not same_servers(host_status.get("ntp_servers") or [], s["ntp_servers"], names):     # a container uses its host's clock
        out.append("ntp")
    if dns_list(s) and (host_status.get("dns_servers") or []) != dns_list(s):    # order matters
        out.append("dns")
    return out


# ---------- saved credentials ----------

def _creds():
    cs = _read(CREDS_FILE, [])
    # Windows logins saved with a short domain (HOMELAB) get its DNS name (example.home) once it's known
    if any(c.get("os") == "windows" and c.get("domain") and dns_domain(c["domain"]) != c["domain"] for c in cs):
        for c in cs:
            if c.get("os") == "windows" and c.get("domain"):
                c["domain"] = dns_domain(c["domain"])
        _write(CREDS_FILE, cs, 0o600)
    return cs


def list_credentials():
    """Safe to send to the browser: no passwords."""
    return [{"id": c["id"], "name": c["name"], "username": c["username"],
             "os": c.get("os") or "linux", "domain": c.get("domain") or "",
             "separate_sudo": bool(c.get("sudo_password"))} for c in _creds()]


DOMAIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.-]{0,62}$")


def dns_domain(domain, host=""):
    """A Windows domain's DNS name (example.home), which is what user@domain logins need. Given just the
    short NetBIOS name (HOMELAB), take the DNS domain of the VM being added (or of this VM) when it
    starts with that name; otherwise the name stays as typed."""
    if not domain or "." in domain:
        return domain
    import socket
    for fqdn in (host, socket.getfqdn()):
        parts = (fqdn or "").lower().split(".")
        if len(parts) > 2 and not fqdn.replace(".", "").isdigit() and parts[1] == domain.lower():
            return ".".join(parts[1:])
    return domain


def login_name(username, os_kind="linux", domain="", host=""):
    """What to log in as over SSH: user@domain.dns.name for a Windows domain account (newer OpenSSH
    clients refuse the DOMAIN\\user form, and Windows treats the two the same), else the username."""
    return f"{username}@{dns_domain(domain, host)}" if os_kind == "windows" and domain else username


def check_login(username, password, sudo_password="", os_kind="linux", domain=""):
    """Raise ValueError if a typed-in login isn't usable."""
    if os_kind not in ("linux", "windows"):
        raise ValueError("Pick Linux or Windows")
    if domain and (os_kind != "windows" or not DOMAIN_RE.match(domain)):
        raise ValueError("Enter a domain like EXAMPLE or example.lan")
    if not collect.USER_RE.match(username or "") or (domain and ("\\" in username or "@" in username)):
        raise ValueError("Enter a valid username" + (" (without the domain; that goes in the Domain box)" if domain else ""))
    if not password or "\n" in password or "\n" in (sudo_password or ""):
        raise ValueError("Enter the password")


def get_credential(cid):
    return next((c for c in _creds() if c["id"] == cid), None)


def add_credential(name, username, password, sudo_password="", os_kind="linux", domain=""):
    name = (name or "").strip()[:40] or username
    domain = dns_domain((domain or "").strip().lower())
    check_login(username, password, sudo_password, os_kind, domain)
    if os_kind == "windows":
        sudo_password = ""
    with _lock:
        creds = _creds()
        if any(c["name"].lower() == name.lower() for c in creds):
            raise ValueError(f'You already have saved credentials called "{name}"')
        cid = secrets.token_hex(8)
        creds.append({"id": cid, "name": name, "username": username, "password": password,
                      "sudo_password": sudo_password or "", "os": os_kind, "domain": domain,
                      "added": int(time.time())})
        _write(CREDS_FILE, creds, 0o600)
    return cid


def delete_credential(cid):
    with _lock:
        creds = _creds()
        left = [c for c in creds if c["id"] != cid]
        if len(left) == len(creds):
            raise ValueError("Not found")
        _write(CREDS_FILE, left, 0o600)
