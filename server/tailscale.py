"""Remote access: Tailscale on the dashboard's own VM (Settings → Remote access).

Installing it needs root, so the API asks the root service (selfupgrade.py, "tailscale" requests),
which adds Tailscale's package source, installs it, makes the homelabmgr user its operator, and turns
IP forwarding on or off for the subnet router. After that the API runs the tailscale command itself,
as the operator: connect (with a login link it shows as a link and a QR code), disconnect, log out,
and advertise this VM's network.

The VM's own DNS is left alone (--accept-dns=false): Tailscale taking over this VM's DNS could
break how nginx finds the sites it forwards to.
"""
import ipaddress, json, os, re, shutil, socket, subprocess, threading, time

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
CONF_FILE = os.path.join(STATE_DIR, "tailscale.json")
OPERATOR = os.environ.get("HOMELABMGR_USER", "homelabmgr")
EXPIRY_WARN = 14 * 86400
HOST_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
URL_RE = re.compile(r"https://login\.tailscale\.com/a/[A-Za-z0-9]+|https://[\w.-]+/a/[A-Za-z0-9]+")
_login = {"proc": None, "url": "", "started": 0, "error": ""}
_lock = threading.Lock()


class TailscaleError(Exception):
    pass


def _bin():
    return shutil.which("tailscale") or ""


