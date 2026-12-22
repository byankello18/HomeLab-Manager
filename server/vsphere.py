"""
vCenter (vSphere 7/8) client in plain Python: just the few SOAP calls the dashboard needs
(vim25 PropertyCollector over container views). Reading needs only the Read-only role; the
shutdown plan (powerplan.py) also uses this client to shut things down, with the extra
permissions listed in Settings → Integrations → vCenter.

Settings live in /var/lib/homelabmgr/vcenter.json (mode 600):
  {"url": "https://vcenter.example.lan", "username": "...", "password": "...",
   "verify": true, "ca_pem": "", "snapshot_days": 7, "hidden": ["vm-123", ...]}
"""
import json, os, re, ssl, tempfile, time, urllib.error, urllib.request
import tlsctx
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from xml.sax.saxutils import escape

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
CONF_FILE = os.path.join(STATE_DIR, "vcenter.json")
NS = {"s": "http://schemas.xmlsoap.org/soap/envelope/", "v": "urn:vim25",
      "xsi": "http://www.w3.org/2001/XMLSchema-instance"}
XSI_TYPE = "{http://www.w3.org/2001/XMLSchema-instance}type"
TIMEOUT = 30

HOST_PROPS = ["name", "overallStatus", "runtime.connectionState", "runtime.inMaintenanceMode",
              "runtime.bootTime", "summary.quickStats.overallCpuUsage", "summary.quickStats.overallMemoryUsage",
              "summary.hardware.cpuMhz", "summary.hardware.numCpuCores", "summary.hardware.memorySize",
              "summary.hardware.model", "summary.hardware.cpuModel", "summary.hardware.numCpuPkgs",
              "summary.config.product.fullName", "triggeredAlarmState",
              "runtime.healthSystemRuntime.systemHealthInfo.numericSensorInfo",
              "config.network.vnic", "config.network.pnic", "config.network.vswitch", "config.network.proxySwitch",
              "config.network.dnsConfig", "config.dateTimeInfo.ntpConfig.server",
              "config.service.service"]
CLUSTER_PROPS = ["name", "host", "overallStatus"]
DS_PROPS = ["name", "overallStatus", "summary.capacity", "summary.freeSpace", "summary.accessible",
            "summary.type", "host"]
VM_PROPS = ["name", "overallStatus", "config.template", "config.guestFullName", "config.instanceUuid",
            "runtime.powerState", "runtime.host", "runtime.bootTime", "guest.hostName", "guest.ipAddress",
            "guest.net", "guest.toolsRunningStatus", "guest.toolsVersionStatus2",
            "summary.config.numCpu", "summary.config.memorySizeMB", "summary.runtime.maxCpuUsage",
            "summary.quickStats.overallCpuUsage", "summary.quickStats.guestMemoryUsage",
            "summary.storage.committed", "snapshot", "triggeredAlarmState"]


class VCenterError(Exception):
    pass


# ------------------------------------------------------------------ settings
def load_conf():
    try:
        with open(CONF_FILE) as f:
            c = json.load(f)
            return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def save_conf(conf):
    os.makedirs(STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".vcenter-")
    with os.fdopen(fd, "w") as f:
        json.dump(conf, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONF_FILE)


def public_conf(conf=None):
    c = conf if conf is not None else load_conf()
    return {"configured": bool(c.get("url")), "url": c.get("url", ""), "username": c.get("username", ""),
            "has_password": bool(c.get("password")), "verify": c.get("verify", True),
            "has_ca": bool(c.get("ca_pem")), "snapshot_days": int(c.get("snapshot_days") or 7),
            "hidden": list(c.get("hidden") or [])}


def normalize_url(url):
    url = (url or "").strip().rstrip("/")
    if not url:
        raise ValueError("Enter vCenter's address")
    if not re.match(r"^https?://", url):
        url = "https://" + url
    m = re.match(r"^(https?://[A-Za-z0-9.\-]+(?::\d{1,5})?)(/.*)?$", url)
    if not m:
        raise ValueError("Enter vCenter's address, like vcenter.example.lan")
    return m.group(1)


