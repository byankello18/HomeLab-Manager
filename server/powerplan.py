"""The shutdown plan (Monitoring tab): shut things down in stages as the UPS battery drains.

Everything is set by the user (powerplan.json, mode 600):
  armed       off: the plan does nothing (UPS alerts still come through)
  stages      in order, each starting as soon as the UPS is on battery or at a battery level, with
              its members in steps: step 2 starts once step 1 has finished (VMs off, moves done),
              and after an optional wait. The members:
              VMs to move to another host (and datastore), this dashboard's own included
              VMs to stop (guest shutdown, then power off after a wait / guest shutdown only / power off)
              ESXi hosts (shut down; or first enter maintenance mode, moving its running VMs to other
              hosts and shutting down the ones that can't move, then shut down once it's in it)
              TrueNAS servers (a clean shutdown through TrueNAS's own API, watched until it stops
              answering; needs a full admin's API key: truenas.py's shutdown key)
  logins      ESXi logins, for shutting hosts down once vCenter itself is off

A thread in the API watches the UPS (ups.py reads it every 15 seconds by default). When it goes on battery the
run starts; each stage runs once the battery is at or below its level (all remaining ones at once if
the UPS says the battery is low), strictly in order. If power comes back, the stages that haven't
started never do, and nothing is turned back on. Each step is sent as an alert (monitor.notify).
The run is kept in powerplan-run.json, so it carries on if the API restarts mid-run.
"""
import json, re, secrets, threading, time
from xml.sax.saxutils import escape

from plan_checks import _checks, checks, forget_checks, options  # noqa: F401
from plan_conf import CONF_FILE, DRY_FILE, HAND_FILE, MODES, RUNS_FILE, RUN_FILE, VERIFIED_FILE, _found_self, _name, _read, _steps, _write, load_conf, public_conf  # noqa: F401
from plan_vc import _esxi_client, _move_target, _pool_of, _refs, _start_task, _task, _where, connect, inventory, self_vm, vc_vm  # noqa: F401
from vsphere import VCenterError


EVERY = 10
_lock = threading.RLock()
_started = False
_threads = {}


# ---------- settings ----------


def save_conf(body):
    """Check and save the whole plan from the page. A blank ESXi password keeps the saved one."""
    old = load_conf()
    c = {"armed": bool(body.get("armed")), "self_vm": _name(body.get("self_vm"), 40), "vc_vm": _name(body.get("vc_vm"), 40)}
    stages, seen, last, last_name = [], set(), 101, ""
    for i, s in enumerate(body.get("stages") or []):
        nm = _name(s.get("name")) or f"Stage {i + 1}"
        on_batt = bool(s.get("on_batt"))
        try:
            pct = int(s.get("pct") or 100) if on_batt else int(s.get("pct"))
        except (TypeError, ValueError):
            raise ValueError(f"{nm}: enter a battery level") from None
        if not 1 <= pct <= 100:
            raise ValueError(f"{nm}: the battery level is between 1% and 100%")
        if on_batt and last <= 100:
            raise ValueError(f"{nm} starts as soon as the UPS is on battery, so it can't come after {last_name}: move it up")
        if not on_batt:
            if pct > last:
                raise ValueError(f"{nm} runs at {pct}%, after a stage at {last}%: put the higher level first")
            last, last_name = pct, nm
        mode = s.get("mode") if s.get("mode") in MODES else "guest_off"
        try:
            wait = max(1, min(60, int(s.get("wait_min") or 5)))
        except (TypeError, ValueError):
            wait = 5
        members = []
        for x in s.get("members") or []:
            kind = x.get("kind")
            mid = _name(x.get("id"), 40)
            act = "move" if kind == "vm" and x.get("action") == "move" else "stop"
            if kind not in ("vm", "host", "truenas", "pveguest", "pvenode") or not re.match(r"^[\w.:-]+$", mid):
                raise ValueError(f"{nm}: a member isn't valid")
            if kind in ("pveguest", "pvenode"):
                import proxmox
                if not any(c_["id"] == mid.split(":")[0] for c_ in proxmox.load_conf()):
                    raise ValueError(f"{nm}: {_name(x.get('name')) or mid} isn't in Settings → Integrations → Proxmox any more")
                if kind == "pveguest" and any(o["self"] and o["id"] == mid for o in proxmox.plan_options()["guests"]):
                    raise ValueError("This dashboard runs in that Proxmox guest, so the plan can't shut it down (it goes down with its node)")
            if kind == "truenas":
                import truenas
                if not any(t_["id"] == mid for t_ in truenas.load_conf()):
                    raise ValueError(f"{nm}: {_name(x.get('name')) or mid} isn't in Settings → Integrations → TrueNAS any more")
            if (kind, mid, act) in seen:
                raise ValueError(f"{_name(x.get('name')) or mid} is {'moved in' if act == 'move' else 'in'} more than one stage")
            seen.add((kind, mid, act))
            mem = {"kind": kind, "id": mid, "name": _name(x.get("name")) or mid}
            try:
                mem["step"] = max(0, min(9, int(x.get("step") or 0)))
            except (TypeError, ValueError):
                mem["step"] = 0
            if act == "move":
                if not re.match(r"^[\w.:-]+$", str(x.get("host") or "")):
                    raise ValueError(f"{nm}: pick the host to move {mem['name']} to")
                mem.update(action="move", host=_name(x["host"], 40), host_name=_name(x.get("host_name")),
                           datastore=_name(x.get("datastore"), 40) if re.match(r"^[\w.:-]*$", str(x.get("datastore") or "")) else "",
                           ds_name=_name(x.get("ds_name")))
            if kind == "host":
                mem["maint"] = bool(x.get("maint"))
                try:
                    mem["maint_wait_min"] = max(1, min(120, int(x.get("maint_wait_min") or 15)))
                except (TypeError, ValueError):
                    mem["maint_wait_min"] = 15
                mem["fallback"] = "skip" if x.get("fallback") == "skip" else "force"
            members.append(mem)
        # steps: keep the ones that have members, in order, renumbered 0, 1, 2…; each with its wait after it
        waits = []
        for x in (s.get("steps") or []):
            try:
                waits.append(max(0, min(60, int((x or {}).get("wait") or 0))))
            except (TypeError, ValueError):
                waits.append(0)
        used = sorted({m["step"] for m in members})
        steps = [{"wait": waits[k] if k < len(waits) else 0} for k in used] or [{"wait": 0}]
        for m in members:
            m["step"] = used.index(m["step"])
        steps[-1]["wait"] = 0
        stages.append({"id": _name(s.get("id"), 20) or secrets.token_hex(4), "name": nm, "on_batt": on_batt, "pct": pct, "mode": mode,
                       "wait_min": wait, "steps": steps, "members": members})
    if len(stages) > 20:
        raise ValueError("Up to 20 stages")
    c["stages"] = stages
    logins = {}
    for h, x in (body.get("logins") or {}).items():
        h = _name(h, 253)
        user = _name((x or {}).get("username"), 80)
        if not h or not user:
            continue
        pw = (x or {}).get("password") or ((old.get("logins") or {}).get(h) or {}).get("password") or ""
        logins[h] = {"username": user, "password": pw}
    c["logins"] = logins
    sv = c["self_vm"] or _found_self()
    if sv and any(m["kind"] == "vm" and m["id"] == sv and m.get("action") != "move" for s in stages for m in s["members"]):
        raise ValueError("This dashboard's own VM can't be shut down by the plan (it can be moved, or go down with its host)")
    vc = c["vc_vm"]
    if vc and any(m["kind"] == "vm" and m["id"] == vc and m.get("action") == "move" for s in stages for m in s["members"]):
        raise ValueError("vCenter's own VM can't be moved by the plan (shut it down, or leave it to its host)")
    if running():
        raise ValueError("The plan is running: stop it before changing it")
    _write(CONF_FILE, c, 0o600)
    return c


