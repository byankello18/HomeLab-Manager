"""Power a VM on or off, restart or reset it, through vCenter (the Power button on a VM's page)."""
import threading
import time

import plan_vc
from vsphere import VCenterError

# action: (vCenter call, is it a task to wait for, the permission it needs, how the permission is named)
ACTIONS = {
    "on":       ("PowerOnVM_Task", True, "VirtualMachine.Interact.PowerOn", "Virtual machine → Interaction → Power on"),
    "restart":  ("RebootGuest", False, "VirtualMachine.Interact.Reset", "Virtual machine → Interaction → Reset"),
    "shutdown": ("ShutdownGuest", False, "VirtualMachine.Interact.PowerOff", "Virtual machine → Interaction → Power off"),
    "reset":    ("ResetVM_Task", True, "VirtualMachine.Interact.Reset", "Virtual machine → Interaction → Reset"),
    "off":      ("PowerOffVM_Task", True, "VirtualMachine.Interact.PowerOff", "Virtual machine → Interaction → Power off"),
}
DONE = {"on": "Powered on", "restart": "Restarting (the guest OS is shutting down and starting again)",
        "shutdown": "Shutting down (the guest OS is shutting itself down)", "reset": "Reset: it's starting again",
        "off": "Powered off"}
NEEDS_ON = ("restart", "shutdown", "reset", "off")
TASK_WAIT = 40           # the page waits for this answer (nginx gives up after 60 seconds)
WATCH_FOR = 15 * 60      # how long to watch a guest shut down or restart before giving up
WATCH_EVERY = 5

_busy = set()
_lock = threading.Lock()


def blocked(vm_id, action):
    """Why this can't be done from here ('' if it can): the dashboard's own VM and vCenter's VM can't be
    turned off from the dashboard, since nothing here could turn them back on."""
    if action not in ("shutdown", "off"):
        return ""
    if vm_id and vm_id == plan_vc.self_vm():
        return "The dashboard runs on this VM, so nothing here could power it back on. Use vCenter."
    if vm_id and vm_id == plan_vc.vc_vm():
        return "This is vCenter's VM: once it's off, nothing here can power anything on. Use the ESXi host."
    return ""


def power(vm_id, action):
    """Do it. Returns {"message", "power", "pending"} (pending: vCenter is still working on it).
    Raises ValueError for a request that can't be done, VCenterError when vCenter says no."""
    if action not in ACTIONS:
        raise ValueError("Unknown power action")
    why = blocked(vm_id, action)
    if why:
        raise ValueError(why)
    with _lock:
        if vm_id in _busy:
            raise ValueError("Already doing something with this VM: wait for it to finish")
        _busy.add(vm_id)
    try:
        return _power(vm_id, action)
    finally:
        with _lock:
            _busy.discard(vm_id)


def _power(vm_id, action):
    call, is_task, priv, priv_name = ACTIONS[action]
    cl = plan_vc.connect()
    try:
        vms = {ref: p for ref, p in cl.objects("VirtualMachine", ["name", "runtime.powerState", "guest.toolsRunningStatus"])}
        p = vms.get(vm_id)
        if p is None:
            raise ValueError("vCenter doesn't have this VM any more (Recheck the vCenter section)")
        state, name = p.get("runtime.powerState"), p.get("name", vm_id)
        if action == "on" and state == "poweredOn":
            return {"message": f"{name} is already on", "power": state, "pending": False}
        if action in NEEDS_ON and state != "poweredOn":
            raise ValueError(f"{name} isn't on (vCenter says {'suspended' if state == 'suspended' else 'powered off'})")
        if action in ("restart", "shutdown") and p.get("guest.toolsRunningStatus") != "guestToolsRunning":
            raise ValueError(f"VMware Tools isn't running on {name}, so it can't be asked to "
                             f"{'restart' if action == 'restart' else 'shut down'}: use Reset or Power Off instead")
        body = f'<{call}>{cl.mor("VirtualMachine", vm_id)}</{call}>'
        try:
            if not is_task:
                cl.call(body)
                return {"message": f"{name}: {DONE[action]}", "power": state, "pending": True}
            ref = plan_vc._start_task(cl, body)
            try:
                plan_vc._task(cl, ref, TASK_WAIT, call.replace("VM_Task", "").replace("Task", ""))
            except VCenterError as e:
                if "didn't finish in time" in str(e):
                    return {"message": f"{name}: vCenter is still working on it", "power": state, "pending": True}
                raise
        except VCenterError as e:
            if "ermission" in str(e):         # NoPermission: "Permission to perform this operation was denied."
                raise VCenterError(f"vCenter's account isn't allowed to do this: give its role {priv_name} ({priv}). "
                                   "Settings → Integrations → vCenter lists what it can use.")
            raise
        now = {ref: q for ref, q in cl.objects("VirtualMachine", ["runtime.powerState"])}.get(vm_id, {})
        return {"message": f"{name}: {DONE[action]}", "power": now.get("runtime.powerState", state), "pending": False}
    finally:
        try:
            cl.logout()
        except Exception:
            pass


def watch(vm_id, action, timeout=WATCH_FOR, every=WATCH_EVERY):
    """After Shut Down or Restart (which vCenter only passes on to the OS): wait until it has really
    happened. Shut Down: the VM is off. Restart: VMware Tools stopped and is running again (the VM
    itself stays powered on). Returns True once it has, False after the timeout or if vCenter can't
    be reached. One vCenter login for the whole wait."""
    try:
        cl = plan_vc.connect()
    except Exception:
        return False
    try:
        tools_went = False
        end = time.time() + timeout
        while time.time() < end:
            time.sleep(every)
            try:
                p = {ref: q for ref, q in cl.objects("VirtualMachine", ["runtime.powerState", "guest.toolsRunningStatus"])}.get(vm_id)
            except Exception:
                return False
            if p is None:
                return False
            on = p.get("runtime.powerState") == "poweredOn"
            tools = p.get("guest.toolsRunningStatus") == "guestToolsRunning"
            if action == "shutdown" and not on:
                return True
            if action == "restart":
                if not on:              # it went off instead: that's a change worth showing too
                    return True
                if not tools:
                    tools_went = True
                elif tools_went:
                    return True
        return False
    finally:
        try:
            cl.logout()
        except Exception:
            pass


def state(vm_id):
    """The VM as vCenter has it now: {"power", "tools", "name"} (for the Power dialog)."""
    cl = plan_vc.connect()
    try:
        p = {ref: q for ref, q in cl.objects("VirtualMachine", ["name", "runtime.powerState", "guest.toolsRunningStatus"])}.get(vm_id)
        if p is None:
            raise ValueError("vCenter doesn't have this VM any more (Recheck the vCenter section)")
        return {"power": p.get("runtime.powerState", ""), "tools": p.get("guest.toolsRunningStatus", ""), "name": p.get("name", vm_id)}
    finally:
        try:
            cl.logout()
        except Exception:
            pass