# ------------------------------------------------------------------ SOAP plumbing
def _value(el):
    """vim25 XML -> Python. Arrays become lists, data objects dicts, references
    {'_ref': id, '_type': type}, numbers and booleans their Python types."""
    t = el.get(XSI_TYPE, "")
    kids = list(el)
    multi = set()
    if t.startswith("ArrayOf"):
        return [_value(k) for k in kids]
    if el.get("type") is not None and not kids:          # ManagedObjectReference
        return {"_ref": (el.text or "").strip(), "_type": el.get("type")}
    if kids:          # data object; a repeated element is an array (one item stays a plain value: use as_list)
        out = {}
        for k in kids:
            tag = k.tag.split("}", 1)[-1]
            v = _value(k)
            if tag in out:
                out[tag] = (out[tag] if isinstance(out[tag], list) and tag in multi else [out[tag]]) + [v]
                multi.add(tag)
            else:
                out[tag] = v
        return out
    text = el.text or ""
    tt = t.split(":")[-1]
    if tt in ("int", "long", "short", "byte"):
        try:
            return int(text)
        except ValueError:
            return text
    if tt in ("float", "double"):
        try:
            return float(text)
        except ValueError:
            return text
    if tt == "boolean":
        return text.strip() == "true"
    return text


def as_list(x):
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def iso_to_epoch(s):
    if not s or not isinstance(s, str):
        return None
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)", s)
    if not m:
        return None
    import calendar
    epoch = calendar.timegm(tuple(int(x) for x in m.groups()) + (0, 0, 0))
    tz = re.search(r"([+-])(\d\d):(\d\d)$", s)
    if tz:
        off = int(tz.group(2)) * 3600 + int(tz.group(3)) * 60
        epoch -= off if tz.group(1) == "+" else -off
    return epoch


