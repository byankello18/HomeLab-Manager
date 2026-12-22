"""Server management controllers (BMCs: Supermicro IPMI, Dell iDRAC, and others) on the Servers tab: power
state, health, temperatures, fans, power supplies and power draw, and the power buttons (on, shut down,
power off, reset).

Two ways in, picked per server (or "auto": Redfish first, then IPMI):
  Redfish   the BMC's REST API over HTTPS: Supermicro X10 boards with BMC firmware 3.x, X11 and later, Dell
            iDRAC 7/8 (firmware 2.40 or later) and iDRAC 9, HPE iLO 4/5 and most others since about 2016.
  IPMI      IPMI over LAN (UDP 623) through ipmitool, for older BMCs (iDRAC 6, Supermicro X9...). The
            password goes to ipmitool in its environment (-E), never on the command line.

Settings live in bmc.json (mode 600): a list of servers, each
  {"id": "bmc1", "label": "", "host": "ipmi-esx-a.example.lan", "port": 443, "username": "...",
   "password": "...", "verify": false, "protocol": "auto" | "redfish" | "ipmi", "link": "<ESXi host name>" | ""}
link: the ESXi host (as vCenter names it) whose card shows this server's hardware; empty: its own entry.
A background thread reads every BMC every 2 minutes (Settings → Servers → Check intervals, or at once after
Recheck or a settings change); the page gets the last answer from memory. Power buttons are for super
users only, and each press is written to the alert history."""
import base64, http.client, json, os, re, shutil, ssl, subprocess, tempfile, threading, time
import tlsctx

import schedule

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
CONF_FILE = os.path.join(STATE_DIR, "bmc.json")
MAX_SERVERS = 16
HOST_RE = re.compile(r"^[A-Za-z0-9.\-]{1,253}$|^\[[0-9A-Fa-f:]+\]$")
NAME_RE = re.compile(r"^[A-Za-z0-9._\-]{0,253}$")
ACTIONS = {"on": "Power on", "shutdown": "Shut down", "off": "Power off", "reset": "Reset"}

_lock = threading.Lock()
_now = {}               # id -> {"at": epoch, "data": {...}}
_wake = threading.Event()
_started = False


class BMCError(Exception):
    pass


# ---------------------------------------------------------------- settings
def load_conf():
    try:
        with open(CONF_FILE) as f:
            c = json.load(f)
        servers = c.get("servers") if isinstance(c, dict) else None
        return [s for s in servers or [] if isinstance(s, dict) and s.get("id") and s.get("host")]
    except (OSError, ValueError):
        return []


def _write(servers):
    os.makedirs(STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".bmc-")
    with os.fdopen(fd, "w") as f:
        json.dump({"servers": servers}, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONF_FILE)


def public(s):
    return {"id": s["id"], "label": s.get("label", ""), "host": s["host"], "port": s.get("port", 443),
            "username": s.get("username", ""), "has_password": bool(s.get("password")), "verify": bool(s.get("verify")),
            "protocol": s.get("protocol", "auto"), "link": s.get("link", "")}


def public_conf():
    return {"servers": [public(s) for s in load_conf()], "max": MAX_SERVERS, "ipmitool": bool(shutil.which("ipmitool"))}


def clean(body, old):
    """One server's settings from the form; `old` is the saved one being edited (or {})."""
    proto = body.get("protocol") if body.get("protocol") in ("auto", "redfish", "ipmi") else "auto"
    host = str(body.get("host") or "").strip()
    host = re.sub(r"^https?://", "", host, flags=re.I).rstrip("/").split("/", 1)[0]
    port = 623 if proto == "ipmi" else 443
    m = re.match(r"^(.+?):(\d{1,5})$", host)
    if m and not host.startswith("["):
        host, port = m.group(1), int(m.group(2))
    if not host or not HOST_RE.match(host):
        raise ValueError("Enter the BMC's address, like ipmi-server1.example.lan or 192.168.1.60")
    if not 1 <= port <= 65535:
        raise ValueError("The port should be 1 to 65535")
    label = " ".join(str(body.get("label") or "").split())
    if len(label) > 60:
        raise ValueError("Keep the display name under 60 characters")
    user = str(body.get("username") or "").strip()
    if not user or len(user) > 64 or not re.match(r"^[A-Za-z0-9._@\-]+$", user):
        raise ValueError("Enter the BMC's username")
    # a saved password only goes back to the BMC it was saved for: a changed address needs it typed in again
    same = (host.lower(), port) == (str(old.get("host") or "").lower(), old.get("port"))
    pw = str(body.get("password") or "") or (old.get("password", "") if same else "")
    if not pw:
        raise ValueError("Type the password again: the address changed" if old.get("password") else "Enter the BMC's password")
    if len(pw) > 128 or "\n" in pw or "\r" in pw:
        raise ValueError("That password can't be used")
    link = str(body.get("link") or "").strip()
    if not NAME_RE.match(link):
        raise ValueError("Pick an ESXi host from the list")
    return {"id": old.get("id") or "", "label": label, "host": host, "port": port, "username": user, "password": pw,
            "verify": body.get("verify") is True, "protocol": proto, "link": link}