# ---------- what's where ----------


# ---------- running state ----------
_run = None     # the real run: one object shared by the loop, its stage threads and Stop


def _cur():
    global _run
    with _lock:
        if _run is None:
            _run = _read(RUN_FILE, {})
        return _run


def load_run():
    """A copy of the real run, safe to hand out while threads change it."""
    with _lock:
        return json.loads(json.dumps(_cur()))


def running():
    return bool(_cur().get("active"))


def last_run():
    """The newest finished run (as in state()["runs"][0]), without the rest of state()."""
    runs = _read(RUNS_FILE, [])
    return runs[-1] if runs else None


def _save_run(r):
    with _lock:
        _write(HAND_FILE if r.get("hand") else DRY_FILE if r.get("dry") else RUN_FILE, r)


def _log(r, text, level="info", stage=None):
    with _lock:
        r.setdefault("log", []).append({"t": int(time.time()), "text": text, "level": level, "stage": stage})
        r["log"] = r["log"][-300:]
        _save_run(r)


def monitor_and(xs):
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _alert(title, body, level="warn", dry=False):
    import monitor
    try:
        if dry:
            return
        monitor.notify("plan", title, body, level, "/#monitoring/plan")
    except Exception as e:
        print(f"shutdown plan alert: {e}", flush=True)


def _sig(st):
    """What a stage does, so a test only counts for the stage as it was tested (its name aside)."""
    import hashlib
    return hashlib.sha1(json.dumps({k: v for k, v in st.items() if k not in ("name", "id")}, sort_keys=True).encode()).hexdigest()[:16]


def _record_tests(r):
    """A dry run, a Run now or a real run just ended: note how each stage it ran went, kept apart by
    kind (a dry run only shows the plan makes sense; Run now and a real outage show it works)."""
    c = load_conf()
    by_id = {s["id"]: s for s in c["stages"]}
    kind = "dry" if r.get("dry") else "hand" if r.get("hand") else "real"
    ver = _read(VERIFIED_FILE, {})
    for sid, rec in (r.get("stages") or {}).items():
        st = by_id.get(sid)
        if not st or rec.get("state") not in ("done", "failed"):
            continue
        ver.setdefault(sid, {})[kind] = {"ok": rec["state"] == "done", "at": rec.get("ended") or int(time.time()), "by": r.get("by", ""),
                          "sig": _sig(st), "members": rec.get("members") or {}}
    ver = {k: v for k, v in ver.items() if k in by_id}
    _write(VERIFIED_FILE, ver)


def verified(c=None):
    """Each stage's last dry run / Run now / real run, where the stage hasn't changed since:
    {stage id: {"dry"|"hand"|"real": {ok, at, by, members}}}."""
    c = c or load_conf()
    ver = _read(VERIFIED_FILE, {})
    out = {}
    for s in c["stages"]:
        got = {k: v for k, v in (ver.get(s["id"]) or {}).items() if isinstance(v, dict) and v.get("sig") == _sig(s)}
        if got:
            out[s["id"]] = got
    return out