class Client:
    def __init__(self, url, verify=True, ca_pem=""):
        self.url = normalize_url(url) + "/sdk"
        if url.startswith("http://"):
            self.ctx = None
        elif not verify:
            self.ctx = tlsctx.insecure()
        else:
            self.ctx = tlsctx.verified(ca_pem or None)
        self.cookie = None
        self.sc = None

    def call(self, body):
        env = ('<?xml version="1.0" encoding="UTF-8"?>'
               '<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" '
               'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns="urn:vim25">'
               f'<soapenv:Body>{body}</soapenv:Body></soapenv:Envelope>')
        req = urllib.request.Request(self.url, data=env.encode(), method="POST", headers={
            "Content-Type": "text/xml; charset=utf-8", "SOAPAction": "urn:vim25/8.0.0.0"})
        if self.cookie:
            req.add_header("Cookie", self.cookie)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT, context=self.ctx) as r:
                raw = r.read()
                c = r.headers.get("Set-Cookie")
        except urllib.error.HTTPError as e:
            raw, c = e.read(), None
            if e.code != 500:                  # SOAP faults come back as 500 with a body
                raise VCenterError(f"vCenter answered HTTP {e.code}")
        except ssl.SSLCertVerificationError as e:
            raise VCenterError("vCenter's certificate isn't trusted (" + str(e.verify_message or e) + "). "
                               "Paste vCenter's CA certificate in Settings, or turn off certificate checking.")
        except (urllib.error.URLError, OSError) as e:
            reason = getattr(e, "reason", e)
            raise VCenterError(f"Couldn't reach vCenter: {reason}")
        if c:
            m = re.search(r"vmware_soap_session=\"?([^\";]+)\"?", c)
            if m:
                self.cookie = f'vmware_soap_session="{m.group(1)}"'
        try:
            root = ET.fromstring(raw)
        except ET.ParseError:
            raise VCenterError("vCenter sent something that isn't SOAP (is that the right address?)")
        body_el = root.find("s:Body", NS)
        if body_el is None:
            raise VCenterError("vCenter sent an empty reply")
        fault = body_el.find("s:Fault", NS)
        if fault is not None:
            msg = (fault.findtext("faultstring") or "").strip()
            raise VCenterError(msg or "vCenter returned an error")
        return body_el[0] if len(body_el) else None

    @staticmethod
    def mor(t, v):
        return f'<_this type="{escape(t)}">{escape(v)}</_this>'

    def connect(self, username, password):
        resp = self.call('<RetrieveServiceContent><_this type="ServiceInstance">ServiceInstance</_this>'
                         '</RetrieveServiceContent>')
        rv = resp.find("v:returnval", NS)
        if rv is None:
            raise VCenterError("That doesn't look like vCenter (no service content)")
        self.sc = {k.tag.split("}", 1)[-1]: (k.text or "").strip() for k in rv if k.get("type")}
        about = rv.find("v:about", NS)
        self.about = {k.tag.split("}", 1)[-1]: (k.text or "") for k in about} if about is not None else {}
        try:
            r = self.call(f'<Login>{self.mor("SessionManager", self.sc["sessionManager"])}'
                          f'<userName>{escape(username)}</userName><password>{escape(password)}</password></Login>')
            self.session_key = (r.findtext("v:returnval/v:key", namespaces=NS) or "").strip() if r is not None else ""
        except VCenterError as e:
            if "incorrect user name or password" in str(e).lower() or "InvalidLogin" in str(e):
                raise VCenterError("vCenter rejected the username or password")
            raise

    def logout(self):
        try:
            if self.sc and self.cookie:
                self.call(f'<Logout>{self.mor("SessionManager", self.sc["sessionManager"])}</Logout>')
        except VCenterError:
            pass

    def _container_view(self, kind):
        resp = self.call(f'<CreateContainerView>{self.mor("ViewManager", self.sc["viewManager"])}'
                         f'<container type="Folder">{escape(self.sc["rootFolder"])}</container>'
                         f'<type>{kind}</type><recursive>true</recursive></CreateContainerView>')
        return (resp.find("v:returnval", NS).text or "").strip()

    def _destroy_view(self, view):
        try:
            self.call(f'<DestroyView>{self.mor("ContainerView", view)}</DestroyView>')
        except VCenterError:
            pass

    def _retrieve(self, spec):
        """RetrievePropertiesEx with paging. Returns [(ref, {prop: value})]."""
        pc = self.sc["propertyCollector"]
        out, token = [], None
        resp = self.call(f'<RetrievePropertiesEx>{self.mor("PropertyCollector", pc)}{spec}'
                         '<options><maxObjects>500</maxObjects></options></RetrievePropertiesEx>')
        while True:
            rv = resp.find("v:returnval", NS) if resp is not None else None
            if rv is None:
                break
            for obj in rv.findall("v:objects", NS):
                ref = (obj.find("v:obj", NS).text or "").strip()
                props = {}
                for ps in obj.findall("v:propSet", NS):
                    props[ps.findtext("v:name", namespaces=NS)] = _value(ps.find("v:val", NS))
                out.append((ref, props))
            token = rv.findtext("v:token", namespaces=NS)
            if not token:
                break
            resp = self.call(f'<ContinueRetrievePropertiesEx>{self.mor("PropertyCollector", pc)}'
                             f'<token>{escape(token)}</token></ContinueRetrievePropertiesEx>')
        return out

    def objects(self, kind, props):
        view = self._container_view(kind)
        try:
            spec = ('<specSet><propSet><type>' + kind + '</type>'
                    + "".join(f"<pathSet>{p}</pathSet>" for p in props) + '</propSet>'
                    f'<objectSet><obj type="ContainerView">{escape(view)}</obj><skip>true</skip>'
                    '<selectSet xsi:type="TraversalSpec"><name>view</name><type>ContainerView</type>'
                    '<path>view</path><skip>false</skip></selectSet></objectSet></specSet>')
            return self._retrieve(spec)
        finally:
            self._destroy_view(view)

    def alarm_names(self, refs):
        if not refs:
            return {}
        spec = ('<specSet><propSet><type>Alarm</type><pathSet>info.name</pathSet></propSet>'
                + "".join(f'<objectSet><obj type="Alarm">{escape(r)}</obj></objectSet>' for r in refs)
                + '</specSet>')
        try:
            return {ref: p.get("info.name", ref) for ref, p in self._retrieve(spec)}
        except VCenterError:
            return {}


