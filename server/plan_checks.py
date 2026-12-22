"""The shutdown plan's Checks: vCenter permissions, DRS, and whether each step can run (see powerplan.py)."""
import time
from xml.sax.saxutils import escape

import vsphere
from vsphere import NS, VCenterError, as_list
from plan_conf import PRIVS, _steps, load_conf
from plan_vc import _pool_of, _refs, connect, inventory, predict, self_vm, vc_vm


def _check_privs(cl, c, sv, need, vms, hosts, crs, dss, add):
    """Has vCenter's account got each permission on the very things the plan acts on? (A role given
    on a datacenter or cluster counts; one on vCenter's top level is inherited by all of them.)"""
    wants = {}          # (type, ref) -> {priv key}
    want = lambda t, ref, k: ref and wants.setdefault((t, ref), set()).add(k)   # noqa: E731

    def nets(vm):
        for n in as_list(vms.get(vm, {}).get("network")):
            if isinstance(n, dict):
                want(n.get("_type") or "Network", n.get("_ref"), "net")
    for s in c["stages"]:
        for m in s["members"]:
            if m["kind"] == "vm" and m.get("action") == "move":
                want("VirtualMachine", m["id"], "migrate")
                want("ResourcePool", _pool_of(hosts, crs, m["host"]), "pool")
                if m.get("datastore"):
                    want("Datastore", m["datastore"], "ds")
                nets(m["id"])
            elif m["kind"] == "vm":
                want("VirtualMachine", m["id"], "vm")
            else:
                want("HostSystem", m["id"], "host")
                if m.get("maint"):          # its running VMs move to the other hosts
                    for v, p in vms.items():
                        if (p.get("runtime.host") or {}).get("_ref") == m["id"] and p.get("runtime.powerState") == "poweredOn" and v != sv:
                            want("VirtualMachine", v, "migrate")
                            nets(v)
                    for h in hosts:
                        if h != m["id"]:
                            want("ResourcePool", _pool_of(hosts, crs, h), "pool")
    wants = {k: v for k, v in wants.items() if k[1]}
    privs = sorted({PRIVS[k][0] for v in wants.values() for k in v})
    if not privs:
        return
    am = escape(cl.sc.get("authorizationManager", "AuthorizationManager"))
    sess = escape(getattr(cl, "session_key", ""))
    try:
        r = cl.call(f'<HasPrivilegeOnEntities><_this type="AuthorizationManager">{am}</_this>'
                    + "".join(f'<entity type="{escape(t)}">{escape(ref)}</entity>' for t, ref in wants)
                    + f'<sessionId>{sess}</sessionId>' + "".join(f"<privId>{p}</privId>" for p in privs) + '</HasPrivilegeOnEntities>')
        got = {}
        for rv in (r.findall("v:returnval", NS) if r is not None else []):
            d = vsphere._value(rv)
            ent = (d.get("entity") or {}).get("_ref")
            for pa in as_list(d.get("privAvailability")):
                got[(ent, pa.get("privId"))] = pa.get("isGranted") in (True, "true")
    except VCenterError:
        got = None          # an old vCenter: ask about its top level instead
    if got is None:
        try:
            r = cl.call(f'<HasPrivilegeOnEntity><_this type="AuthorizationManager">{am}</_this>'
                        f'<entity type="Folder">{escape(cl.sc["rootFolder"])}</entity><sessionId>{sess}</sessionId>'
                        + "".join(f"<privId>{p}</privId>" for p in privs) + '</HasPrivilegeOnEntity>')
            top = [(x.text or "").strip() == "true" for x in r.findall("v:returnval", NS)] if r is not None else []
        except VCenterError:
            top = []
        if len(top) != len(privs):
            return add(None, "Couldn't check vCenter's permissions")
        got = {(ref, p): ok for p, ok in zip(privs, top) for _, ref in wants}
    names = {**{ref: p.get("name", ref) for ref, p in vms.items()}, **{ref: p.get("name", ref).split(".")[0] for ref, p in hosts.items()},
             **{ref: p.get("name", ref) for ref, p in dss.items()}}
    for cr in crs.values():         # a cluster's (or a lone host's) own resource pool
        who = cr.get("name") or ", ".join(names.get(h, h) for h in _refs(cr.get("host")))
        names.setdefault((cr.get("resourcePool") or {}).get("_ref"), f"{who.split('.')[0] if cr.get('name') else who}'s resource pool" if who else "a resource pool")
    missing = {}
    for (t, ref), keys in wants.items():
        for k in keys:
            if not got.get((ref, PRIVS[k][0])):
                missing.setdefault(k, []).append(names.get(ref) or ("its network" if k == "net" else ref))
    if not missing:
        return add(True, "vCenter's account has the permissions the plan needs")
    parts = [f"{PRIVS[k][1]} (on {', '.join(sorted(set(v))[:3])}{'…' if len(set(v)) > 3 else ''})" for k, v in sorted(missing.items())]
    add(False, "vCenter's account is missing permissions", "add " + "; ".join(parts) + ". Give the role on vCenter's top level with "
        "Propagate to children, or on each of these (Settings → Integrations → vCenter lists them)")