def _finish(r, reason):
    # finished or stopped while still on battery: don't start again until the power has come back
    r.update(active=False, ended=int(time.time()), reason=reason, rearm=reason != "power back" and not r.get("dry") and not r.get("hand"))
    _save_run(r)
    try:
        _record_tests(r)
    except Exception as e:
        print(f"shutdown plan: noting how the stages went: {e}", flush=True)
    runs = _read(RUNS_FILE, [])
    runs.append({k: r.get(k) for k in ("id", "dry", "hand", "by", "started", "ended", "reason", "stages", "lowest")})
    _write(RUNS_FILE, runs[-20:])


# ---------- doing it ----------
def _vm_stop_on_host(c, r, sid, host, vm, name, mode, wait_min, dry):
    """One VM, through the ESXi host it's on (vCenter's own VM, or any VM once vCenter is gone)."""
    if not host:
        return "failed: don't know which host it's on"
    try:
        hc = _esxi_client(c, host)
    except VCenterError as e:
        return f"failed: {e}"
    try:
        if dry and vm in (r.get("_moved_name") or {}) and r["_moved_name"][vm] == host:
            # a dry run: it only gets to this host when an earlier step really moves it, so it isn't there now.
            # The login to that host works, which is what this step needs.
            return f"would shut down (through {host.split('.')[0]}, once it has moved there)"
        res = _vm_stop(hc, r, sid, vm, name, mode, wait_min, dry, where=host.split(".")[0])
        return res + (f" (through {host.split('.')[0]})" if not res.startswith("failed") else "")
    except VCenterError as e:
        return f"failed: {e}"
    finally:
        hc.logout()


def _vm_stop(cl, r, sid, vm, name, mode, wait_min, dry, where="vCenter"):
    """One VM: stop it the stage's way. Returns 'off' | 'failed: why'."""
    vms = {ref: p for ref, p in cl.objects("VirtualMachine", ["name", "runtime.powerState", "guest.toolsRunningStatus"])}
    if vm not in vms:           # gone and made again under another id (or on ESXi, its own ids): find it by name
        vm = next((ref for ref, p in vms.items() if p.get("name") == name), None)
    if not vm:
        return f"failed: not found in {where}"
    p = vms[vm]
    if p.get("runtime.powerState") != "poweredOn":
        return "off (was already)"
    tools = p.get("guest.toolsRunningStatus") == "guestToolsRunning"
    if dry:
        return {"guest_off": "would shut down" + ("" if tools else " (power off: VMware Tools isn't running)"),
                "guest": "would shut down" if tools else "failed: VMware Tools isn't running, so no clean shutdown",
                "off": "would power off"}[mode]
    if mode in ("guest_off", "guest") and tools:
        try:
            cl.call(f'<ShutdownGuest>{cl.mor("VirtualMachine", vm)}</ShutdownGuest>')
        except VCenterError as e:
            if mode == "guest":
                return f"failed: {e}"
        end = time.time() + wait_min * 60
        while time.time() < end:
            time.sleep(5)
            st = {ref: q for ref, q in cl.objects("VirtualMachine", ["runtime.powerState"])}.get(vm, {})
            if st.get("runtime.powerState") != "poweredOn":
                return "off"
        if mode == "guest":
            return f"failed: still running after {wait_min} min"
    elif mode == "guest":
        return "failed: VMware Tools isn't running, so no clean shutdown"
    try:
        _task(cl, _start_task(cl, f'<PowerOffVM_Task>{cl.mor("VirtualMachine", vm)}</PowerOffVM_Task>'), 300, "Power off")
        return "powered off"
    except VCenterError as e:
        return f"failed: {e}"


def _esxi_shutdown(c, name, force=True):
    """Shut a host down by logging in to it directly (vCenter may be off by now)."""
    hc = _esxi_client(c, name)
    try:
        hs = hc.objects("HostSystem", ["name"])
        if not hs:
            raise VCenterError("ESXi didn't list itself")
        hc.call(f'<ShutdownHost_Task>{hc.mor("HostSystem", hs[0][0])}<force>{"true" if force else "false"}</force></ShutdownHost_Task>')
    finally:
        hc.logout()


