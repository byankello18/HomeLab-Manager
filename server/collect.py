#!/usr/bin/env python3
"""
homelabmgr collector. Run by cron every 5 minutes (a full check only when one is due: every 15 minutes,
or as set in Settings → Servers → Check intervals) and by the API on demand.

    python3 /opt/homelabmgr/collect.py                # check every host
    python3 /opt/homelabmgr/collect.py vm1 vm2        # check just these
    python3 /opt/homelabmgr/collect.py --force vm1    # also re-ask registries now
    python3 /opt/homelabmgr/collect.py --add-self NAME   # (installer) show this VM as NAME
    python3 /opt/homelabmgr/collect.py --remove-self     # (installer) take it off again

For each host it pipes agent/probe.py over SSH (as the 'homelabmgr' user, no
root), checks container images against their registries, and merges the
results into status.json (served to the page by the API).
"""
import fcntl, json, os, re, socket, subprocess, sys, tempfile, time
from concurrent.futures import ThreadPoolExecutor

import history
import registry
import schedule
import veeam
import vsphere

HERE = os.path.dirname(os.path.abspath(__file__))
AGENT_DIR = os.environ.get("HOMELABMGR_AGENT_DIR") or (
    os.path.join(HERE, "agent") if os.path.isdir(os.path.join(HERE, "agent"))
    else os.path.join(HERE, "..", "agent"))
STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
HOSTS_FILE = os.environ.get("HOMELABMGR_HOSTS", os.path.join(STATE_DIR, "hosts.json"))
OUT_FILE = os.environ.get("HOMELABMGR_OUT", os.path.join(STATE_DIR, "status.json"))
REMOTE_USER = "homelabmgr"       # the account setup creates on each VM
SSH_KEY = os.environ.get("HOMELABMGR_KEY", os.path.expanduser("~/.ssh/homelabmgr_ed25519"))
KNOWN_HOSTS = os.environ.get("HOMELABMGR_KNOWN_HOSTS", os.path.expanduser("~/.ssh/known_hosts"))

# Hostname, FQDN or IPv4. Must start with a letter/digit so it can never be
# read as an ssh option (e.g. "-oProxyCommand=...").
HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,62})(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}))*$")
# Linux names, plus Windows forms: Administrator, EXAMPLE\\admin, admin@example.lan
USER_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\\@$-]{0,63}$")


def valid_host(h):
    return isinstance(h, str) and len(h) <= 253 and bool(HOST_RE.match(h))


def valid_port(p):
    return isinstance(p, int) and 1 <= p <= 65535