DRS_LEVEL = {"manual": "manual", "partiallyAutomated": "partially automated", "fullyAutomated": "fully automated"}

def _check_drs(cl, host_members, hosts, add):
    """Hosts the plan puts in maintenance mode: is their cluster's DRS fully automated, so vCenter
    moves running VMs off by itself? The plan moves them first anyway; DRS catches any it couldn't."""
    maint = {m["id"]: m["name"] for m in host_members if m.get("maint")}
    if not maint:
        return
    by_cl, alone = {}, []
    for h, name in sorted(maint.items(), key=lambda x: x[1]):
        par = (hosts.get(h, {}).get("parent") or {})
        if par.get("_type") == "ClusterComputeResource":
            by_cl.setdefault(par.get("_ref"), []).append(name)
        elif h in hosts:
            alone.append(name)
    if by_cl:
        try:
            cls = dict(cl.objects("ClusterComputeResource", ["name", "configuration.drsConfig.enabled",
                                                             "configuration.drsConfig.defaultVmBehavior"]))
        except VCenterError as e:
            add(None, "Can't read the clusters' DRS settings", str(e))
            cls = None
        for ref, names in by_cl.items() if cls is not None else ():
            p = cls.get(ref) or {}
            cn = p.get("name", ref)
            on = p.get("configuration.drsConfig.enabled") in (True, "true")
            lvl = p.get("configuration.drsConfig.defaultVmBehavior") or ""
            hint = f"in vCenter: {cn} → Configure → vSphere DRS → Edit" + ("" if on else ", turn it on") + ", set Fully Automated"
            if on and lvl == "fullyAutomated":
                add(True, f"DRS on {cn} is fully automated: VMs move off hosts going into maintenance mode")
            elif on:
                add(None, f"DRS on {cn} is set to {DRS_LEVEL.get(lvl, lvl or 'not fully automated')}: VMs won't move off "
                          f"{', '.join(names)} on their own in maintenance mode", hint)
            else:
                add(None, f"DRS is off on {cn}: VMs won't move off {', '.join(names)} on their own in maintenance mode", hint)
    if alone:
        add(None, "Not in a cluster, so no DRS: " + ", ".join(alone),
            "the plan still moves their VMs first; any it can't move hold up maintenance mode")

def forget_checks():
    """The vCenter settings changed: the next look at the plan checks again."""
    _checks.update(at=0, list=[])
_checks = {"at": 0, "list": []}

