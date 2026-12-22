# The updater: release candidates (1.2.3-rc.1, GitHub pre-releases) only when asked for, both file names
# (homelab-manager-x.y.z.tar.gz with its .sig; anything else is skipped), and the order 1.0.0-rc.1 < rc.2 < 1.0.0.
# Prints OK or PROBLEM.
import json, sys
sys.path.insert(0, "/home/claude/updash2/server")
import releases, archive, api_info
bad = []
def rel(v, name, pre=False):
    n = name.format(v)
    return {"tag_name": "v" + v, "draft": False, "prerelease": pre, "body": "", "assets": [{"name": n, "url": "u1"}, {"name": n + ".sig", "url": "u2"}]}
data = [rel("0.81.0", "homelab-manager-{}.tar.gz"), rel("0.82.0", "homelab-manager-{}.tar.gz"),
        rel("1.0.0-rc.1", "homelab-manager-{}.tar.gz", True), rel("1.0.0-rc.2", "homelab-manager-{}.tar.gz", True),
        {"tag_name": "v1.0.1", "draft": False, "prerelease": False, "assets": [{"name": "other.tar.gz"}]}]
releases._get = lambda url, c, *a, **k: json.dumps(data).encode()
got = [r["version"] for r in releases._releases({"repo": "o/r", "rc": False})]
if got != ["0.82.0", "0.81.0"]: bad.append(f"without rc: {got}")
got = [r["version"] for r in releases._releases({"repo": "o/r", "rc": True})]
if got != ["1.0.0-rc.2", "1.0.0-rc.1", "0.82.0", "0.81.0"]: bad.append(f"with rc: {got}")
data.append(rel("1.0.0", "homelab-manager-{}.tar.gz"))
rs = releases._releases({"repo": "o/r", "rc": True})
releases._last.update(at=1, error="", releases=rs)
releases.load_conf = lambda: {"repo": "o/r", "token": "", "check": True, "rc": True}
st = releases.state("1.0.0-rc.2")
if (st["available"] or {}).get("version") != "1.0.0": bad.append(f"rc.2 → {st['available']}")
st = releases.state("0.82.0")
if [n["version"] for n in st["newer"]] != ["1.0.0", "1.0.0-rc.2", "1.0.0-rc.1"]: bad.append(f"from 0.82: {st['newer']}")
for v in ("1.0.0-rc.1", "1.0.0", "0.82.0"):
    if not archive.VERSION_RE.match(v): bad.append(f"{v} refused")
for v in ("1.0", "1.0.0-beta", "1.0.0-rc.x"):
    if archive.VERSION_RE.match(v): bad.append(f"{v} taken")
if not (api_info.version_tuple("1.0.0-rc.2") > api_info.version_tuple("1.0.0-rc.1") and api_info.version_tuple("1.0.0") > api_info.version_tuple("1.0.0-rc.9")
        and api_info.version_tuple("0.82.0") < api_info.version_tuple("1.0.0-rc.1")): bad.append("order")
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