def _host_stop(c, r, sid, mem, dry, self_vm_id, assume_off=frozenset(), vc_gone=False):
    """One host: (maintenance mode, moving its VMs off first, then) shut down. vc_gone: a dry run
    past vCenter's own shutdown, so it's as if vCenter can't be reached."""
    name = mem["name"]
    cl = None
    try:
        if vc_gone:
            raise VCenterError("vCenter is off by then")
        cl = connect()
    except VCenterError as e:
        if mem.get("maint"):
            _log(r, f"{name}: vCenter can't be reached ({e}), so no maintenance mode", "warn", sid)
            if mem.get("fallback") == "skip":
                return "skipped: no maintenance mode without vCenter"
        if dry:
            try:
                _esxi_client(c, name).logout()
            except VCenterError as e2:
                return f"failed: {e2}"
            return "would shut down (directly: vCenter is off by then)"
        try:
            _esxi_shutdown(c, name)
            return "shutting down (directly)"
        except VCenterError as e2:
            return f"failed: {e2}"
    try:
        vms, hosts, crs, _ = inventory(cl)
        h = mem["id"] if mem["id"] in hosts else next((ref for ref, p in hosts.items() if p.get("name") == name), None)
        if not h:
            return "failed: not found in vCenter"
        if hosts[h].get("runtime.connectionState") != "connected":
            return "off (not connected)"
        if mem.get("maint") and not hosts[h].get("runtime.inMaintenanceMode"):
            moved = (r.get("_moved") or {}) if dry else {}      # a dry run: where earlier steps would have put VMs
            down = set(r.get("_down") or []) if dry else set()
            on = [v for v, p in vms.items() if moved.get(v, (p.get("runtime.host") or {}).get("_ref")) == h
                  and p.get("runtime.powerState") == "poweredOn" and v not in assume_off]
            moves, stops = [], []
            for v in on:
                t = _move_target(v, vms, hosts, crs, {h} | down)
                (moves if t else stops).append((v, t))
            names = lambda lst: ", ".join(vms[v].get("name", v) for v, _ in lst) or "none"   # noqa: E731
            if dry:
                for v, t in moves:
                    r.setdefault("_moved", {})[v] = t
                    r.setdefault("_moved_name", {})[v] = hosts[t].get("name", t)
                r.setdefault("_off", []).extend(v for v, _ in stops)
                r.setdefault("_down", []).append(h)
                return ((f"would move {names(moves)}, " if moves else "would ") + (f"shut down {names(stops)}, " if stops else "")
                        + "enter maintenance mode, then shut down")
            _log(r, f"{name}: moving {names(moves)} to other hosts" + (f", shutting down {names(stops)} (they can't move)" if stops else ""), "info", sid)
            errs = []

            def move(v, t):
                try:
                    _task(cl, _start_task(cl, f'<RelocateVM_Task>{cl.mor("VirtualMachine", v)}<spec>'
                                              f'<pool type="ResourcePool">{escape(_pool_of(hosts, crs, t))}</pool>'
                                              f'<host type="HostSystem">{escape(t)}</host></spec><priority>highPriority</priority></RelocateVM_Task>'),
                          1800, f"Moving {vms[v].get('name')}")
                except VCenterError as e:
                    errs.append(f"{vms[v].get('name')}: {e}")
            def halt(v):
                res = _vm_stop(cl, r, sid, v, vms[v].get("name"), "guest_off", 5, False)
                if res.startswith("failed"):
                    errs.append(f"{vms[v].get('name')}: {res}")
            ths = [threading.Thread(target=move, args=x, daemon=True) for x in moves]
            ths += [threading.Thread(target=halt, args=(v,), daemon=True) for v, _ in stops if v != self_vm_id]
            for t in ths:
                t.start()
            for t in ths:
                t.join()
            for e in errs:
                _log(r, f"{name}: {e}", "warn", sid)
            try:
                cl.call(f'<EnterMaintenanceMode_Task>{cl.mor("HostSystem", h)}<timeout>0</timeout>'
                        '<evacuatePoweredOffVms>false</evacuatePoweredOffVms></EnterMaintenanceMode_Task>')
            except VCenterError as e:
                _log(r, f"{name}: maintenance mode: {e}", "warn", sid)
            end = time.time() + mem.get("maint_wait_min", 15) * 60
            inmaint = False
            while time.time() < end:
                st = {ref: p for ref, p in cl.objects("HostSystem", ["runtime.inMaintenanceMode"])}.get(h, {})
                if st.get("runtime.inMaintenanceMode"):
                    inmaint = True
                    break
                time.sleep(5)
            if inmaint:
                _log(r, f"{name} is in maintenance mode", "ok", sid)
            elif mem.get("fallback") == "skip":
                return f"left running: not in maintenance mode after {mem.get('maint_wait_min', 15)} min"
            else:
                _log(r, f"{name}: not in maintenance mode after {mem.get('maint_wait_min', 15)} min; shutting it down anyway", "warn", sid)
        elif dry:
            r.setdefault("_down", []).append(h)
            return "would shut down" + (" (already in maintenance mode)" if hosts[h].get("runtime.inMaintenanceMode") else
                                        " (anything still running on it is stopped by ESXi)")
        force = not {ref: p for ref, p in cl.objects("HostSystem", ["runtime.inMaintenanceMode"])}.get(h, {}).get("runtime.inMaintenanceMode")
        cl.call(f'<ShutdownHost_Task>{cl.mor("HostSystem", h)}<force>{"true" if force else "false"}</force></ShutdownHost_Task>')
        return "shutting down"
    except VCenterError as e:
        if dry:
            return f"failed: {e}"
        try:
            _esxi_shutdown(c, name)
            return f"shutting down (directly; vCenter said: {e})"
        except VCenterError as e2:
            return f"failed: {e2}"
    finally:
        if cl:
            cl.logout()


def _current_host_of(vm_id):
    try:
        cl = connect()
    except VCenterError:
        return None, None
    try:
        vms = {ref: p for ref, p in cl.objects("VirtualMachine", ["runtime.host"])}
        hosts = {ref: p for ref, p in cl.objects("HostSystem", ["name"])}
        h = (vms.get(vm_id, {}).get("runtime.host") or {}).get("_ref")
        return h, hosts.get(h, {}).get("name")
    finally:
        cl.logout()