def checks(fresh=False):
    """Is everything the plan uses ready? [{ok: True|False|None(warn), text, hint}]"""
    if not fresh and time.time() - _checks["at"] < 300:
        return _checks["list"]
    import ups, webpush
    c = load_conf()
    out = []
    add = lambda ok, text, hint="": out.append({"ok": ok, "text": text, "hint": hint})   # noqa: E731
    u = ups.state()
    if not u.get("configured"):
        add(False, "No UPS set up", "Settings → Integrations → UPS")
    elif not u.get("ok"):
        add(False, "The UPS can't be read right now", u.get("error") or "")
    else:
        add(True, f"The UPS reads {round(u['charge'])}% battery" if u.get("charge") is not None else "The UPS can be read")
    if not webpush.devices():
        add(None, "No connected devices: you won't get the plan's alerts", "Monitoring → Connected devices")
    _check_nas(c, add)
    vm_members = [m for s in c["stages"] for m in s["members"] if m["kind"] == "vm"]
    host_members = [m for s in c["stages"] for m in s["members"] if m["kind"] == "host"]
    move_members = [(s, m) for s in c["stages"] for m in s["members"] if m.get("action") == "move"]
    need = set()
    if any(m.get("action") != "move" for m in vm_members):
        need.add("vm")
    if host_members:
        need.add("host")
    if move_members or any(m.get("maint") for m in host_members):
        need |= {"migrate", "pool", "ds", "net"}
    _check_pve(c, add)
    sv = self_vm()
    need_login = {}         # host name -> (check level if there's no login, why it's needed)
    import vsphere
    if not vsphere.load_conf().get("url") and not vm_members and not host_members:
        cl = None           # no vCenter, and nothing in the plan needs it
    else:
        try:
            cl = connect()
        except VCenterError as e:
            add(False, "vCenter can't be reached", str(e))
            cl = None
    if cl:
        try:
            vms, hosts, crs, dss = inventory(cl)
            if need:
                _check_privs(cl, c, sv, need, vms, hosts, crs, dss, add)
            gone = [m["name"] for m in vm_members if m["id"] not in vms] + [m["name"] for m in host_members if m["id"] not in hosts]
            if gone:
                add(False, "Not in vCenter any more: " + ", ".join(gone), "take them out of the plan")
            if sv and sv in vms:
                add(True, f"This dashboard's own VM: {vms[sv].get('name')}")
            elif not sv:
                add(None, "Can't tell which VM is this dashboard's", "pick it in the plan")
            for st, m in move_members:              # can each move happen?
                v, h, target = vms.get(m["id"]), hosts.get(m["host"]), m.get("host_name") or m["host"]
                if not v:
                    continue                        # already listed as not in vCenter
                if not h or h.get("runtime.connectionState") != "connected":
                    add(False, f"{st['name']}: {target} isn't connected in vCenter, so {m['name']} can't move there")
                    continue
                if h.get("runtime.inMaintenanceMode"):
                    add(False, f"{st['name']}: {target} is in maintenance mode, so {m['name']} can't move there")
                    continue
                needb = v.get("summary.storage.committed") or 0
                if m.get("datastore"):
                    d = dss.get(m["datastore"])
                    if not d or m["datastore"] not in _refs(h.get("datastore")):
                        add(False, f"{st['name']}: {target} can't use {m.get('ds_name')}")
                    elif (d.get("summary.freeSpace") or 0) < needb * 1.1:
                        add(False, f"{st['name']}: {m.get('ds_name')} has {(d.get('summary.freeSpace') or 0) // 2**30} GB free; {m['name']} needs about {needb // 2**30} GB")
                    else:
                        add(True, f"{target} can take {m['name']} · {(d.get('summary.freeSpace') or 0) // 2**30} GB free on {m.get('ds_name')}, it needs about {max(1, needb // 2**30)} GB")
                elif not set(_refs(v.get("datastore"))) <= set(_refs(h.get("datastore"))):
                    add(False, f"{st['name']}: {target} can't see {m['name']}'s datastore", "pick a datastore to move it to")
                else:
                    add(True, f"{target} can take {m['name']}")
            _check_drs(cl, host_members, hosts, add)
            # what comes after vCenter's own VM is off: done through each host's ESXi login, or not at all
            vcv = vc_vm(vms)
            hn = {ref: p.get("name", ref) for ref, p in hosts.items()}
            if vcv and vcv in vms:
                add(True, f"vCenter's own VM: {vms[vcv].get('name')}")
            elif any(s["members"] for s in c["stages"]):
                add(None, "Can't tell which VM is vCenter", "pick it in the plan, so it's shut down through its host")
            order = [(i, k) for i, s in enumerate(c["stages"]) for k in range(len(_steps(s)))]
            pos = lambda i, m: order.index((i, m.get("step", 0)))   # noqa: E731
            vc_at = next((pos(i, m) for i, s in enumerate(c["stages"]) for m in s["members"]
                          if m["kind"] == "vm" and m["id"] == vcv and m.get("action") != "move"), None)
            if vc_at is not None:
                after = [(i, m) for i, s in enumerate(c["stages"]) for m in s["members"]
                         if pos(i, m) > vc_at or (pos(i, m) == vc_at and m["kind"] == "host")]
                late = [m["name"] for _, m in after if m["kind"] == "host" and m.get("maint")]
                if late:
                    add(None, "Maintenance mode needs vCenter, which is off by then: " + ", ".join(late), "do those hosts in an earlier step")
                late_moves = [m["name"] for _, m in after if m.get("action") == "move"]
                if late_moves:
                    add(False, "These moves come after vCenter is off, so they can't happen: " + ", ".join(late_moves), "move them to an earlier step")
                at, lost = predict(c, vms, hosts, crs, sv)       # where each VM is by its own step
                vc_now = hn.get((vms.get(vcv, {}).get("runtime.host") or {}).get("_ref"), "")
                vc_host = hn.get(at.get(vcv), "")
                if vcv in lost:
                    add(False, f"{vms[vcv].get('name')} (vCenter) is on {vc_now.split('.')[0]}, which goes down before vCenter's own step, "
                               "and there's no other host it can move to", "shut vCenter down before that host, or make room for it elsewhere")
                elif vc_host and vc_host != vc_now:
                    add(True, f"vCenter moves from {vc_now.split('.')[0]} to {vc_host.split('.')[0]} before its step, so it's shut down through {vc_host.split('.')[0]}")
                if vc_host:
                    need_login.setdefault(vc_host, (False, "to shut vCenter down through it"))
                for _, m in after:
                    if m["kind"] == "vm" and m.get("action") != "move":
                        h = hn.get(at.get(m["id"]) or (vms.get(m["id"], {}).get("runtime.host") or {}).get("_ref"), "")
                        if h:
                            need_login[h] = (False, f"to shut {m['name']} down through it, after vCenter is off")
                    elif m["kind"] == "host":
                        need_login[m["name"]] = (False, "to shut it down after vCenter is off")
            # the dashboard's host, stage by stage (it may be moved on the way)
            my_host = (vms.get(sv, {}).get("runtime.host") or {}).get("_ref") if sv else None
            for i, s in enumerate(c["stages"]):
                my_host = next((m["host"] for m in s["members"] if m.get("action") == "move" and m["id"] == sv), my_host)
                if any(m["kind"] == "host" and m["id"] == my_host for m in s["members"]) and i < len(c["stages"]) - 1:
                    add(None, f"{s['name']} shuts down the dashboard's own host, so the stages after it won't run")
            in_plan = {m["id"] for m in vm_members} | ({sv} if sv else set())
            left = sorted(p.get("name", ref) for ref, p in vms.items() if ref not in in_plan and not p.get("config.template")
                          and p.get("runtime.powerState") == "poweredOn")
            if left and c["stages"]:
                add(None, "Not in any stage: " + ", ".join(left), "they stay on until their host shuts down")
        except VCenterError as e:
            add(False, f"vCenter: {e}")
        finally:
            cl.logout()
    for m in host_members:
        need_login.setdefault(m["name"], (None, "only needed if vCenter is off by the time it shuts down"))
    for nm, (level, why) in sorted(need_login.items()):
        lg = (c.get("logins") or {}).get(nm) or next((x for h, x in (c.get("logins") or {}).items() if h.split(".")[0] == nm.split(".")[0]), None)
        if not lg:
            add(level, f"No ESXi login for {nm}", why)
            continue
        try:
            hc = vsphere.Client(f"https://{nm}", verify=False)
            hc.connect(lg["username"], lg.get("password", ""))
            hc.logout()
            add(True, f"The ESXi login for {nm} works")
        except VCenterError as e:
            add(False, f"The ESXi login for {nm} doesn't work", str(e).replace("vCenter", nm.split(".")[0]))
    _checks.update(at=time.time(), list=out)
    return out