def ssh_opts(port=22, connect_timeout=8):
    return ["-p", str(port),
            "-o", f"ConnectTimeout={connect_timeout}",
            "-o", "ServerAliveInterval=15",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", f"UserKnownHostsFile={KNOWN_HOSTS}"]


def helper(name):
    """Path of a helper script that setup installs on each VM, e.g. /usr/local/sbin/homelabmgr-upgrade."""
    return f"/usr/local/sbin/{REMOTE_USER}-{name}"


def ssh_base(host, port=22, connect_timeout=8, address=None):
    """ssh argv for key-based login as the app's account. `address` overrides
    where to connect (the app's own VM is reached at 127.0.0.1)."""
    return (["ssh", "-i", SSH_KEY, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes"]
            + ssh_opts(port, connect_timeout) + [f"{REMOTE_USER}@{address or host}"])


def ssh_to(h, connect_timeout=8):
    """ssh argv for a VM on the list."""
    return ssh_base(h["host"], h.get("port", 22), connect_timeout, h.get("address"))


# ---------- host list (/var/lib/homelabmgr/hosts.json) ----------

def load_hosts():
    """[{"host": "server1.example.lan", "port": 22, "added": 1700000000}, ...]
    The dashboard's own VM also has "self": true and "address": "127.0.0.1"."""
    try:
        with open(HOSTS_FILE) as f:
            data = json.load(f)
        return [h for h in data if valid_host(h.get("host")) and valid_port(h.get("port", 22))
                and (h.get("address") is None or valid_host(h["address"]))]
    except (OSError, ValueError):
        return []


def host_names():
    return [h["host"] for h in load_hosts()]


def get_host(name):
    return next((h for h in load_hosts() if h["host"] == name), None)


def save_hosts(hosts):
    os.makedirs(os.path.dirname(HOSTS_FILE), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(HOSTS_FILE), prefix=".hosts-")
    with os.fdopen(fd, "w") as f:
        json.dump(hosts, f, indent=1)
    os.chmod(tmp, 0o644)
    os.replace(tmp, HOSTS_FILE)


# ---------- checking a host ----------

# Windows: the default SSH shell is cmd.exe (or PowerShell). This runs a script sent on stdin.
# It reads up to an end-marker line instead of waiting for end of
# input, because Windows' sshd doesn't always pass the end of input on (PowerShell then waits
# forever). Sent as -EncodedCommand so neither cmd nor PowerShell as the SSH shell can mangle it.
WIN_END = "#HOMELABMGR-END-OF-SCRIPT"
_WIN_BOOT_PS = ("$ProgressPreference = 'SilentlyContinue'; $b = New-Object Text.StringBuilder; "
                "while ($true) { $l = [Console]::In.ReadLine(); "
                "if ($l -eq $null -or $l -eq '" + WIN_END + "') { break }; [void]$b.AppendLine($l) }; "
                "& ([scriptblock]::Create($b.ToString()))")
# What setup installs on a VM has a version (AGENT_VERSION in homelabmgr-docker/-config,
# $AgentVersion in windows-setup.ps1.in). A VM with an older one shows "Re-run setup".
# Raise AGENT_REQUIRED with every change to what setup installs, and say what it brings in SETUP_CHANGES: VMs
# with an older setup show "Re-run setup" and why.
AGENT_REQUIRED = {"linux": 8, "windows": 13}
SETUP_CHANGES = {
    "linux": {8: "the new name, HomeLab Manager"},
    "windows": {13: "the new name, HomeLab Manager"},
}
WIN_IGNORE_UPDATE = re.compile(r"Security Intelligence Update|KB2267602", re.I)
WIN_BOOT = ("powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand "
            + __import__("base64").b64encode(_WIN_BOOT_PS.encode("utf-16-le")).decode())


def win_input(script):
    """A script for WIN_BOOT, with the end marker after it."""
    return script.rstrip("\n") + "\n" + WIN_END + "\n"


def check_host(h, cache, force=False):
    host, port = h["host"], h.get("port", 22)
    result = {"host": host, "port": port, "checked": int(time.time()), "self": bool(h.get("self")),
              "name": h.get("name") or "", "os_family": h.get("os") or "linux"}
    windows = h.get("os") == "windows"
    with open(os.path.join(AGENT_DIR, "windows-probe.ps1" if windows else "probe.py")) as f:
        probe = f.read()
    try:
        p = subprocess.run(ssh_to(h) + ([WIN_BOOT] if windows else ["python3", "-"]),
                           input=(win_input(probe) if windows else probe).encode(), capture_output=True, timeout=120 if windows else 90)
        p.stdout = p.stdout.decode("utf-8", "replace")
        p.stderr = p.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        result.update(ok=False, error="Timed out talking to the VM")
        return result
    if p.returncode != 0:
        err = (p.stderr.strip().splitlines() or ["ssh failed"])[-1]
        if "Permission denied" in err:
            err = "SSH key login refused. Use Re-run setup on this VM."
        result.update(ok=False, error=err)
        return result
    try:
        out = p.stdout.strip().lstrip("\ufeff")
        if windows:   # tolerate anything Windows prints before or after the JSON
            data = json.JSONDecoder().raw_decode(out[out.index("{"):])[0]
        else:
            data = json.loads(out.splitlines()[-1])
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (ValueError, IndexError):
        def clean(text):
            if "#< CLIXML" in text:   # PowerShell's serialized error stream: keep just the messages
                import html
                text = "\n".join(html.unescape(m).replace("_x000D_", "").replace("_x000A_", "\n")
                                 for m in re.findall(r'<S S="Error">(.*?)</S>', text, re.S))
            lines = [l.strip() for l in text.splitlines() if l.strip()]
            return " | ".join(lines)[:400]
        detail = clean(p.stderr) or clean(p.stdout) or "the VM sent nothing back"
        result.update(ok=False, error=f"Couldn't read the probe output: {detail}")
        return result
    result.update(data)
    result["name"] = h.get("name") or ""
    result["os_family"] = "windows" if windows else "linux"
    have, fam = int(result.get("agent_version") or 0), result["os_family"]
    result["setup_outdated"] = have < AGENT_REQUIRED[fam]
    if result["setup_outdated"]:
        result["setup_why"] = [t for v, t in sorted(SETUP_CHANGES[fam].items()) if have < v <= AGENT_REQUIRED[fam]] or ["fixes"]
    if windows:
        # Windows services aren't monitored: too many start and stop on their own
        result["failed_units"] = []
        # Defender's Security Intelligence Update (KB2267602) is out several times a day and
        # Defender installs it on its own, so it would always show as pending
        pk = result.get("packages")
        if isinstance(pk, list):
            keep = [x for x in pk if not WIN_IGNORE_UPDATE.search(f"{x.get('name', '')} {x.get('new', '')}")]
            result["packages"] = keep
            result["total"] = len(keep)
            result["security"] = sum(1 for x in keep if x.get("security"))
    for c in (data.get("docker") or {}).get("containers") or []:
        c.update(registry.container_status(c, cache, force=force))
    return result


def _read_status():
    try:
        with open(OUT_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"generated": 0, "hosts": []}


_KEEP = object()


def _update_status(change):
    """Read status.json, let change(data) edit it, write it back atomically. cron and the
    API both write it, so this holds a lock file meanwhile."""
    out_dir = os.path.dirname(OUT_FILE)
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, ".status.lock"), "w") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        data = change(_read_status())
        fd, tmp = tempfile.mkstemp(dir=out_dir, prefix=".status-", suffix=".json")
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, separators=(",", ":"))
        os.chmod(tmp, 0o644)
        os.replace(tmp, OUT_FILE)


