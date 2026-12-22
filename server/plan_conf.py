"""The shutdown plan's settings and files (see powerplan.py)."""
import json, os, tempfile

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
CONF_FILE = os.path.join(STATE_DIR, "powerplan.json")
RUN_FILE = os.path.join(STATE_DIR, "powerplan-run.json")
RUNS_FILE = os.path.join(STATE_DIR, "powerplan-runs.json")
DRY_FILE = os.path.join(STATE_DIR, "powerplan-dry.json")
HAND_FILE = os.path.join(STATE_DIR, "powerplan-hand.json")     # one step run by hand (Run now)
VERIFIED_FILE = os.path.join(STATE_DIR, "powerplan-verified.json")   # each stage's last dry run, Run now and real run
MODES = ("guest_off", "guest", "off")
PRIVS = {
    "vm": ("VirtualMachine.Interact.PowerOff", "Virtual machine → Interaction → Power off"),
    "migrate": ("Resource.HotMigrate", "Resource → Migrate powered on virtual machine"),
    "pool": ("Resource.AssignVMToPool", "Resource → Assign virtual machine to resource pool"),
    "ds": ("Datastore.AllocateSpace", "Datastore → Allocate space"),
    "net": ("Network.Assign", "Network → Assign network"),
    "host": ("Host.Config.Maintenance", "Host → Configuration → Maintenance"),
}

def _read(path, default):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default

def _write(path, d, mode=0o644):
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".plan-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, separators=(",", ":"))
    os.chmod(tmp, mode)
    os.replace(tmp, path)

def load_conf():
    c = _read(CONF_FILE, {})
    c.setdefault("armed", False)
    c.setdefault("stages", [])
    c.setdefault("logins", {})
    for st in c["stages"]:      # every stage has steps, every member a step (a stage with none is all step 1)
        st.setdefault("steps", [{"wait": 0}])
        for m in st["members"]:
            m.setdefault("step", 0)
    return c

def _vm_name(vm_id):
    try:
        import collect
        return next((m["name"] for m in (collect._read_status().get("vsphere") or {}).get("vms") or [] if m.get("id") == vm_id), "")
    except Exception:
        return ""

def public_conf(c=None):
    c = c or load_conf()
    out = {k: v for k, v in c.items() if k != "logins"}
    out["logins"] = {h: {"username": x.get("username", ""), "has_password": bool(x.get("password"))} for h, x in (c.get("logins") or {}).items()}
    return out

def _name(s, n=60):
    return " ".join(str(s or "").split())[:n]

def _found_self():
    import collect, monitor
    data = collect._read_status()
    me = next((h for h in data.get("hosts") or [] if h.get("self")), None)
    if not me:
        return ""
    m = monitor.vs_links([me], data.get("vsphere")).get(me["host"])
    return m["id"] if m else ""

def _steps(st):
    """A stage's steps: [(members, wait after it in minutes)]."""
    n = max([m.get("step", 0) for m in st["members"]] + [len(st.get("steps") or []) - 1, 0]) + 1
    waits = [(x or {}).get("wait", 0) for x in st.get("steps") or []]
    return [([m for m in st["members"] if m.get("step", 0) == k], waits[k] if k < len(waits) else 0) for k in range(n)]