def options():
    """For the plan editor: every VM and host in vCenter (with datastores per host), TrueNAS servers, and
    Proxmox guests and nodes. Without vCenter, just the others."""
    import proxmox, vsphere
    pve = proxmox.plan_options()
    if not vsphere.load_conf().get("url"):
        return {"self_vm": "", "vc_vm": "", "then": {}, "vms": [], "hosts": [], "truenas": _nas_list(), "proxmox": pve, "no_vcenter": True}
    try:
        cl = connect()
        try:
            vms, hosts, crs, dss = inventory(cl)
        finally:
            cl.logout()
    except VCenterError as e:
        if not pve["guests"] and not pve["nodes"]:
            raise
        return {"self_vm": "", "vc_vm": "", "then": {}, "vms": [], "hosts": [], "truenas": _nas_list(), "proxmox": pve,
                "no_vcenter": True, "vc_error": str(e)}
    hn = {ref: p.get("name", ref) for ref, p in hosts.items()}
    at, _ = predict(load_conf(), vms, hosts, crs, self_vm())
    return {"self_vm": self_vm(), "vc_vm": vc_vm(vms), "then": {v: hn.get(h, "") for v, h in at.items() if h},
            "vms": sorted(({"id": ref, "name": p.get("name", ref), "power": p.get("runtime.powerState"),
                            "host": hn.get((p.get("runtime.host") or {}).get("_ref"), "")}
                           for ref, p in vms.items() if not p.get("config.template")), key=lambda x: x["name"].lower()),
            "truenas": _nas_list(), "proxmox": pve,
            "hosts": sorted(({"id": ref, "name": p.get("name", ref), "connected": p.get("runtime.connectionState") == "connected",
                              "datastores": sorted(({"id": d, "name": dss.get(d, {}).get("name", d), "free": dss.get(d, {}).get("summary.freeSpace")}
                                                    for d in _refs(p.get("datastore")) if d in dss), key=lambda x: x["name"].lower())}
                             for ref, p in hosts.items()), key=lambda x: x["name"].lower())}