def _nas_stop(r, sid, m, wait_min, dry):
    """A TrueNAS server: shut down cleanly through its API, then watched until its web server stops
    answering (at least 10 minutes: exporting the pools can take a while)."""
    import truenas
    s = next((x for x in truenas.load_conf() if x["id"] == m["id"]), None)
    if not s:
        return "failed: it isn't in Settings → Integrations → TrueNAS any more"
    if not truenas.answers(s):
        return "already off" if not dry else "off already (nothing to do)"
    if dry:
        ok, txt = truenas.can_shutdown(s)
        return f"would shut down: {txt}" if ok else f"failed: {txt}" if ok is False else f"would shut down ({txt})"
    why = f"Shutdown plan, run by hand by {r.get('by')}" if r.get("hand") else f"Shutdown plan: UPS battery at {r.get('lowest', '?')}%"
    try:
        truenas.shutdown(s, why)
    except Exception as e:
        return f"failed: {e}"
    _log(r, f"{m['name']}: TrueNAS is shutting down", "info", sid)
    limit = max(10, int(wait_min or 0))
    end = time.time() + limit * 60
    while time.time() < end:
        time.sleep(10)
        if not truenas.answers(s, 3):
            time.sleep(30)          # its web server stops near the end: a moment more to finish
            return "shut down"
    return f"failed: still answering after {limit} min (it may still be going down)"


def _mkey(m):
    return m["id"] + (":move" if m.get("action") == "move" else "")


def run_stage(r, st, dry=False):
    c = load_conf()
    sid = st["id"]
    rec = r.setdefault("stages", {}).setdefault(sid, {})
    rec.update(state="running", started=int(time.time()), members={})
    _save_run(r)
    moves = [m for m in st["members"] if m["kind"] == "vm" and m.get("action") == "move"]
    stops = [m for m in st["members"] if m.get("action") != "move"]
    what = "; ".join(x for x in (("moving " + ", ".join(m["name"] for m in moves)) if moves else "",
                                 ("stopping " + ", ".join(m["name"] for m in stops)) if stops else "") if x) or "nothing to do"
    at = "" if r.get("step") else " (on battery)" if st.get("on_batt") else f" (at {st['pct']}%)"
    _log(r, f"{st['name']}{at}: {'checking: ' if dry else ''}{what}", "info", sid)
    if not dry:
        _alert(f"Shutdown plan: {st['name']}", (f"Started by {r.get('by')}" if r.get("hand") else f"Battery {r.get('lowest', '?')}%")
               + f" · {what}", "warn")
    sv, vcv = self_vm(), vc_vm()
    try:                        # where each VM is, for when vCenter is gone later on
        ids = {m["id"] for s in c["stages"] for m in s["members"] if m["kind"] == "vm"} | ({sv} if sv else set())
        r["_where"] = {**(r.get("_where") or {}), **{k: v for k, v in _where(ids).items() if v}}
    except Exception:
        pass
    results, own = {}, []
    steps = _steps(st)
    for k, (members, wait) in enumerate(steps):
        if not r.get("active"):
            _log(r, f"{st['name']}: stopped before step {k + 1}", "warn", sid)
            break
        if len(steps) > 1:
            _log(r, f"{st['name']}: step {k + 1} of {len(steps)}", "info", sid)
        _run_step(c, r, st, sid, members, dry, sv, vcv, results, own)
        for m in members:           # this step's results, as they happen
            if m in own or _mkey(m) not in results:
                continue
            res = results[_mkey(m)]
            rec["members"][_mkey(m)] = res
            _log(r, f"{m['name']}: {res}", "warn" if res.startswith("failed") or res.startswith("left") else "ok", sid)
        _save_run(r)
        if wait and k < len(steps) - 1:
            if dry:
                _log(r, f"{st['name']}: would wait {wait} min before step {k + 2}", "info", sid)
                continue
            _log(r, f"{st['name']}: waiting {wait} min before step {k + 2}", "info", sid)
            end = time.time() + wait * 60
            while time.time() < end and r.get("active"):
                time.sleep(min(5, max(0.1, end - time.time())))
    last = own[0] if own else None
    failed = [m["name"] for m in st["members"] if str(rec["members"].get(_mkey(m), "")).startswith("failed")]
    rec.update(state="failed" if failed else "done", ended=int(time.time()))
    _save_run(r)
    if not dry:
        _alert(f"Shutdown plan: {st['name']} {'done' if not failed else 'finished with problems'}",
               ("Problems: " + ", ".join(failed)) if failed else what[0].upper() + what[1:], "bad" if failed else "warn")
    if last and r.get("active"):
        if dry:
            rec["members"][last["id"]] = "would shut down last (the dashboard runs on it: the plan ends here)"
            _log(r, f"{last['name']}: would shut down last; it's the dashboard's own host, so any later stage wouldn't run", "warn", sid)
            _save_run(r)
        else:
            _log(r, f"{last['name']}: the dashboard's own host, shutting it down now. Nothing after this will run.", "warn", sid)
            _alert("Shutdown plan: last step", f"Shutting down {last['name']}, the dashboard's own host. No more alerts after this.", "bad")
            time.sleep(5)
            if last["kind"] == "pvenode":
                import proxmox
                rec["members"][last["id"]] = proxmox.plan_node_stop(last, False)
            else:
                rec["members"][last["id"]] = _host_stop(c, r, sid, dict(last, maint=False), False, sv, vc_gone=bool(r.get("_vc_off")))
            _save_run(r)
    return not failed