IP_RE = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")


def resolve_names(names):
    """{hostname: [IPv4 addresses]} for the names that aren't IPs already (unresolvable ones left out)."""
    todo = sorted({n.lower() for n in names if n and not IP_RE.match(n) and valid_host(n)})

    def one(n):
        try:
            return sorted({ai[4][0] for ai in socket.getaddrinfo(n, None, socket.AF_INET)})
        except OSError:
            return None
    if not todo:
        return {}
    with ThreadPoolExecutor(max_workers=min(16, len(todo))) as ex:       # a name that doesn't resolve can take seconds
        return {n: ips for n, ips in zip(todo, ex.map(one, todo)) if ips is not None}


def _ntp_names(data):
    """Every NTP server named on the page: VMs, ESXi hosts and your defaults."""
    names = [s for h in data.get("hosts", []) for s in h.get("ntp_servers") or []]
    names += [s for x in (data.get("vsphere") or {}).get("hosts") or [] for s in x.get("ntp_servers") or []]
    try:
        with open(os.path.join(STATE_DIR, "settings.json")) as f:
            names += json.load(f).get("ntp_servers") or []
    except (OSError, ValueError):
        pass
    return names


def _write_status(results, full, vsphere_data=_KEEP):
    """Merge new results into status.json, in host-list order (hosts no longer listed drop out)."""
    names = host_names()

    vb_host = veeam.server_host()
    # what NTP server names resolve to, so the page can tell a name and its IP are the same server.
    # Looked up before taking the status lock (DNS can be slow, and the lock holds up every other write)
    resolved = None
    if results or vsphere_data is not _KEEP:
        snap = _read_status()
        merged = {h["host"]: h for h in snap.get("hosts", [])}
        merged.update({r["host"]: r for r in results})
        resolved = resolve_names(_ntp_names({"hosts": [merged[n] for n in names if n in merged],
                                             "vsphere": snap.get("vsphere") if vsphere_data is _KEEP else vsphere_data}))

    def change(old):
        by_host = {h["host"]: h for h in old.get("hosts", [])}
        for r in results:     # remember what kind of machine it was while it's unreachable
            prev = by_host.get(r["host"]) or {}
            if not r.get("ok") and prev.get("virt") and not r.get("virt"):
                r["virt"] = prev["virt"]
            # what Veeam's PowerShell helper found goes to veeam.json, not status.json, and only from
            # the VM picked in Settings → Integrations → Veeam
            ps = r.pop("veeam_ps", _KEEP)
            if r["host"].lower() == vb_host:
                if not r.get("ok"):
                    r["veeam_log"] = prev.get("veeam_log") or "wait"
                elif ps is _KEEP:
                    r["veeam_log"] = "old"          # its status script predates this: Re-run setup
                elif ps is None:
                    r["veeam_log"] = "none"         # Veeam isn't installed on that VM
                else:
                    try:
                        veeam.ingest(r["host"], ps)
                        r["veeam_log"] = "ok"
                    except (OSError, ValueError) as e:
                        print(f"veeam: {r['host']}: {e}", file=sys.stderr)
                        r["veeam_log"] = prev.get("veeam_log") or "wait"
        by_host.update({r["host"]: r for r in results})
        data = {"generated": int(time.time()) if full else old.get("generated", 0),
                "hosts": [by_host[n] for n in names if n in by_host]}
        vs = old.get("vsphere") if vsphere_data is _KEEP else vsphere_data
        if vs:
            data["vsphere"] = vs
        vbh = next((h for h in data["hosts"] if h["host"].lower() == vb_host), None) if vb_host else None
        if vbh:
            for h in data["hosts"]:
                if h is not vbh:
                    h.pop("veeam_log", None)
            data["veeam"] = {vbh["host"]: veeam.summary(vbh["host"], vbh.get("veeam_log") or "wait")}
        data["names"] = resolved if resolved is not None else old.get("names", {})
        return data
    _update_status(change)