def save_server(body):
    """Add (no id) or change (id) a server. Tests it first; returns (server, test result)."""
    servers = load_conf()
    sid = str(body.get("id") or "")
    old = next((s for s in servers if s["id"] == sid), None) if sid else {}
    if old is None:
        raise ValueError("That server isn't in the list any more")
    if not sid and len(servers) >= MAX_SERVERS:
        raise ValueError(f"That's as many servers as the list holds ({MAX_SERVERS})")
    s = clean(body, old)
    if any(x["host"].lower() == s["host"].lower() and x.get("port") == s["port"] and x["id"] != sid for x in servers):
        raise ValueError(f"{s['host']} is already in the list")
    if s["link"] and any(x.get("link") == s["link"] and x["id"] != sid for x in servers):
        raise ValueError(f"Another BMC already shows on {s['link']}")
    r = test(s)
    if not sid:
        n = 1
        while any(x["id"] == f"bmc{n}" for x in servers):
            n += 1
        s["id"] = f"bmc{n}"
        servers.append(s)
    else:
        servers = [s if x["id"] == sid else x for x in servers]
    _write(servers)
    with _lock:
        _now.pop(s["id"], None)
    poke()
    return s, r


def remove(sid):
    servers = load_conf()
    if not any(s["id"] == sid for s in servers):
        raise ValueError("That server isn't in the list any more")
    _write([s for s in servers if s["id"] != sid])
    with _lock:
        _now.pop(sid, None)


def name_of(s, d=None):
    return s.get("label") or s.get("link", "").split(".")[0] or (d or {}).get("model") or s["host"].split(".")[0]


# ---------------------------------------------------------------- Redfish
class _Redfish:
    def __init__(self, s, timeout=12):
        self.s = s
        ctx = tlsctx.for_(s.get("verify"))
        self.ctx, self.timeout = ctx, timeout
        self.auth = "Basic " + base64.b64encode(f"{s['username']}:{s['password']}".encode()).decode()
        self.conn = None

    def _conn(self):
        if self.conn is None:
            self.conn = http.client.HTTPSConnection(self.s["host"].strip("[]"), self.s.get("port", 443), timeout=self.timeout, context=self.ctx)
        return self.conn

    def req(self, method, path, body=None):
        if not path.startswith("/redfish/"):
            raise BMCError("Unexpected link in the BMC's answer")
        data = json.dumps(body).encode() if body is not None else None
        hdr = {"Authorization": self.auth, "Accept": "application/json", "OData-Version": "4.0"}
        if data is not None:
            hdr["Content-Type"] = "application/json"
        for attempt in (1, 2):
            try:
                c = self._conn()
                c.request(method, path, body=data, headers=hdr)
                r = c.getresponse()
                raw = r.read(4_000_000)
                break
            except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
                self.close()                 # BMCs drop idle keep-alive connections: try once more
                if attempt == 2:
                    raise BMCError("The BMC closed the connection")
            except ssl.SSLCertVerificationError:
                raise BMCError("Its certificate isn't trusted (turn off \"Check the certificate\" for a self-signed one)")
            except (OSError, http.client.HTTPException) as e:
                raise BMCError(f"Can't reach it: {e}")
        if r.status == 401:
            raise BMCError("The BMC refused the username or password")
        if r.status == 403:
            raise BMCError("The BMC's user isn't allowed to do that (power buttons need an Operator or Administrator)")
        if r.status == 404:
            raise BMCError("not-found")
        if r.status >= 400:
            msg = ""
            try:
                msg = (json.loads(raw).get("error") or {}).get("message", "")
            except (ValueError, AttributeError):
                pass
            raise BMCError(f"The BMC answered {r.status}{': ' + msg if msg else ''}")
        try:
            return json.loads(raw) if raw.strip() else {}
        except ValueError:
            raise BMCError("The BMC's answer wasn't JSON (is Redfish turned on?)")

    def get(self, path):
        return self.req("GET", path)

    def close(self):
        try:
            if self.conn:
                self.conn.close()
        finally:
            self.conn = None