def _run_step(c, r, st, sid, members, dry, sv, vcv, results, own):
    """One step of a stage: its moves, then its VMs (vCenter's own last, through its host), then its hosts."""
    def together(fn, items):
        ths = [threading.Thread(target=fn, args=(m,), daemon=True) for m in items]
        for t in ths:
            t.start()
        for t in ths:
            t.join()
    moves = [m for m in members if m["kind"] == "vm" and m.get("action") == "move"]
    vms = [m for m in members if m["kind"] == "vm" and m.get("action") != "move" and m["id"] != vcv]
    vcs = [m for m in members if m["kind"] == "vm" and m.get("action") != "move" and m["id"] == vcv]
    hosts = [m for m in members if m["kind"] == "host"]
    pveg = [m for m in members if m["kind"] == "pveguest"]
    pven = [m for m in members if m["kind"] == "pvenode"]
    vc_off = dry and r.get("_vc_off")       # a dry run past vCenter's own shutdown
    pve_threads = []
    if pveg:                    # Proxmox guests: at the same time as the vCenter VMs
        import proxmox
        def pg(m):
            results[m["id"]] = proxmox.plan_guest_stop(m, st["mode"], st["wait_min"], dry, lambda t: _log(r, t, "warn", sid))
        pve_threads = [threading.Thread(target=pg, args=(m,), daemon=True) for m in pveg]
        for t in pve_threads:
            t.start()
    if moves:                   # first, so VMs are off a host before it's shut down
        def mv(m):
            results[_mkey(m)] = "failed: vCenter is off by then" if vc_off else _vm_move(r, sid, m, dry)
        together(mv, moves)
    if vms:
        cl = None
        if not vc_off:
            try:
                cl = connect()
            except VCenterError as e:
                _log(r, f"vCenter can't be reached ({e}): stopping VMs through their hosts", "warn", sid)
        where = _where({m["id"] for m in vms}) if not cl and not dry else {}
        if dry:
            where = {**(r.get("_where") or {}), **(r.get("_moved_name") or {})}

        def one(m):
            try:
                results[m["id"]] = (_vm_stop(cl, r, sid, m["id"], m["name"], st["mode"], st["wait_min"], dry) if cl
                                    else _vm_stop_on_host(c, r, sid, where.get(m["id"]) or (r.get("_where") or {}).get(m["id"], ""),
                                                          m["id"], m["name"], st["mode"], st["wait_min"], dry))
            except VCenterError as e:
                results[m["id"]] = f"failed: {e}"
        try:
            together(one, vms)
        finally:
            if cl:
                cl.logout()
    for m in vcs:               # vCenter itself: through its host, watched there until it's off
        if not vc_off:          # last look at where everything is (earlier steps may have moved VMs), while vCenter is up
            try:
                ids = {x["id"] for s in c["stages"] for x in s["members"] if x["kind"] == "vm"} | ({sv} if sv else set())
                r["_where"] = {**(r.get("_where") or {}), **{k: v for k, v in _where(ids).items() if v}}
            except Exception:
                pass
        if dry:                 # nothing really moved in a dry run: use where it would have moved them
            r["_where"] = {**(r.get("_where") or {}), **(r.get("_moved_name") or {})}
        host = (r.get("_where") or {}).get(m["id"], "") if dry else (_where({m["id"]}).get(m["id"]) or (r.get("_where") or {}).get(m["id"], ""))
        _log(r, f"{m['name']} is vCenter: shutting it down through {host.split('.')[0] or 'its host'}" if not dry else
             f"{m['name']} is vCenter: it would be shut down through {host.split('.')[0] or 'its host'}", "info", sid)
        results[m["id"]] = _vm_stop_on_host(c, r, sid, host, m["id"], m["name"], st["mode"], st["wait_min"], dry)
        r["_vc_off"] = True
    for t in pve_threads:
        t.join()
    nas = [m for m in members if m["kind"] == "truenas"]
    if nas:                     # after the VMs (which may be stored on it), before the hosts
        def nas_one(m):
            results[m["id"]] = _nas_stop(r, sid, m, st.get("wait_min", 5), dry)
        together(nas_one, nas)
    my_host_id, my_host = _current_host_of(sv) if sv and not (dry and r.get("_vc_off")) else (None, None)
    if not my_host and sv:
        my_host = (r.get("_where") or {}).get(sv) or _where({sv}).get(sv)
    if dry and sv in (r.get("_moved") or {}):           # by then the dashboard will have moved
        my_host_id = r["_moved"][sv]
        my_host = next((m.get("host_name") for s in load_conf()["stages"] for m in s["members"] if m.get("action") == "move" and m["id"] == sv), None)
    if dry:                                             # by then these VMs are off
        r.setdefault("_off", []).extend(m["id"] for m in vms + vcs)
    for m in hosts:
        if my_host and (m["id"] == my_host_id or m["name"] == my_host) and not (m.get("maint") and _can_leave(sv, m, r, dry)):
            own.append(m)           # the dashboard's own host: last of all (unless maintenance mode moves the dashboard off it)
            continue
        gone = set(r.get("_off") or []) | {v for v, h in (r.get("_moved") or {}).items() if h != m["id"]}
        results[m["id"]] = _host_stop(c, r, sid, m, dry, sv, gone if dry else set(), vc_gone=bool(dry and r.get("_vc_off")))
    if pven:                    # Proxmox nodes, last: the one the dashboard runs on at the very end, and the one it
        import proxmox          # talks to Proxmox through after the others (nothing can be reached once it's off)
        me, via = proxmox.self_node(), {f"{o['id']}" for o in proxmox.plan_options()["nodes"] if o["via"]}
        for m in sorted(pven, key=lambda m: m["id"] in via):
            if m["id"] == me:
                own.append(m)
                continue
            results[m["id"]] = proxmox.plan_node_stop(m, dry)
    _save_run(r)


