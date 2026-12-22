"""Take and delete VM snapshots through vCenter (the Snapshots button on a VM's page).

A snapshot is taken without the VM's memory and without quiescing (like vCenter's plain Take Snapshot).
Deleting one merges it into the disks (vCenter's own Delete; a snapshot taken after it stays). Both are
vCenter tasks: the answer comes once a task is done or after TASK_WAIT seconds, and a slower one (a big
delete can take minutes) is followed to the end in the background, as state() shows.
"""
import threading, time
from xml.sax.saxutils import escape

import plan_vc
import vsphere
from vsphere import VCenterError

NAME_MAX, NOTE_MAX = 80, 200
TASK_WAIT = 40           # the page waits for this answer (nginx gives up after 60 seconds)
LONG_WAIT = 3 * 3600     # how long a slow task is followed in the background
ERROR_KEEP = 600         # a failure stays on show this long
PRIVS = {"take": ("VirtualMachine.State.CreateSnapshot", "Virtual machine → Snapshot management → Create snapshot"),
         "delete": ("VirtualMachine.State.RemoveSnapshot", "Virtual machine → Snapshot management → Remove snapshot")}

_lock = threading.Lock()
_busy = {}               # vm id -> {"action", "name", "since"}: a snapshot task on that VM, start to end
_errors = {}             # vm id -> {"action", "name", "error", "at"}: the last task that failed


def state(vm_id):
    """{"busy": {action, name, since} | None, "error": {action, name, error, at} | None}"""
    with _lock:
        err = _errors.get(vm_id)
        if err and time.time() - err["at"] > ERROR_KEEP:
            _errors.pop(vm_id, None)
            err = None
        return {"busy": dict(_busy[vm_id]) if vm_id in _busy else None, "error": dict(err) if err else None}


def _claim(vm_id, action, name):
    with _lock:
        if vm_id in _busy:
            raise ValueError("A snapshot task is already running on this VM: wait for it to finish")
        _busy[vm_id] = {"action": action, "name": name, "since": int(time.time())}
        _errors.pop(vm_id, None)


def _release(vm_id, action, name, error=""):
    with _lock:
        _busy.pop(vm_id, None)
        if error:
            _errors[vm_id] = {"action": action, "name": name, "error": error, "at": int(time.time())}


def _friendly(e, action):
    if "ermission" in str(e):          # NoPermission: "Permission to perform this operation was denied."
        return (f"vCenter's account isn't allowed to do this: give its role {PRIVS[action][1]} ({PRIVS[action][0]}). "
                "Settings → Integrations → vCenter lists what it can use.")
    return str(e)


def _vm(cl, vm_id):
    p = {ref: q for ref, q in cl.objects("VirtualMachine", ["name", "snapshot"])}.get(vm_id)
    if p is None:
        raise ValueError("vCenter doesn't have this VM any more (Recheck the vCenter section)")
    return p.get("name", vm_id), vsphere._snapshots(p.get("snapshot"))


def take(vm_id, name, note=""):
    """Take a snapshot. Returns {"message", "pending"} (pending: still running, followed in the background)."""
    name = " ".join(str(name or "").split())[:NAME_MAX]
    note = str(note or "").strip()[:NOTE_MAX]
    if not name:
        raise ValueError("Give the snapshot a name")
    return _run(vm_id, "take", name, lambda cl: f"<CreateSnapshot_Task>{cl.mor('VirtualMachine', vm_id)}"
                f"<name>{escape(name)}</name><description>{escape(note)}</description>"
                "<memory>false</memory><quiesce>false</quiesce></CreateSnapshot_Task>")


def delete(vm_id, snap_id):
    """Delete one of this VM's snapshots (merged into its disks). Returns {"message", "pending"}."""
    return _run(vm_id, "delete", snap_id, lambda cl: f"<RemoveSnapshot_Task>{cl.mor('VirtualMachineSnapshot', snap_id)}"
                "<removeChildren>false</removeChildren><consolidate>true</consolidate></RemoveSnapshot_Task>")


def _run(vm_id, action, what, body):
    cl = plan_vc.connect()
    try:
        vm_name, snaps = _vm(cl, vm_id)
        if action == "delete":
            snap = next((s for s in snaps if s.get("id") == what), None)
            if not snap:
                raise ValueError("That snapshot isn't there any more")
            what = snap["name"]
        _claim(vm_id, action, what)
    except Exception:
        _logout(cl)
        raise
    label = f"{'Taking' if action == 'take' else 'Deleting'} snapshot “{what}”"
    try:
        try:
            ref = plan_vc._start_task(cl, body(cl))
        except VCenterError as e:
            raise VCenterError(_friendly(e, action)) from None
        try:
            plan_vc._task(cl, ref, TASK_WAIT, label)
        except VCenterError as e:
            if "didn't finish in time" not in str(e):
                raise VCenterError(_friendly(e, action)) from None
            # still going: follow it to the end in the background
            threading.Thread(target=_follow, args=(vm_id, action, what, ref, label), daemon=True).start()
            return {"message": f"{vm_name}: {label[0].lower() + label[1:]}… (vCenter is still at it)", "pending": True}
    except Exception as e:
        _release(vm_id, action, what, str(e))
        _logout(cl)
        raise
    _release(vm_id, action, what)
    _logout(cl)
    done = "Snapshot taken" if action == "take" else "Snapshot deleted"
    return {"message": f"{vm_name}: {done} (“{what}”)", "pending": False}


def _follow(vm_id, action, what, ref, label):
    err = ""
    try:
        cl = plan_vc.connect()
        try:
            plan_vc._task(cl, ref, LONG_WAIT, label)
        finally:
            _logout(cl)
    except Exception as e:
        err = _friendly(e, action)
    _release(vm_id, action, what, err)
    try:
        import collect
        collect.collect_vsphere()               # show the result on the page
    except Exception:
        pass


def _logout(cl):
    try:
        cl.logout()
    except Exception:
        pass
