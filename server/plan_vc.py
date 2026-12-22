"""The shutdown plan's view of vCenter: which VM is the dashboard and which is vCenter, where VMs run,
connecting, tasks, and where VMs would move (see powerplan.py)."""
import re, time
from xml.sax.saxutils import escape

import vsphere
from vsphere import NS, VCenterError, as_list
from plan_conf import CONF_FILE, _found_self, _read, _steps


def self_vm():
    """The vCenter id of the VM this dashboard runs on: set in the plan, else found from its own
    entry on the Servers tab."""
    c = _read(CONF_FILE, {})
    return c.get("self_vm") or _found_self()

def vc_vm(vms=None):
    """The vCenter id of vCenter's own VM: set in the plan, else the VM named like vCenter's address or
    with its IP address. (vms: an inventory already read.)"""
    c = _read(CONF_FILE, {})
    if c.get("vc_vm"):
        return c["vc_vm"]
    host = _host_of_url(vsphere.load_conf().get("url", ""))
    if not host:
        return ""
    try:
        import socket
        ip = host if re.match(r"^[\d.]+$", host) else socket.gethostbyname(host)
    except OSError:
        ip = ""
    if vms is None:
        try:
            cl = connect()
            try:
                vms = {ref: p for ref, p in cl.objects("VirtualMachine", ["name", "guest.ipAddress"])}
            finally:
                cl.logout()
        except VCenterError:
            return ""
    short = host.split(".")[0]
    for ref, p in vms.items():
        nm = str(p.get("name", "")).lower()
        if nm in (host, short) or nm.split(".")[0] == short or (ip and p.get("guest.ipAddress") == ip):
            return ref
    return ""

def _where(vm_ids):
    """Which host each VM is on (by name), from vCenter, or from the dashboard's last reading of it once
    vCenter is gone."""
    try:
        cl = connect()
        try:
            hosts = {ref: p.get("name") for ref, p in cl.objects("HostSystem", ["name"])}
            return {ref: hosts.get((p.get("runtime.host") or {}).get("_ref"), "") for ref, p in cl.objects("VirtualMachine", ["runtime.host"])
                    if ref in vm_ids}
        finally:
            cl.logout()
    except VCenterError:
        import collect
        got = {m.get("id"): m.get("host", "") for m in (collect._read_status().get("vsphere") or {}).get("vms") or []}
        return {v: got.get(v, "") for v in vm_ids}

def _esxi_client(c, name):
    """Logged in to one ESXi host directly, with its login from the plan."""
    lg = (c.get("logins") or {}).get(name) or (c.get("logins") or {}).get(name.split(".")[0]) or next(
        (x for h, x in (c.get("logins") or {}).items() if h.split(".")[0] == name.split(".")[0]), None)
    if not lg:
        raise VCenterError(f"no ESXi login for {name.split('.')[0]} (add one in the shutdown plan)")
    hc = vsphere.Client(f"https://{name}", verify=False)
    try:
        hc.connect(lg["username"], lg.get("password", ""))
    except VCenterError as e:           # its messages say "vCenter": here it's this host
        raise VCenterError(str(e).replace("vCenter", name.split(".")[0])) from None
    return hc

def _vc_conf():
    c = vsphere.load_conf()
    if not c.get("url"):
        raise VCenterError("vCenter isn't set up (Settings → Integrations)")
    return c

def connect():
    c = _vc_conf()
    cl = vsphere.Client(c["url"], c.get("verify", True), c.get("ca_pem", ""))
    cl.connect(c["username"], c.get("password", ""))
    return cl

def _task(cl, ref, timeout=1800, what="task"):
    """Wait for a vCenter task. Raises VCenterError with its message if it fails."""
    end = time.time() + timeout
    while time.time() < end:
        spec = ('<specSet><propSet><type>Task</type><pathSet>info.state</pathSet><pathSet>info.error</pathSet>'
                f'<pathSet>info.progress</pathSet></propSet><objectSet><obj type="Task">{escape(ref)}</obj></objectSet></specSet>')
        got = cl._retrieve(spec)
        p = got[0][1] if got else {}
        st = p.get("info.state")
        if st == "success":
            return
        if st == "error":
            err = p.get("info.error") or {}
            msg = err.get("localizedMessage") if isinstance(err, dict) else ""
            raise VCenterError(msg or f"{what} failed")
        time.sleep(3)
    raise VCenterError(f"{what} didn't finish in time")