# ------------------------------------------------------------------ performance history
PERF_STEP = 300                      # vCenter's "past day" interval: 5-minute averages kept for a day
PERF_COUNTERS = {"cpu.usage.average": "cpu", "mem.usage.average": "mem", "net.usage.average": "net"}
PERF_BATCH = 20                      # vCenter refuses historical queries over 64 entity-metrics by default


def _perf_counter_ids(cl):
    resp = cl.call(f'<QueryPerfCounterByLevel>{cl.mor("PerformanceManager", cl.sc["perfManager"])}'
                   '<level>1</level></QueryPerfCounterByLevel>')
    ids = {}
    for rv in resp.findall("v:returnval", NS):
        name = ".".join([rv.findtext("v:groupInfo/v:key", "", NS), rv.findtext("v:nameInfo/v:key", "", NS),
                         rv.findtext("v:rollupType", "", NS)])
        if name in PERF_COUNTERS:
            ids[int(rv.findtext("v:key", "0", NS))] = PERF_COUNTERS[name]
    return ids


def _iso(ts):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))


def _query_perf(cl, entities, counters, start, end):
    """entities: [(type, ref)] -> {ref: {metric: {bucket_ts: value}}}"""
    specs = "".join(
        f'<querySpec><entity type="{t}">{escape(ref)}</entity><startTime>{_iso(start)}</startTime>'
        f'<endTime>{_iso(end)}</endTime>'
        + "".join(f"<metricId><counterId>{cid}</counterId><instance></instance></metricId>" for cid in counters)
        + f"<intervalId>{PERF_STEP}</intervalId><format>normal</format></querySpec>"
        for t, ref in entities)
    resp = cl.call(f'<QueryPerf>{cl.mor("PerformanceManager", cl.sc["perfManager"])}{specs}</QueryPerf>')
    out = {}
    for rv in (resp.findall("v:returnval", NS) if resp is not None else []):
        ref = (rv.findtext("v:entity", "", NS) or "").strip()
        stamps = [iso_to_epoch(si.findtext("v:timestamp", "", NS)) for si in rv.findall("v:sampleInfo", NS)]
        series = out.setdefault(ref, {})
        for val in rv.findall("v:value", NS):
            cid = int(val.findtext("v:id/v:counterId", "0", NS))
            metric = counters.get(cid)
            if not metric:
                continue
            nums = [x.text for x in val.findall("v:value", NS)]
            pts = series.setdefault(metric, {})
            for ts, n in zip(stamps, nums):
                try:
                    v = int(n)
                except (TypeError, ValueError):
                    continue
                if ts is None or v < 0:          # -1 = no data for that sample
                    continue
                # cpu and mem come in hundredths of a percent; net in KB/s -> Mbit/s
                pts[ts // PERF_STEP * PERF_STEP] = round(v / 100, 1) if metric != "net" else round(v * 8 / 1000, 3)
    return out


def perf_history(cl, hosts, vms):
    """24 h of 5-minute CPU/memory/network for hosts and powered-on VMs."""
    counters = _perf_counter_ids(cl)
    if not counters:
        return {}
    end = int(time.time())
    start = end - 86400 - PERF_STEP
    entities = [("HostSystem", h["id"]) for h in hosts if h.get("connection") == "connected"] + \
               [("VirtualMachine", v["id"]) for v in vms if v.get("power") == "poweredOn"]
    per_call = max(1, PERF_BATCH // len(counters))
    batches = [entities[i:i + per_call] for i in range(0, len(entities), per_call)]
    out = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for part in ex.map(lambda b: _query_perf(cl, b, counters, start, end), batches):
            out.update(part)
    try:
        old = (load_history().get("series") or {})
        old = {ref: {m: pts for m, pts in ms.items()} for ref, ms in old.items()}
        for ref, ms in nic_history(cl, hosts, counters, old).items():
            out.setdefault(ref, {}).update(ms)
    except Exception as e:
        print(f"vCenter per-NIC history: {e}", file=__import__("sys").stderr)
    return out


NIC_RE = re.compile(r"^vmnic\d+$")


def _query_inst(cl, refs, cid, start, end, interval):
    """One counter for every instance of each host -> {ref: {instance: {bucket: [values]}}}"""
    specs = "".join(
        f'<querySpec><entity type="HostSystem">{escape(ref)}</entity><startTime>{_iso(start)}</startTime>'
        f'<endTime>{_iso(end)}</endTime><metricId><counterId>{cid}</counterId><instance>*</instance></metricId>'
        f"<intervalId>{interval}</intervalId><format>normal</format></querySpec>" for ref in refs)
    resp = cl.call(f'<QueryPerf>{cl.mor("PerformanceManager", cl.sc["perfManager"])}{specs}</QueryPerf>')
    out = {}
    for rv in (resp.findall("v:returnval", NS) if resp is not None else []):
        ref = (rv.findtext("v:entity", "", NS) or "").strip()
        stamps = [iso_to_epoch(si.findtext("v:timestamp", "", NS)) for si in rv.findall("v:sampleInfo", NS)]
        for val in rv.findall("v:value", NS):
            inst = (val.findtext("v:id/v:instance", "", NS) or "").strip()
            if not NIC_RE.match(inst):
                continue
            b = out.setdefault(ref, {}).setdefault(inst, {})
            for ts, n in zip(stamps, [x.text for x in val.findall("v:value", NS)]):
                try:
                    v = int(n)
                except (TypeError, ValueError):
                    continue
                if ts is None or v < 0:
                    continue
                b.setdefault(ts // PERF_STEP * PERF_STEP, []).append(v * 8 / 1000)      # KB/s -> Mbit/s
    return out


def nic_history(cl, hosts, counters, old):
    """24 h of network use for each physical NIC of each host, as "nic:vmnic0" series.
    vCenter keeps per-NIC numbers for the past day only at statistics level 3, so this also reads the
    hosts' real-time numbers (20-second samples, about the last hour) on every check and keeps them,
    building up the day by itself."""
    cid = next((k for k, m in counters.items() if m == "net"), None)
    refs = [h["id"] for h in hosts if h.get("connection") == "connected"]
    if not cid or not refs:
        return {}
    end = int(time.time())
    got = {}
    for interval, start in ((PERF_STEP, end - 86400 - PERF_STEP), (20, end - 3900)):
        try:
            for i in range(0, len(refs), 8):
                for ref, insts in _query_inst(cl, refs[i:i + 8], cid, start, end, interval).items():
                    for inst, buckets in insts.items():
                        dst = got.setdefault(ref, {}).setdefault("nic:" + inst, {})
                        for ts, vals in buckets.items():
                            if interval == 20 and ts + PERF_STEP > end:
                                continue          # the 5 minutes still filling up: wait for the whole bucket
                            dst[ts] = round(sum(vals) / len(vals), 3)
        except VCenterError:
            continue                              # past-day per-NIC data isn't kept at lower statistics levels
    cut = end - 86400 - PERF_STEP
    for ref, ms in (old or {}).items():         # keep what earlier checks collected
        for m, pts in ms.items():
            if not m.startswith("nic:") or ref not in refs:
                continue
            dst = got.setdefault(ref, {}).setdefault(m, {})
            for ts, v in pts:
                if ts >= cut and ts not in dst:
                    dst[ts] = v
    return got


def save_history(series):
    """Into the shared history database (history.py), as source "vc"."""
    import history
    history.put_series("vc", series)


def load_history(since=0):
    """{"fetched", "step", "series": {ref: {metric: [[ts, v]]}}}, from the history database. The JSON file
    earlier versions kept is imported the first time."""
    import history
    return {"fetched": history.fetched("vc"), "step": PERF_STEP, "series": history.get_series("vc", since)}


# ------------------------------------------------------------------ shaping the data
def _key_name(k, kind):
    k = k if isinstance(k, str) else ""
    return k.split(f"key-vim.host.{kind}-", 1)[-1]


def _nics(p):
    """The host's physical network cards: name, link speed (0 = down), and what they carry."""
    uses = {}
    for sw in as_list(p.get("config.network.vswitch")):
        if not isinstance(sw, dict):
            continue
        pgs = [_key_name(g, "PortGroup") for g in as_list(sw.get("portgroup"))]
        for k in as_list(sw.get("pnic")):
            uses[_key_name(k, "PhysicalNic")] = {"switch": sw.get("name", ""), "portgroups": [g for g in pgs if g][:8]}
    for sw in as_list(p.get("config.network.proxySwitch")):
        if not isinstance(sw, dict):
            continue
        for k in as_list(sw.get("pnic")):
            uses[_key_name(k, "PhysicalNic")] = {"switch": sw.get("dvsName", "") or "Distributed switch", "portgroups": []}
    out = []
    for n in as_list(p.get("config.network.pnic")):
        if not isinstance(n, dict) or not n.get("device"):
            continue
        ls = n.get("linkSpeed")
        try:
            speed = int(ls.get("speedMb")) if isinstance(ls, dict) else 0
        except (TypeError, ValueError):
            speed = 0
        u = uses.get(n["device"], {})
        out.append({"name": n["device"], "speed": speed, "mac": n.get("mac", "") if isinstance(n.get("mac"), str) else "",
                    "driver": n.get("driver", "") if isinstance(n.get("driver"), str) else "",
                    "switch": u.get("switch", ""), "portgroups": u.get("portgroups", [])})
    out.sort(key=lambda n: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", n["name"])])
    return out



def _alarms(state, names):
    out = []
    for a in as_list(state):
        if not isinstance(a, dict) or a.get("overallStatus") not in ("red", "yellow"):
            continue
        ref = (a.get("alarm") or {}).get("_ref", "")
        out.append({"name": names.get(ref, "Alarm"), "status": a["overallStatus"],
                    "time": iso_to_epoch(a.get("time")), "acknowledged": a.get("acknowledged") in (True, "true")})
    return out


def _snapshots(info):
    flat = []

    def walk(nodes, depth):
        for n in as_list(nodes):
            if not isinstance(n, dict):
                continue
            ref = n.get("snapshot")
            flat.append({"id": ref.get("_ref", "") if isinstance(ref, dict) else str(ref or ""),
                         "name": n.get("name", ""), "created": iso_to_epoch(n.get("createTime")),
                         "description": (n.get("description") or "")[:200]})
            walk(n.get("childSnapshotList"), depth + 1)
    if isinstance(info, dict):
        walk(info.get("rootSnapshotList"), 0)
    flat.sort(key=lambda s: s["created"] or 0)
    return flat


def _ips(p):
    ips = []
    for nic in as_list(p.get("guest.net")):
        if isinstance(nic, dict):
            for ip in as_list(nic.get("ipAddress")):
                if isinstance(ip, str) and ip not in ips and ":" not in ip:
                    ips.append(ip)
    if isinstance(p.get("guest.ipAddress"), str) and p["guest.ipAddress"] not in ips:
        ips.insert(0, p["guest.ipAddress"])
    return ips


def gather(conf):
    """Everything the dashboard shows from vCenter, or raises VCenterError."""
    cl = Client(conf["url"], conf.get("verify", True), conf.get("ca_pem", ""))
    cl.connect(conf["username"], conf.get("password", ""))
    try:
        with ThreadPoolExecutor(max_workers=4) as ex:
            fh = ex.submit(cl.objects, "HostSystem", HOST_PROPS)
            fd = ex.submit(cl.objects, "Datastore", DS_PROPS)
            fv = ex.submit(cl.objects, "VirtualMachine", VM_PROPS)
            fc = ex.submit(cl.objects, "ClusterComputeResource", CLUSTER_PROPS)
            hosts_raw, ds_raw, vms_raw = fh.result(), fd.result(), fv.result()
            try:
                clusters_raw = fc.result()
            except VCenterError:
                clusters_raw = []
        alarm_refs = set()
        for _, p in hosts_raw + vms_raw:
            for a in as_list(p.get("triggeredAlarmState")):
                if isinstance(a, dict) and a.get("alarm"):
                    alarm_refs.add(a["alarm"].get("_ref"))
        names = cl.alarm_names(sorted(r for r in alarm_refs if r))
        return _shape(cl, hosts_raw, ds_raw, vms_raw, clusters_raw, names, True)
    finally:
        cl.logout()


def _shape(cl, hosts_raw, ds_raw, vms_raw, clusters_raw, names, want_perf):
    now = int(time.time())
    host_name = {}
    hosts = []
    for ref, p in hosts_raw:
        host_name[ref] = p.get("name", ref)
        mhz = (p.get("summary.hardware.cpuMhz") or 0) * (p.get("summary.hardware.numCpuCores") or 0)
        mem = p.get("summary.hardware.memorySize") or 0
        sensors = []
        for s in as_list(p.get("runtime.healthSystemRuntime.systemHealthInfo.numericSensorInfo")):
            if not isinstance(s, dict):
                continue
            st = ((s.get("healthState") or {}).get("key") or "").lower()
            if st in ("yellow", "red"):
                sensors.append({"name": s.get("name", "sensor"), "type": s.get("sensorType", ""), "status": st})
        boot = iso_to_epoch(p.get("runtime.bootTime"))
        # management IP: vmk0, or the first VMkernel adapter with an address
        vnics = [n for n in as_list(p.get("config.network.vnic")) if isinstance(n, dict)]
        vnics.sort(key=lambda n: (n.get("device") != "vmk0", n.get("device", "")))
        mgmt = ""
        for n in vnics:
            ip = ((n.get("spec") or {}).get("ip") or {}).get("ipAddress")
            if isinstance(ip, str) and ip:
                mgmt = ip
                break
        dns = p.get("config.network.dnsConfig") or {}
        dns = [a for a in as_list(dns.get("address") if isinstance(dns, dict) else None) if isinstance(a, str)]
        services = {sv.get("key"): sv for sv in as_list(p.get("config.service.service")) if isinstance(sv, dict)}
        nics = _nics(p)
        def svc(key):
            sv = services.get(key)
            if not sv:
                return None
            return {"running": sv.get("running") in (True, "true"), "policy": sv.get("policy", "")}
        hosts.append({
            "id": ref, "name": p.get("name", ref), "status": p.get("overallStatus", "gray"),
            "connection": p.get("runtime.connectionState", ""), "maintenance": bool(p.get("runtime.inMaintenanceMode")),
            "uptime": now - boot if boot else None, "version": p.get("summary.config.product.fullName", ""),
            "model": p.get("summary.hardware.model", ""), "cores": p.get("summary.hardware.numCpuCores"),
            "cpu_model": " ".join(str(p.get("summary.hardware.cpuModel") or "").split()),
            "sockets": p.get("summary.hardware.numCpuPkgs"),
            "cpu_pct": round(100 * (p.get("summary.quickStats.overallCpuUsage") or 0) / mhz, 1) if mhz else None,
            "mem_pct": round(100 * (p.get("summary.quickStats.overallMemoryUsage") or 0) * 1048576 / mem, 1) if mem else None,
            "mem_total": mem, "sensors": sensors,
            "mgmt_ip": mgmt, "dns": dns, "nics": nics,
            "ntp_servers": [x for x in as_list(p.get("config.dateTimeInfo.ntpConfig.server")) if isinstance(x, str)],
            "ntp": svc("ntpd"), "ssh": svc("TSM-SSH"), "shell": svc("TSM"),
            "alarms": _alarms(p.get("triggeredAlarmState"), names)})
    hosts.sort(key=lambda h: h["name"].lower())

    clusters = []
    for ref, p in clusters_raw:
        members = sorted(host_name.get(m.get("_ref"), "") for m in as_list(p.get("host")) if isinstance(m, dict))
        clusters.append({"id": ref, "name": p.get("name", ref), "status": p.get("overallStatus", "gray"),
                         "hosts": [m for m in members if m]})
    clusters.sort(key=lambda c: c["name"].lower())
    in_cluster = {h: c["name"] for c in clusters for h in c["hosts"]}
    for h in hosts:
        h["cluster"] = in_cluster.get(h["name"], "")

    datastores = []
    for ref, p in ds_raw:
        cap, free = p.get("summary.capacity") or 0, p.get("summary.freeSpace") or 0
        datastores.append({
            "id": ref, "name": p.get("name", ref), "status": p.get("overallStatus", "gray"),
            "type": p.get("summary.type", ""), "accessible": p.get("summary.accessible", True) is not False,
            "capacity": cap, "free": free, "pct": round(100 * (cap - free) / cap, 1) if cap else None,
            "hosts": sorted(host_name.get((m.get("key") or {}).get("_ref"), "") for m in as_list(p.get("host"))
                            if isinstance(m, dict))})
    datastores.sort(key=lambda d: d["name"].lower())

    vms = []
    for ref, p in vms_raw:
        if p.get("config.template"):
            continue
        maxmhz = p.get("summary.runtime.maxCpuUsage") or 0
        memmb = p.get("summary.config.memorySizeMB") or 0
        on = p.get("runtime.powerState") == "poweredOn"
        boot = iso_to_epoch(p.get("runtime.bootTime"))
        vms.append({
            "id": ref, "uuid": p.get("config.instanceUuid", ""), "name": p.get("name", ref),
            "status": p.get("overallStatus", "gray"), "power": p.get("runtime.powerState", ""),
            "host": host_name.get((p.get("runtime.host") or {}).get("_ref"), ""),
            "guest_os": p.get("config.guestFullName", ""),
            "hostname": p.get("guest.hostName", "") if isinstance(p.get("guest.hostName"), str) else "",
            "ips": _ips(p),
            "tools": p.get("guest.toolsRunningStatus", ""), "tools_version": p.get("guest.toolsVersionStatus2", ""),
            "cpus": p.get("summary.config.numCpu"), "mem_mb": memmb,
            "cpu_pct": round(100 * (p.get("summary.quickStats.overallCpuUsage") or 0) / maxmhz, 1) if on and maxmhz else None,
            # guest memory use is reported by VMware Tools; 0 means it isn't reporting
            "mem_pct": round(100 * p["summary.quickStats.guestMemoryUsage"] / memmb, 1)
                       if on and memmb and p.get("summary.quickStats.guestMemoryUsage") else None,
            "storage": p.get("summary.storage.committed"),
            "uptime": now - boot if on and boot else None,
            "snapshots": _snapshots(p.get("snapshot")),
            "alarms": _alarms(p.get("triggeredAlarmState"), names)})
    vms.sort(key=lambda v: v["name"].lower())
    if want_perf:
        try:
            save_history(perf_history(cl, hosts, vms))
        except (VCenterError, OSError) as e:
            print(f"vCenter performance history: {e}", file=__import__("sys").stderr)
    return {"ok": True, "checked": now, "vcenter": getattr(cl, "about", {}).get("fullName", ""),
            "clusters": clusters, "hosts": hosts, "datastores": datastores, "vms": vms}


def collect():
    """For collect.py: None if vCenter isn't set up, else the status block (with ok/error)."""
    conf = load_conf()
    if not conf.get("url"):
        return None
    try:
        data = gather(conf)
    except VCenterError as e:
        return {"ok": False, "error": str(e), "checked": int(time.time())}
    except Exception as e:                       # never let vCenter break the VM checks
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "checked": int(time.time())}
    data["snapshot_days"] = int(conf.get("snapshot_days") or 7)
    data["hidden"] = list(conf.get("hidden") or [])
    return data


def test(conf):
    """Log in and count things. Returns a short summary or raises VCenterError."""
    cl = Client(conf["url"], conf.get("verify", True), conf.get("ca_pem", ""))
    cl.connect(conf["username"], conf.get("password", ""))
    try:
        n_hosts = len(cl.objects("HostSystem", ["name"]))
        n_vms = len(cl.objects("VirtualMachine", ["name"]))
    finally:
        cl.logout()
    return {"vcenter": getattr(cl, "about", {}).get("fullName", ""), "hosts": n_hosts, "vms": n_vms}