def _health(st):
    h = (st or {}).get("Health") or (st or {}).get("HealthRollup") or ""
    return {"Critical": "bad", "Warning": "warn"}.get(h, "")


def _present(x):
    return ((x.get("Status") or {}).get("State") or "Enabled") not in ("Absent", "Disabled", "UnavailableOffline")


def _kind(name):
    n = name.lower()
    return "cpu" if "cpu" in n or "processor" in n else "inlet" if "inlet" in n or "ambient" in n else \
        "exhaust" if "exhaust" in n else "dimm" if "dimm" in n or "memory" in n else "other"


def _num(v):
    try:
        f = float(v)
        return f if f == f else None
    except (TypeError, ValueError):
        return None


def _rf_gather(s):
    rf = _Redfish(s)
    try:
        root = rf.get("/redfish/v1/")
        vendor = root.get("Vendor") or next(iter(root.get("Oem") or {}), "") or ""
        members = lambda link: rf.get(link["@odata.id"]).get("Members") or [] if link else []
        sysl = members(root.get("Systems"))
        if not sysl:
            raise BMCError("The BMC lists no system")
        sy = rf.get(sysl[0]["@odata.id"])
        out = {"ok": True, "via": "redfish", "vendor": vendor, "model": " ".join(x for x in (sy.get("Manufacturer") or "", sy.get("Model") or "") if x).strip(),
               "serial": sy.get("SerialNumber") or "", "bios": sy.get("BiosVersion") or "",
               "power": {"On": "on", "Off": "off"}.get(sy.get("PowerState"), (sy.get("PowerState") or "").lower()),
               "health": _health(sy.get("Status")), "cpus": (sy.get("ProcessorSummary") or {}).get("Model") or "",
               "memory_gb": (sy.get("MemorySummary") or {}).get("TotalSystemMemoryGiB")}
        act = (sy.get("Actions") or {}).get("#ComputerSystem.Reset") or {}
        out["reset_types"] = act.get("ResetType@Redfish.AllowableValues") or []
        out["_reset"] = act.get("target") or ""
        temps, fans, psus, watts = [], [], [], None
        for ch in members(root.get("Chassis")):
            c = rf.get(ch["@odata.id"])
            if c.get("Thermal") and not temps and not fans:
                th = rf.get(c["Thermal"]["@odata.id"])
                for t in th.get("Temperatures") or []:
                    v = _num(t.get("ReadingCelsius"))
                    if v is None or not _present(t) or v <= 0:
                        continue
                    warn, crit = _num(t.get("UpperThresholdNonCritical")), _num(t.get("UpperThresholdCritical"))
                    lv = "bad" if crit and v >= crit else "warn" if warn and v >= warn else _health(t.get("Status"))
                    temps.append({"name": t.get("Name") or "Temp", "c": round(v, 1), "warn": warn, "crit": crit, "kind": _kind(t.get("Name") or ""), "level": lv})
                for f in th.get("Fans") or []:
                    v = _num(f.get("Reading"))
                    if v is None or not _present(f):
                        continue
                    low = _num(f.get("LowerThresholdCritical"))
                    lv = "bad" if (low and v <= low) else _health(f.get("Status"))
                    fans.append({"name": f.get("FanName") or f.get("Name") or "Fan", "value": round(v), "unit": "%" if (f.get("ReadingUnits") or "").lower().startswith("percent") else "RPM", "level": lv})
            if c.get("Power") and not psus and watts is None:
                pw = rf.get(c["Power"]["@odata.id"])
                for pc in pw.get("PowerControl") or []:
                    w = _num(pc.get("PowerConsumedWatts"))
                    if w:
                        watts = round(w)
                        break
                for p in pw.get("PowerSupplies") or []:
                    if not _present(p):
                        continue
                    psus.append({"name": p.get("Name") or "Power supply", "watts": _num(p.get("PowerInputWatts")) or _num(p.get("LastPowerOutputWatts")),
                                 "capacity": _num(p.get("PowerCapacityWatts")), "level": _health(p.get("Status")),
                                 "state": (p.get("Status") or {}).get("Health") or ""})
        out.update(temps=temps, fans=fans, psus=psus, watts=watts)
        try:
            mg = members(root.get("Managers"))
            if mg:
                m = rf.get(mg[0]["@odata.id"])
                out["firmware"] = m.get("FirmwareVersion") or ""
        except BMCError:
            pass
        return out
    finally:
        rf.close()


