"""
Checks an upgrade file before anything in it is unpacked. The API runs it first, to give a
clear message on upload; the root upgrade runner runs it again, because it doesn't trust
what the API (a less privileged user) hands it.
"""
import re
import tarfile

TOP = "homelabmgr"                              # every file must be inside this folder
VERSION_RE = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}(-rc\.\d{1,2})?$")   # 1.2.3, or a release candidate: 1.2.3-rc.1


def version_key(v):
    """For comparing versions: 1.2.3-rc.1 < 1.2.3-rc.2 < 1.2.3 < 1.2.4. Anything else sorts first."""
    m = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:-rc\.(\d+))?$", str(v or ""))
    if not m:
        return (0, 0, 0, 0, 0)
    a, b, c, rc = m.groups()
    return (int(a), int(b), int(c), 0 if rc else 1, int(rc or 0))
MAX_UNPACKED = 100 * 1024 * 1024


def check(path):
    """Return (members, version). Only plain files and folders under homelabmgr/, including
    homelabmgr/install.sh and homelabmgr/VERSION; raises ValueError otherwise."""
    bad = "This isn't a HomeLab Manager upgrade file."
    with tarfile.open(path, "r:gz") as tf:
        members, names, total = tf.getmembers(), set(), 0
        for m in members:
            n = m.name
            if n.startswith("/") or ".." in n.split("/") or not (n == TOP or n.startswith(TOP + "/")):
                raise ValueError(bad)
            if not (m.isfile() or m.isdir()):
                raise ValueError("The upgrade file contains links, which aren't allowed.")
            names.add(n)
            total += m.size
        if total > MAX_UNPACKED:
            raise ValueError("The upgrade file unpacks too large.")
        if f"{TOP}/install.sh" not in names or f"{TOP}/VERSION" not in names:
            raise ValueError(bad)
        version = tf.extractfile(f"{TOP}/VERSION").read().decode().strip()
        if not VERSION_RE.match(version):
            raise ValueError("The upgrade file has a bad VERSION file.")
        return members, version