def _run(args, timeout=20):
    b = _bin()
    if not b:
        raise TailscaleError("Tailscale isn't installed")
    try:
        p = subprocess.run([b] + args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise TailscaleError("Tailscale didn't answer in time") from None
    if p.returncode != 0:
        msg = (p.stderr or p.stdout or "").strip().splitlines()
        msg = msg[-1] if msg else f"exit code {p.returncode}"
        if "access denied" in msg.lower() or "permission" in msg.lower():
            msg += " (the dashboard isn't Tailscale's operator: use Install again to fix it)"
        raise TailscaleError(msg)
    return p.stdout


def load_conf():
    try:
        with open(CONF_FILE) as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def save_conf(c):
    tmp = CONF_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(c, f)
    os.replace(tmp, CONF_FILE)


def local_network():
    """This VM's LAN, to suggest as the subnet route (192.0.2.0/24)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 9))
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        return ""
    try:
        out = subprocess.run(["ip", "-o", "-4", "addr", "show"], capture_output=True, text=True, timeout=5).stdout
        for m in re.finditer(r"inet (\d+\.\d+\.\d+\.\d+)/(\d+)", out):
            if m.group(1) == ip:
                return str(ipaddress.ip_network(f"{ip}/{m.group(2)}", strict=False))
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return str(ipaddress.ip_network(f"{ip}/24", strict=False))


def _iso(s):
    import calendar
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)", s or "")
    return calendar.timegm(tuple(int(x) for x in m.groups()) + (0, 0, 0)) if m else 0


def status():
    """Where Tailscale stands on this VM, for Settings."""
    c = load_conf()
    out = {"installed": bool(_bin()), "suggest_route": local_network(), "hostname": c.get("hostname") or socket.gethostname().split(".")[0].lower(),
           "route": c.get("route", ""), "advertise": bool(c.get("advertise")), "set_up": bool(c.get("set_up"))}
    with _lock:
        p = _login["proc"]
        if p is not None and p.poll() is not None:
            _login["proc"] = None
        out["login"] = {"url": _login["url"], "started": _login["started"], "error": _login["error"],
                        "waiting": _login["proc"] is not None}
    if not out["installed"]:
        out["state"] = "not_installed"
        return out
    try:
        j = json.loads(_run(["status", "--json"], timeout=10) or "{}")
    except (TailscaleError, ValueError) as e:
        out.update(state="error", error=str(e))
        return out
    bs = j.get("BackendState") or ""
    me = j.get("Self") or {}
    out.update(state={"Running": "connected", "NeedsLogin": "logged_out", "Stopped": "stopped", "Starting": "starting",
                      "NeedsMachineAuth": "needs_approval", "NoState": "starting"}.get(bs, bs.lower() or "unknown"),
               version=(j.get("Version") or "").split("-")[0], tailnet=(j.get("CurrentTailnet") or {}).get("Name") or "",
               magic=(j.get("CurrentTailnet") or {}).get("MagicDNSSuffix") or "",
               dns_name=(me.get("DNSName") or "").rstrip("."), ips=me.get("TailscaleIPs") or [],
               name=me.get("HostName") or "", online=bool(me.get("Online")),
               key_expiry=_iso(me.get("KeyExpiry")), routes_primary=me.get("PrimaryRoutes") or [],
               auth_url=j.get("AuthURL") or "")
    if out["state"] == "connected" and out["advertise"] and out["route"]:
        out.update(_route_state(out["route"], me, j.get("Peer") or {}))
    if out["state"] == "connected":
        with _lock:
            _login.update(url="", error="")
    return out


def _up_args(c):
    args = ["up", "--reset", f"--operator={OPERATOR}", "--accept-dns=false", f"--hostname={c['hostname']}"]
    if c.get("advertise") and c.get("route"):
        args.append(f"--advertise-routes={c['route']}")
    return args


def clean(body):
    host = str(body.get("hostname") or "").strip().lower()
    if not HOST_RE.match(host):
        raise ValueError("Use a short machine name: letters, numbers and dashes")
    adv = bool(body.get("advertise"))
    route = ""
    if adv:
        try:
            net = ipaddress.ip_network(str(body.get("route") or "").strip(), strict=False)
        except ValueError:
            raise ValueError("Enter the network like 192.168.1.0/24") from None
        if net.version != 4 or not net.is_private or net.prefixlen < 8:
            raise ValueError("Enter a private network like 192.168.1.0/24")
        route = str(net)
    return {"hostname": host, "advertise": adv, "route": route}


def connect(body):
    """Bring Tailscale up with these settings. If it needs a login, start it and return the link."""
    c = dict(load_conf(), **clean(body), set_up=True)
    save_conf(c)
    st = status()
    if st["state"] == "connected":
        _run(_up_args(c), timeout=30)          # already logged in: just apply the settings
        return {"connected": True}
    with _lock:
        if _login["proc"] is not None and _login["proc"].poll() is None:
            _login["proc"].kill()
        _login.update(url="", error="", started=int(time.time()))
        try:
            p = subprocess.Popen([_bin()] + _up_args(c) + ["--timeout=10m"], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True)
        except OSError as e:
            raise TailscaleError(str(e)) from None
        _login["proc"] = p

    def watch(p):
        lines = []
        for line in p.stdout:
            lines.append(line.strip())
            m = URL_RE.search(line)
            if m:
                with _lock:
                    _login["url"] = m.group(0)
        p.wait()
        if p.returncode not in (0, None, -9):
            with _lock:
                _login["error"] = next((x for x in reversed(lines) if x and not URL_RE.search(x)), f"exit code {p.returncode}")
    threading.Thread(target=watch, args=(p,), daemon=True).start()
    for _ in range(40):                 # the link usually appears within a second or two
        time.sleep(0.25)
        with _lock:
            if _login["url"] or _login["error"] or p.poll() is not None:
                break
    with _lock:
        return {"connected": p.poll() == 0 and not _login["url"], "url": _login["url"], "error": _login["error"]}


def _covers(prefixes, route):
    """Does one of these prefixes cover the route (the same network, or a bigger one)?"""
    try:
        net = ipaddress.ip_network(route, strict=False)
    except ValueError:
        return False
    for p in prefixes or []:
        try:
            q = ipaddress.ip_network(str(p), strict=False)
        except ValueError:
            continue
        if q.version == net.version and net.subnet_of(q):
            return True
    return False


def _route_state(route, me, peers):
    """Where this machine's subnet route stands. Tailscale routes a subnet through one machine at a time (its
    primary); another that advertises it too is approved but waits on standby. So:
      active       this machine carries it (its PrimaryRoutes)
      standby      another machine carries it (route_carrier: that machine's name, as Tailscale reports it)
      approved     approved, but nobody carries it right now
      not_approved nobody carries it, and it isn't approved
    route_approved: True, False, or None when it can't be told (on standby, and Tailscale doesn't list this
    machine's approved routes in its AllowedIPs)."""
    primary = _covers(me.get("PrimaryRoutes"), route)
    approved = primary or _covers([a for a in me.get("AllowedIPs") or [] if not str(a).endswith(("/32", "/128"))], route)
    carrier = next((p for p in (peers.values() if isinstance(peers, dict) else peers or [])
                    if isinstance(p, dict) and _covers(p.get("PrimaryRoutes"), route)), None)
    name = ""
    if carrier:
        name = carrier.get("HostName") or (carrier.get("DNSName") or "").split(".")[0] or ""
    state = "active" if primary else "standby" if carrier else "approved" if approved else "not_approved"
    return {"route_state": state, "route_carrier": name, "route_carrier_online": bool(carrier and carrier.get("Online")),
            "route_approved": True if approved else None if carrier else False}


def set_routes(body):
    c = dict(load_conf(), **clean(dict(load_conf(), **body)))
    save_conf(c)
    if status()["state"] == "connected":
        _run(_up_args(c), timeout=30)
    return c


def disconnect():
    _run(["down"])


def logout():
    _run(["logout"], timeout=30)
    c = load_conf()
    c["set_up"] = False
    save_conf(c)


def health():
    """Problems worth an alert: [{key, level, text}]. Only once it's been set up here."""
    c = load_conf()
    if not c.get("set_up") or not _bin():
        return []
    try:
        st = status()
    except Exception:
        return []
    out = []
    if st["state"] == "logged_out":
        out.append({"key": "ts:login", "level": "warn", "text": "Logged out · remote access is off"})
    elif st["state"] == "stopped":
        out.append({"key": "ts:stopped", "level": "warn", "text": "Disconnected · remote access is off"})
    elif st["state"] == "needs_approval":
        out.append({"key": "ts:approve", "level": "warn", "text": "Waiting for approval in the admin console"})
    elif st["state"] == "connected":
        exp = st.get("key_expiry") or 0
        if exp and exp - time.time() < EXPIRY_WARN:
            days = max(0, int((exp - time.time()) // 86400))
            out.append({"key": "ts:expiry", "level": "bad" if days <= 2 else "warn",
                        "text": f"Login expires in {days} day{'s' if days != 1 else ''}"})
        if st.get("route_state") == "not_approved":      # on standby behind another machine is fine, not an alert
            out.append({"key": "ts:route", "level": "warn", "text": f"Route {st['route']} needs approval"})
    return out