def _rf_action(s, what):
    rf = _Redfish(s, timeout=20)
    try:
        root = rf.get("/redfish/v1/")
        sysl = rf.get(root["Systems"]["@odata.id"]).get("Members") or []
        sy = rf.get(sysl[0]["@odata.id"])
        act = (sy.get("Actions") or {}).get("#ComputerSystem.Reset") or {}
        target = act.get("target") or sysl[0]["@odata.id"].rstrip("/") + "/Actions/ComputerSystem.Reset"
        allowed = act.get("ResetType@Redfish.AllowableValues") or []
        want = {"on": ["On"], "shutdown": ["GracefulShutdown"], "off": ["ForceOff"],
                "reset": ["ForceRestart", "GracefulRestart", "PowerCycle"]}[what]
        pick = next((w for w in want if not allowed or w in allowed), None)
        if not pick:
            raise BMCError(f"This BMC can't {ACTIONS[what].lower()} (it offers {', '.join(allowed) or 'nothing'})")
        rf.req("POST", target, {"ResetType": pick})
    finally:
        rf.close()


# ---------------------------------------------------------------- IPMI over LAN (ipmitool)
def _ipmi(s, *args, timeout=25):
    tool = shutil.which("ipmitool")
    if not tool:
        raise BMCError("ipmitool isn't installed on this dashboard's VM (sudo apt install ipmitool)")
    env = dict(os.environ, IPMI_PASSWORD=s["password"])
    cmd = [tool, "-I", "lanplus", "-H", s["host"].strip("[]"), "-p", str(s.get("port", 623)), "-U", s["username"], "-E", "-N", "3", "-R", "2", *args]
    try:
        r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise BMCError("The BMC didn't answer over IPMI")
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip().splitlines()
        e = err[-1] if err else "ipmitool failed"
        if re.search(r"RAKP|password|unauthorized|Authentication", e, re.I):
            e = "The BMC refused the username or password"
        elif re.search(r"Unable to establish|timeout|No response", e, re.I):
            e = "No IPMI session: a wrong username or password, IPMI over LAN turned off, or UDP 623 blocked"
        raise BMCError(e)
    return r.stdout


def _ipmi_gather(s):
    out = {"ok": True, "via": "ipmi", "vendor": "", "model": "", "temps": [], "fans": [], "psus": [], "watts": None,
           "reset_types": ["On", "GracefulShutdown", "ForceOff", "ForceRestart"]}
    st = _ipmi(s, "chassis", "power", "status")
    out["power"] = "on" if re.search(r"\bon\b", st, re.I) else "off" if re.search(r"\boff\b", st, re.I) else ""
    for line in _ipmi(s, "sensor").splitlines():
        col = [c.strip() for c in line.split("|")]
        if len(col) < 4:
            continue
        name, val, unit, status = col[:4]
        v = _num(val)
        if v is None:
            continue
        thr = [_num(c) for c in col[4:10]] + [None] * 6
        lv = "bad" if status in ("cr", "nr") else "warn" if status == "nc" else ""
        if unit == "degrees C":
            if v > 0:
                out["temps"].append({"name": name, "c": v, "warn": thr[3], "crit": thr[4], "kind": _kind(name), "level": lv})
        elif unit == "RPM":
            out["fans"].append({"name": name, "value": round(v), "unit": "RPM", "level": lv})
        elif unit == "Watts" and out["watts"] is None and re.search(r"power|pwr|consum", name, re.I):
            out["watts"] = round(v)
    out["health"] = "bad" if any(x["level"] == "bad" for x in out["temps"] + out["fans"]) else \
        "warn" if any(x["level"] == "warn" for x in out["temps"] + out["fans"]) else ""
    try:
        fru = _ipmi(s, "fru", "print", "0", timeout=15)
        mf = re.search(r"Product Manufacturer\s*:\s*(.+)", fru) or re.search(r"Board Mfg\s*:\s*(.+)", fru)
        pn = re.search(r"Product Name\s*:\s*(.+)", fru) or re.search(r"Board Product\s*:\s*(.+)", fru)
        out["model"] = " ".join(x.group(1).strip() for x in (mf, pn) if x)
    except BMCError:
        pass
    return out