def _can_leave(vm, host_m, r, dry):
    """Can maintenance mode on this host move this VM (the dashboard's) to another host?"""
    try:
        cl = connect()
    except VCenterError:
        return False
    try:
        vms, hosts, crs, _ = inventory(cl)
        h = host_m["id"] if host_m["id"] in hosts else next((x for x, p in hosts.items() if p.get("name") == host_m["name"]), None)
        return bool(vm in vms and h and _move_target(vm, vms, hosts, crs, {h} | (set(r.get("_down") or []) if dry else set())))
    except VCenterError:
        return False
    finally:
        cl.logout()


def _vm_move(r, sid, m, dry):
    """One VM moved to another host (and datastore). Returns its result: 'moved to …' | 'already there' |
    'would move to …' | 'failed: why'. In a dry run, notes where it would be (r["_moved"])."""
    name, target = m["name"], m.get("host_name") or m["host"]
    try:
        cl = connect()
    except VCenterError as e:
        return f"failed: vCenter can't be reached ({e})"
    try:
        vms, hosts, crs, dss = inventory(cl)
        vm = m["id"] if m["id"] in vms else next((ref for ref, p in vms.items() if p.get("name") == name), None)
        if not vm:
            return "failed: not found in vCenter"
        if (vms[vm].get("runtime.host") or {}).get("_ref") == m["host"] and not m.get("datastore"):
            return "already there"
        h = hosts.get(m["host"])
        if not h:
            return f"failed: {target} isn't in vCenter"
        if h.get("runtime.connectionState") != "connected" or h.get("runtime.inMaintenanceMode"):
            return f"failed: {target} isn't connected" if h.get("runtime.connectionState") != "connected" else f"failed: {target} is in maintenance mode"
        ds = m.get("datastore") or ""
        if ds and ds not in _refs(h.get("datastore")):
            return f"failed: {target} can't use {m.get('ds_name') or ds}"
        if not ds and not set(_refs(vms[vm].get("datastore"))) <= set(_refs(h.get("datastore"))):
            return f"failed: {target} can't see its datastore (pick one to move it to)"
        need = vms[vm].get("summary.storage.committed") or 0
        free = dss.get(ds, {}).get("summary.freeSpace") if ds else None
        if free is not None and free < need * 1.1:
            return f"failed: {m.get('ds_name')} has {free // 2**30} GB free; it needs about {need // 2**30} GB"
        if dry:
            r.setdefault("_moved", {})[vm] = m["host"]
            r.setdefault("_moved_name", {})[vm] = target
            return f"would move to {target}" + (f" · {m.get('ds_name')}" if ds else "")
        _log(r, f"{name}: moving to {target}" + (f" (datastore {m.get('ds_name')})" if ds else ""), "info", sid)
        t0 = time.time()
        _task(cl, _start_task(cl, f'<RelocateVM_Task>{cl.mor("VirtualMachine", vm)}<spec>'
                                  + (f'<datastore type="Datastore">{escape(ds)}</datastore>' if ds else "")
                                  + f'<pool type="ResourcePool">{escape(_pool_of(hosts, crs, m["host"]) or "")}</pool>'
                                  f'<host type="HostSystem">{escape(m["host"])}</host></spec><priority>highPriority</priority></RelocateVM_Task>'),
              3600, f"Moving {name}")
        took = int(time.time() - t0)
        return f"moved to {target} in {took // 60}m {took % 60:02d}s"
    except VCenterError as e:
        return f"failed: {e}"
    finally:
        cl.logout()


# ---------- the loop ----------
def _bg(key, fn, *args):
    t = _threads.get(key)
    if t and t.is_alive():
        return
    t = threading.Thread(target=fn, args=args, daemon=True)
    _threads[key] = t
    t.start()


def _busy():
    return any(t.is_alive() for t in _threads.values())