def collect(only=None, force=False):
    """Check all hosts (only=None) or the named ones; merge into status.json."""
    hosts = load_hosts()
    targets = hosts if only is None else [h for h in hosts if h["host"] in only]
    cache = registry.Cache()
    results = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        # a full check also reads vCenter, alongside the VMs
        vs = ex.submit(vsphere.collect) if only is None else None
        if targets:
            results = list(ex.map(lambda h: check_host(h, cache, force), targets))
            cache.save()
        vs_data = vs.result() if vs else _KEEP
    _write_status(results, full=only is None, vsphere_data=vs_data)
    return results


def collect_vsphere():
    """Just vCenter (Recheck in the vSphere section, or after its settings change)."""
    data = vsphere.collect()
    _write_status([], full=False, vsphere_data=data)
    return data


def rename_in_status(host, name):
    """Update a VM's friendly name in status.json right away (no recheck needed)."""
    def change(data):
        for h in data.get("hosts", []):
            if h.get("host") == host:
                h["name"] = name
        return data
    _update_status(change)


def prune_status():
    """Drop hosts that are no longer in the host list."""
    _write_status([], full=False)


def set_self(name):
    """Show the dashboard's own VM as `name` (None removes it). Keeps its
    friendly name (and when it was added) if it was already on the dashboard,
    even under a different hostname."""
    current = load_hosts()
    old = next((h for h in current if h.get("self")), None) or next((h for h in current if h["host"] == name), None)
    hosts = [h for h in current if not h.get("self") and h["host"] != name]
    if name:
        entry = {"host": name, "port": 22, "address": "127.0.0.1", "self": True,
                 "added": (old or {}).get("added") or int(time.time())}
        if (old or {}).get("name"):
            entry["name"] = old["name"]
        hosts.insert(0, entry)
    save_hosts(hosts)