def _ipmi_action(s, what):
    _ipmi(s, "chassis", "power", {"on": "on", "shutdown": "soft", "off": "off", "reset": "reset"}[what])


# ---------------------------------------------------------------- reading and acting
def gather(s):
    proto = s.get("protocol", "auto")
    if proto == "ipmi":
        return _ipmi_gather(s)
    try:
        return _rf_gather(s)
    except BMCError as e:
        if proto == "redfish" or "refused the username" in str(e):
            raise BMCError("This BMC doesn't have Redfish (try IPMI)") if str(e) == "not-found" else e
        if not shutil.which("ipmitool"):
            raise BMCError("No Redfish answer, and ipmitool isn't installed for IPMI" if str(e) == "not-found" else str(e))
        try:
            return _ipmi_gather(dict(s, port=623 if s.get("port", 443) == 443 else s["port"]))
        except BMCError as e2:
            raise BMCError(f"{'No Redfish' if str(e) == 'not-found' else 'Redfish: ' + str(e)}; IPMI: {e2}")


def test(s):
    d = gather(s)
    return {"via": d["via"], "model": d.get("model", ""), "power": d.get("power", ""), "temps": len(d.get("temps") or []),
            "fans": len(d.get("fans") or []), "firmware": d.get("firmware", "")}


def action(sid, what):
    """Press a power button. Raises BMCError / ValueError."""
    if what not in ACTIONS:
        raise ValueError("Unknown power action")
    s = next((x for x in load_conf() if x["id"] == sid), None)
    if not s:
        raise ValueError("That server isn't in the list any more")
    with _lock:
        via = ((_now.get(sid) or {}).get("data") or {}).get("via")
    if via == "ipmi" or s.get("protocol") == "ipmi":
        _ipmi_action(dict(s, port=623 if s.get("port", 443) == 443 else s["port"]), what)
    else:
        _rf_action(s, what)
    threading.Timer(8, poke).start()        # read it again soon, to show the new power state
    return name_of(s, ((_now.get(sid) or {}).get("data")))


def _read_one(s):
    try:
        d = gather(s)
    except BMCError as e:
        d = {"ok": False, "error": str(e)}
    except Exception as e:
        d = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    d.pop("_reset", None)
    with _lock:
        old = _now.get(s["id"])
        if not d.get("ok") and old and old["data"].get("ok") and time.time() - old["at"] < 600:
            old["data"]["stale"] = d["error"]           # keep the last good reading for a while
            return
        _now[s["id"]] = {"at": time.time(), "data": d}


def poll_once():
    servers = load_conf()
    threads = [threading.Thread(target=_read_one, args=(s,), daemon=True) for s in servers]
    for t in threads:
        t.start()
    for t in threads:
        t.join(90)
    with _lock:
        for k in [k for k in _now if k not in {s["id"] for s in servers}]:
            _now.pop(k)


def poke():
    _wake.set()


def start():
    global _started
    with _lock:
        if _started:
            return
        _started = True

    def loop():
        while True:
            try:
                if load_conf():
                    poll_once()
            except Exception:
                pass
            _wake.wait(schedule.get("bmc") * 60)
            _wake.clear()
    threading.Thread(target=loop, daemon=True).start()


def state():
    out = []
    for s in load_conf():
        with _lock:
            cur = _now.get(s["id"])
            d = dict(cur["data"]) if cur else {"ok": None}
            d["checked"] = int(cur["at"]) if cur else None
        d.update(id=s["id"], label=s.get("label", ""), host=s["host"], port=s.get("port", 443), link=s.get("link", ""),
                 name=name_of(s, d))
        out.append(d)
    return {"servers": out}