def step(u=None):
    """Called every few seconds: start a run when the UPS goes on battery, run what's due, end the
    run when power is back."""
    import ups
    c = load_conf()
    global _run
    u = u if u is not None else ups.state()
    r = _cur()
    ok = u.get("configured") and u.get("ok")
    on_batt = ok and u.get("status") == "battery"
    pct = round(u["charge"]) if ok and u.get("charge") is not None else None
    if not r.get("active"):
        if r.get("rearm") and ok and not on_batt:      # power came back after a finished or stopped run
            r.pop("rearm", None)
            _save_run(r)
        if c.get("armed") and on_batt and not r.get("rearm"):
            with _lock:
                r = _run = {"id": secrets.token_hex(6), "active": True, "dry": False, "started": int(time.time()), "stages": {},
                        "lowest": pct, "log": []}
            first = next(iter(c["stages"]), None)
            _log(r, f"The UPS is on battery ({pct}%): the plan is running", "warn")
            _alert("Shutdown plan started", f"On battery at {pct}%"
                   + ("" if not first else f" · {first['name']} starts now" if first.get("on_batt") or (pct is not None and pct <= first["pct"])
                      else f" · first stage at {first['pct']}%"), "warn")
        else:
            return
    if ok and not on_batt:
        if any(t.is_alive() for k, t in _threads.items() if k.startswith("stage:")):
            return                  # let the stage that's running finish first
        done = [s["name"] for s in c["stages"] if (r.get("stages") or {}).get(s["id"], {}).get("state") in ("done", "failed")]
        _log(r, "Power is back: the plan stopped" + (f" (ran {', '.join(done)})" if done else " before any stage ran"), "ok")
        _alert("Power is back", ("Plan stopped after " + monitor_and(done) + ". Nothing was turned back on.") if done
               else "Plan stopped before any stage ran.", "warn")
        _finish(r, "power back")
        return
    if pct is not None and (r.get("lowest") is None or pct < r["lowest"]):
        r["lowest"] = pct
        _save_run(r)
    low = bool(ok and u.get("low"))
    if _threads.get("hand") and _threads["hand"].is_alive():
        return                      # a step run by hand is still going: let it finish, then carry on
    for s in c["stages"]:
        st = (r.get("stages") or {}).get(s["id"], {}).get("state")
        if st in ("done", "failed"):
            continue
        if st == "running" and _threads.get("stage:" + s["id"]) and _threads["stage:" + s["id"]].is_alive():
            return
        if s.get("on_batt") or (pct is not None and pct <= s["pct"]) or low or st == "running":     # running: the API restarted mid-stage
            _bg("stage:" + s["id"], run_stage, r, s)
        return
    if c["stages"] and all((r.get("stages") or {}).get(s["id"], {}).get("state") in ("done", "failed") for s in c["stages"]):
        _log(r, "Every stage has run", "ok")
        _alert("Shutdown plan finished", "All stages done.", "bad")
        _finish(r, "finished")


def stop(user):
    """Stop the plan mid-run: stages that haven't started won't; what's off stays off."""
    r = _cur()
    if not r.get("active"):
        return
    _log(r, f"Stopped by {user}: no more stages will run", "warn")
    _alert("Shutdown plan stopped", f"Stopped by {user}. The rest won't run.", "warn")
    _finish(r, f"stopped by {user}")


def _busy_hand():
    return any(_threads.get(k) and _threads[k].is_alive() for k in ("dry", "hand"))


def run_now(user, step_id, dry):
    """The page's Run now / Dry run on one stage of the saved plan, whatever the battery is. Real
    actions unless dry."""
    if running():
        raise ValueError("The plan is running")
    if _busy_hand():
        raise ValueError("Another step or dry run is still going")
    c = load_conf()
    st = next((s for s in c["stages"] if s["id"] == step_id), None)
    if not st:
        raise ValueError("Save the plan first: that stage isn't in the saved one")
    r = {"id": secrets.token_hex(6), "active": True, "dry": bool(dry), "hand": not dry, "by": user, "started": int(time.time()),
         "stages": {}, "lowest": None, "log": [], "step": step_id}
    name = st["name"]
    _log(r, f"{'Dry run' if dry else 'Run now'} of {name}, by {user}" + (": nothing will be changed" if dry else ""), "info")

    def go():
        try:
            run_stage(r, st, dry=dry)
            _log(r, f"{name}: finished", "ok")
        except Exception as e:
            _log(r, f"Stopped: {type(e).__name__}: {e}", "bad")
        finally:
            _finish(r, f"{'dry run' if dry else 'run by hand'}: {name}")
    _bg("hand" if not dry else "dry", go)


def dry_run(user):
    """Walk the whole plan without changing anything: what each stage would do right now."""
    if running():
        raise ValueError("The plan is already running")
    if _busy_hand():
        raise ValueError("A dry run or a step run by hand is still going")
    c = load_conf()
    r = {"id": secrets.token_hex(6), "active": True, "dry": True, "started": int(time.time()), "stages": {},
         "lowest": None, "log": [], "by": user}
    _log(r, f"Dry run by {user}: nothing will be changed", "info")

    def go():
        try:
            for s in c["stages"]:
                run_stage(r, s, dry=True)
            probs = sum(1 for s in r["stages"].values() if s.get("state") == "failed")
            _log(r, "Dry run finished" + (f": {probs} to look at" if probs else ": every step looks right"), "warn" if probs else "ok")
            import monitor
            monitor.notify("plan", f"Dry run: {probs} problem{'s' if probs != 1 else ''}" if probs else "Dry run: all OK",
                           f"{len(c['stages'])} stage{'s' if len(c['stages']) != 1 else ''} checked. Nothing was shut down.", "warn" if probs else "ok", "/#monitoring/plan",
                           urgent=False)
        except Exception as e:
            _log(r, f"Dry run stopped: {type(e).__name__}: {e}", "bad")
        finally:
            _finish(r, "dry run")
    _bg("dry", go)


# ---------- checks ----------


def state():
    c = load_conf()
    r = load_run()
    return {"conf": public_conf(c), "run": r, "dry": _read(DRY_FILE, {}), "hand": _read(HAND_FILE, {}), "verified": verified(c), "runs": list(reversed(_read(RUNS_FILE, [])))[:10], "checks": _checks["list"],
            "checks_at": int(_checks["at"]), "self_vm": self_vm()}


def start():
    global _started
    with _lock:
        if _started:
            return
        _started = True

    def loop():
        time.sleep(15)
        while True:
            try:
                step()
            except Exception as e:
                print(f"shutdown plan: {type(e).__name__}: {e}", flush=True)
            time.sleep(EVERY)
    threading.Thread(target=loop, daemon=True).start()
