"""How often things are checked (Settings → Servers → Check intervals), in schedule.json.

  vms       the full check of every VM (Linux and Windows alike: updates, health, containers, and the
            Windows VMs' own status, which they refresh every 5 minutes), in minutes
  vcenter   vCenter (hosts, VMs, datastores, sensors), in minutes
  truenas   each TrueNAS server, in minutes
  ups       the UPS, in seconds
  websites  the Apps tab's links (website monitoring, webmon.py), in minutes
  bmc       each server's BMC (bmc.py), in minutes
  proxmox   each Proxmox connection (proxmox.py), in minutes

Cron starts the collector every 5 minutes; it does a full check only when one is due (collect.py
--scheduled), and reads vCenter only when that's due. The 24-hour graphs keep their 5-minute samples.
"""
import json, os, tempfile

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
FILE = os.path.join(STATE_DIR, "schedule.json")
CHOICES = {"vms": (5, 10, 15, 30, 60), "vcenter": (5, 10, 15, 30, 60), "truenas": (1, 2, 5, 10, 30), "ups": (5, 10, 15, 30, 60),
           "websites": (1, 2, 5, 10, 30), "bmc": (1, 2, 5, 10, 30), "proxmox": (1, 2, 5, 10, 30)}
DEFAULTS = {"vms": 15, "vcenter": 5, "truenas": 2, "ups": 15, "websites": 1, "bmc": 2, "proxmox": 1}


def load():
    try:
        with open(FILE) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    return {k: d[k] if isinstance(d, dict) and d.get(k) in CHOICES[k] else v for k, v in DEFAULTS.items()}


def get(key):
    return load()[key]


def save(body):
    c = load()
    for k in CHOICES:
        if k in body:
            try:
                v = int(body[k])
            except (TypeError, ValueError):
                raise ValueError("Pick one of the listed intervals") from None
            if v not in CHOICES[k]:
                raise ValueError("Pick one of the listed intervals")
            c[k] = v
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".schedule-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(c, f)
    os.chmod(tmp, 0o644)
    os.replace(tmp, FILE)
    return c


def public():
    return {"values": load(), "choices": {k: list(v) for k, v in CHOICES.items()}}