def sample_host(h, keep=False):
    """One light 5-minute sample for the history graphs. Returns raw counters or None. keep: also
    return what the Veeam server's helper found (veeam_ps)."""
    windows = h.get("os") == "windows"
    try:
        if windows:
            with open(os.path.join(AGENT_DIR, "windows-probe.ps1")) as f:
                script = "$HlmNoRefresh = $true\n" + f.read()     # just read the last status, don't run the task
            p = subprocess.run(ssh_to(h) + [WIN_BOOT],
                               input=win_input(script).encode(), capture_output=True, timeout=60)
            out = p.stdout.decode("utf-8", "replace").strip().lstrip("\ufeff")
            d = json.JSONDecoder().raw_decode(out[out.index("{"):])[0]
            if not d.get("ok"):
                return None
            mem = d.get("mem") or {}
            raw = {"ts": int(d.get("collected") or time.time()), "mem_total": mem.get("total"),
                   "mem_avail": mem.get("available")}
            if d.get("cpus"):
                raw["cpu_pct"] = 100 * float((d.get("load") or [0])[0]) / d["cpus"]
            if d.get("net_rx") is not None:
                raw.update(rx=int(d["net_rx"]), tx=int(d.get("net_tx") or 0))
            if keep and "veeam_ps" in d:
                raw["veeam_ps"] = d["veeam_ps"]
            return raw
        p = subprocess.run(ssh_to(h) + ["python3", "-"],
                           input=history.LINUX_SAMPLE.encode(), capture_output=True, timeout=30)
        return json.loads(p.stdout.decode().strip().splitlines()[-1]) if p.returncode == 0 else None
    except (subprocess.TimeoutExpired, ValueError, IndexError, OSError):
        return None


def _due(last, minutes):
    """Is it time again? (a minute of slack, since cron starts us every 5 minutes on the dot)"""
    return time.time() - (last or 0) >= minutes * 60 - 60


def sample():
    """Every 5 minutes (cron): vCenter when it's due (fresh numbers and its history), the dashboard's
    own light sample of every machine it's connected to, and the Veeam server's latest results."""
    hosts = load_hosts()
    st = _read_status()
    vb = veeam.server_host()
    with ThreadPoolExecutor(max_workers=8) as ex:
        vs = ex.submit(collect_vsphere) if _due((st.get("vsphere") or {}).get("checked"), schedule.get("vcenter")) else None
        raws = list(ex.map(lambda h: sample_host(h, keep=h["host"].lower() == vb), hosts))
        if vs:
            vs.result()
    for h, raw in zip(hosts, raws):
        ps = raw.pop("veeam_ps", _KEEP) if raw else _KEEP
        if ps is not _KEEP and ps is not None:          # Veeam's helper runs every 5 minutes: pass it on
            def change(d, host=h["host"], ps=ps):
                veeam.ingest(host, ps)
                if (d.get("veeam") or {}).get(host):
                    d["veeam"] = {host: veeam.summary(host, "ok")}
                return d
            try:
                _update_status(change)
            except (OSError, ValueError) as e:
                print(f"veeam: {h['host']}: {e}", file=sys.stderr)
        if raw:
            history.record(h["host"], raw)
    history.forget({h["host"] for h in hosts})
    return sum(1 for r in raws if r)


def main():
    args = sys.argv[1:]
    if args == ["sample"]:
        n = sample()
        print(f"Sampled {n} machine(s)")
        sys.exit(0)
    if args[:1] == ["--add-self"] and len(args) == 2 and valid_host(args[1]):
        set_self(args[1])
        r = collect([args[1]])[0]
        print(f"{args[1]}: " + ("OK" if r.get("ok") else r.get("error", "failed")))
        sys.exit(0 if r.get("ok") else 1)
    if args == ["--remove-self"]:
        set_self(None)
        prune_status()
        sys.exit(0)
    if args == ["--scheduled"]:             # cron, every 5 minutes: a full check only when it's due
        if not _due(_read_status().get("generated"), schedule.get("vms")):
            sys.exit(0)
        args = []
    force = "--force" in args
    names = [a for a in args if a != "--force"]
    results = collect(names or None, force=force)
    bad = [r["host"] for r in results if not r.get("ok")]
    print(f"Checked {len(results)} host(s), {len(bad)} unreachable" + (f": {', '.join(bad)}" if bad else ""))


if __name__ == "__main__":
    main()