def _start_task(cl, body):
    r = cl.call(body)
    ref = (r.findtext("v:returnval", namespaces=NS) or "").strip() if r is not None else ""
    if not ref:
        raise VCenterError("vCenter didn't start the task")
    return ref

def inventory(cl):
    """VMs, hosts and their resource pools and datastores, from vCenter."""
    vms = {ref: p for ref, p in cl.objects("VirtualMachine", ["name", "runtime.powerState", "runtime.host", "guest.toolsRunningStatus",
                                                              "datastore", "network", "summary.storage.committed", "config.template",
                                                              "guest.ipAddress"])}
    hosts = {ref: p for ref, p in cl.objects("HostSystem", ["name", "runtime.connectionState", "runtime.inMaintenanceMode",
                                                            "parent", "datastore", "summary.hardware.memorySize",
                                                            "summary.quickStats.overallMemoryUsage"])}
    crs = {ref: p for ref, p in cl.objects("ComputeResource", ["name", "resourcePool", "host"])}
    dss = {ref: p for ref, p in cl.objects("Datastore", ["name", "summary.freeSpace", "summary.accessible"])}
    return vms, hosts, crs, dss

def _refs(x):
    return [d.get("_ref") for d in as_list(x) if isinstance(d, dict)]

def _pool_of(hosts, crs, host):
    parent = (hosts.get(host, {}).get("parent") or {}).get("_ref")
    return ((crs.get(parent) or {}).get("resourcePool") or {}).get("_ref")

def _move_target(vm, vms, hosts, crs, exclude):
    """Another connected host (not in maintenance) that sees all this VM's datastores, with the most
    free memory; None if there isn't one."""
    need = set(_refs(vms[vm].get("datastore")))
    best = None
    for h, p in hosts.items():
        if h in exclude or p.get("runtime.connectionState") != "connected" or p.get("runtime.inMaintenanceMode"):
            continue
        if not need <= set(_refs(p.get("datastore"))) or not _pool_of(hosts, crs, h):
            continue
        free = (p.get("summary.hardware.memorySize") or 0) / 1048576 - (p.get("summary.quickStats.overallMemoryUsage") or 0)
        if best is None or free > best[1]:
            best = (h, free)
    return best[0] if best else None

def predict(c, vms, hosts, crs, sv=None):
    """Walk the plan in order, as it would run now: where is each VM when its own step comes?
    Moves and maintenance mode shift VMs to other hosts first (the way the plan picks a host).
    Returns {vm_id: host_ref} for the plan's VMs (and the dashboard's), and a set of the VMs that go
    off before their step (their host went down and they couldn't move)."""
    where = {v: (p.get("runtime.host") or {}).get("_ref") for v, p in vms.items() if p.get("runtime.powerState") == "poweredOn"}
    down, off, at = set(), set(), {}
    for st in c["stages"]:
        for members, _ in _steps(st):
            for m in members:
                if m["kind"] == "vm" and m.get("action") == "move" and m["id"] in where:
                    where[m["id"]] = m["host"]
            for m in members:
                if m["kind"] == "vm" and m.get("action") != "move" and m["id"] in where and m["id"] not in off:
                    at[m["id"]] = where[m["id"]]
                    off.add(m["id"])
            for m in members:
                if m["kind"] != "host":
                    continue
                h = m["id"]
                for v in [v for v, x in where.items() if x == h and v not in off]:
                    t = _move_target(v, vms, hosts, crs, down | {h}) if m.get("maint") else None
                    if t:
                        where[v] = t
                    elif v != sv:
                        off.add(v)
                down.add(h)
    for v, h in where.items():
        at.setdefault(v, h)
    return at, {v for v in off if v not in at}

def _host_of_url(url):
    m = re.match(r"^https?://([^/:]+)", url or "")
    return m.group(1).lower() if m else ""