def _nas_list():
    import truenas
    return [{"id": x["id"], "name": truenas.name_of(x), "host": x["host"], "has_shutdown_key": bool(x.get("shutdown_key"))}
            for x in truenas.load_conf()]


def _check_nas(c, add):
    """Each TrueNAS server in the plan: is it still set up, and may its key shut it down?"""
    import truenas
    servers = {x["id"]: x for x in truenas.load_conf()}
    for m in [m for st in c["stages"] for m in st["members"] if m["kind"] == "truenas"]:
        x = servers.get(m["id"])
        if not x:
            add(False, f"{m['name']} isn't in Settings → Integrations → TrueNAS any more", "take it out of the plan")
            continue
        if not truenas.answers(x):
            add(None, f"{m['name']} is off right now, so its key can't be checked")
            continue
        ok, txt = truenas.can_shutdown(x)
        verdict = "can be shut down" if ok else "may not be able to shut down" if ok is None else "can't be shut down"
        add(ok, f"{m['name']}: {verdict}", txt)


def _check_pve(c, add):
    """Proxmox guests and nodes in the plan: still there, reachable, and may the token power them off?"""
    import proxmox
    mem = [(i, s, m) for i, s in enumerate(c["stages"]) for m in s["members"] if m["kind"] in ("pveguest", "pvenode")]
    if not mem:
        return
    st = {d["id"]: d for d in proxmox.state()["servers"]}
    opts = proxmox.plan_options()
    gids, nids = {o["id"]: o for o in opts["guests"]}, {o["id"]: o for o in opts["nodes"]}
    for sid in sorted({m["id"].split(":")[0] for _, _, m in mem}):
        d = st.get(sid)
        if not d:
            add(False, "A Proxmox connection in the plan isn't set up any more", "take its guests and nodes out of the plan")
        elif d.get("ok") is False:
            add(False, f"Proxmox ({d.get('name')}) can't be reached", d.get("error") or "")
        elif d.get("ok"):
            srv = next((x for x in proxmox.load_conf() if x["id"] == sid), None)
            cl = proxmox.Client(srv)
            need = {"VM.PowerMgmt": any(m["kind"] == "pveguest" and m["id"].startswith(sid + ":") for _, _, m in mem),
                    "Sys.PowerMgmt": any(m["kind"] == "pvenode" and m["id"].startswith(sid + ":") for _, _, m in mem)}
            p = proxmox._privs(cl, "/")
            lacking = [k for k, v in need.items() if v and p is not None and k not in p]
            if lacking:
                add(False, f"The Proxmox token for {d.get('name')} lacks " + " and ".join(lacking), "README → Proxmox has the role to give it")
            elif any(need.values()):
                add(True, f"The Proxmox token for {d.get('name')} may power off " + " and ".join(("guests" if k == "VM.PowerMgmt" else "nodes") for k, v in need.items() if v))
    gone = [m["name"] for _, _, m in mem if (m["kind"] == "pveguest" and m["id"] not in gids) or (m["kind"] == "pvenode" and m["id"] not in nids)]
    if gone:
        add(False, "Not in Proxmox any more: " + ", ".join(gone), "take them out of the plan")
    me = proxmox.self_node()
    order = [(i, k) for i, s in enumerate(c["stages"]) for k in range(len(_steps(s)))]
    pos = lambda i, m: order.index((i, m.get("step", 0)))   # noqa: E731
    for i, s, m in mem:
        if m["kind"] != "pvenode":
            continue
        if m["id"] == me and i < len(c["stages"]) - 1:
            add(None, f"{s['name']} shuts down {m['name']}, the Proxmox node the dashboard runs on, so the stages after it won't run")
        o = nids.get(m["id"])
        srv = next((x for x in proxmox.load_conf() if x["id"] == m["id"].split(":")[0]), {})
        single = bool(srv) and len(proxmox.urls(srv)) < 2      # with other nodes' addresses it moves on to one of them
        if o and o["via"] and single:
            later = [x["name"] for j, t, x in mem if x["kind"] in ("pvenode", "pveguest") and x["id"].split(":")[0] == m["id"].split(":")[0]
                     and x is not m and pos(j, x) > pos(i, m)]
            if later:
                add(False, f"{m['name']} has to shut down last: the dashboard reaches Proxmox through it. Later: " + ", ".join(later),
                    "put it in the last step, or connect through another node")
