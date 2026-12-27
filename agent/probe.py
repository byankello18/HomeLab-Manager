#!/usr/bin/env python3
"""
HomeLab Manager probe: piped over SSH to each VM and run as the unprivileged
'homelabmgr' user (`ssh homelabmgr@vm python3 - < probe.py`). Prints one JSON object with the
VM's update status, health and Docker info. Nothing is installed by this file.
Standard library only; works on Ubuntu 20.04+.
"""
import json, os, re, shutil, socket, subprocess, time


def helper(name):
    """A helper setup installed: /usr/local/sbin/homelabmgr-<name>."""
    return f"/usr/local/sbin/homelabmgr-{name}"

SKIP_FS = {"tmpfs", "devtmpfs", "squashfs", "overlay", "efivarfs", "ramfs",
           "fuse.lxcfs", "nsfs", "tracefs", "autofs", "devpts", "proc", "sysfs"}
# shares from somewhere else (a NAS, the host): listed, but not counted as the VM's own disk
NET_FS = {"nfs", "nfs4", "cifs", "smb3", "smbfs", "fuse.sshfs", "sshfs", "9p", "virtiofs", "glusterfs",
          "fuse.glusterfs", "ceph", "fuse.ceph", "fuse.rclone", "fuse.s3fs", "davfs", "fuse.davfs2", "afs", "lustre", "beegfs"}


def run(cmd, timeout=20):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, shell=isinstance(cmd, str))
        return p.returncode, p.stdout, p.stderr
    except Exception as e:  # noqa
        return 1, "", str(e)


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return default


def mtime(path):
    try:
        return int(os.stat(path).st_mtime)
    except OSError:
        return 0


def os_release():
    d = {}
    for line in read("/etc/os-release").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            d[k] = v.strip().strip('"')
    return d


def meminfo():
    m = {}
    for line in read("/proc/meminfo").splitlines():
        parts = line.split()
        if len(parts) >= 2:
            m[parts[0].rstrip(":")] = int(parts[1]) * 1024
    return {
        "total": m.get("MemTotal", 0),
        "available": m.get("MemAvailable", 0),
        "swap_total": m.get("SwapTotal", 0),
        "swap_free": m.get("SwapFree", 0),
    }


def disks():
    rc, out, _ = run(["df", "-PT", "-B1"])
    res, seen = [], set()
    for line in out.splitlines()[1:]:
        p = line.split()
        if len(p) < 7:
            continue
        dev, fstype, size, used, avail, _pct, mnt = p[0], p[1], p[2], p[3], p[4], p[5], " ".join(p[6:])
        if fstype in SKIP_FS or mnt.startswith(("/snap", "/run", "/sys", "/proc", "/dev")) \
                or mnt.startswith("/boot/efi") or dev in seen:
            continue
        seen.add(dev)
        size, used, avail = int(size), int(used), int(avail)
        if size == 0:
            continue
        d = {"mount": mnt, "fstype": fstype, "size": size, "used": used, "avail": avail,
             "pct": round(100.0 * used / max(1, used + avail), 1)}
        if fstype in NET_FS or dev.startswith("//"):
            d["net"] = True
        res.append(d)
    return res


def held_back():
    """Ask apt (dry run, no root needed) which upgradable packages it would NOT
    install right now: phased updates Ubuntu is still rolling out, and packages
    kept back (usually because they'd need new dependencies)."""
    rc, out, _ = run("LANG=C apt-get -s -o Debug::NoLocking=1 dist-upgrade 2>/dev/null", timeout=90)
    held, cur = {}, None
    for line in out.splitlines():
        if line.startswith("The following upgrades have been deferred due to phasing"):
            cur = "phased"
        elif line.startswith("The following packages have been kept back"):
            cur = "kept back"
        elif cur and line.startswith(" "):
            for name in line.split():
                held[name.split(":")[0]] = cur
        else:
            cur = None
    return held


def apt_updates():
    rc, out, _ = run("LANG=C apt list --upgradable 2>/dev/null", timeout=60)
    pkgs = []
    for line in out.splitlines():
        if "/" not in line or line.startswith("Listing"):
            continue
        try:
            name_suite, rest = line.split(" ", 1)
            name, suite = name_suite.split("/", 1)
            new = rest.split(" ")[0]
            old = rest.split("upgradable from: ", 1)[1].rstrip("]") if "upgradable from:" in rest else ""
            pkgs.append({"name": name, "new": new, "old": old, "security": "-security" in suite})
        except ValueError:
            continue
    if pkgs:
        held = held_back()
        for p in pkgs:
            if p["name"] in held:
                p["held"] = held[p["name"]]
    pkgs.sort(key=lambda x: (bool(x.get("held")), not x["security"], x["name"]))
    return pkgs


def last_apt_upgrade():
    # newest "End-Date" in apt history that followed an upgrade/install
    txt = read("/var/log/apt/history.log")
    ends = re.findall(r"^End-Date:\s*(.+)$", txt, re.M)
    if ends:
        try:
            return int(time.mktime(time.strptime(ends[-1].strip(), "%Y-%m-%d  %H:%M:%S")))
        except ValueError:
            pass
    return mtime("/var/log/apt/history.log")


def unattended_enabled():
    rc, out, _ = run(["apt-config", "dump"])
    m = re.search(r'APT::Periodic::Unattended-Upgrade\s+"(\d+)"', out)
    return bool(m and m.group(1) != "0")


def ips():
    rc, out, _ = run(["ip", "-o", "-4", "addr", "show", "scope", "global"])
    res = []
    for line in out.splitlines():
        p = line.split()
        if len(p) >= 4 and not p[1].startswith(("docker", "br-", "veth", "virbr")):
            res.append(p[3].split("/")[0])
    return res


def failed_units():
    rc, out, _ = run(["systemctl", "--failed", "--no-legend", "--plain", "--no-pager"])
    return [l.split()[0] for l in out.splitlines() if l.strip()]


def is_active(unit):
    rc, out, _ = run(["systemctl", "is-active", unit])
    return out.strip() == "active"


def cpu_model():
    for line in read("/proc/cpuinfo").splitlines():
        if line.startswith("model name"):
            return re.sub(r"\s+", " ", line.split(":", 1)[1]).strip()
    return ""


def autoupdate():
    """Scheduled updates set up from the dashboard: the settings, the next run, the last result."""
    conf = {}
    for line in read("/etc/homelabmgr/autoupdate.conf").splitlines():
        k, _, v = line.partition("=")
        if k.strip() and not k.startswith("#"):
            conf[k.strip()] = v.strip()
    out = {"on": bool(conf) and os.path.exists("/etc/systemd/system/homelabmgr-autoupdate.timer")}
    if conf:
        out.update(days=conf.get("DAYS", ""), time=conf.get("TIME", ""), mode=conf.get("MODE", "all"),
                   reboot=conf.get("REBOOT") == "yes")
    if out["on"]:
        try:
            p = subprocess.run(["systemctl", "show", "homelabmgr-autoupdate.timer", "-p", "NextElapseUSecRealtime", "--value"],
                               capture_output=True, text=True, timeout=10)
            nxt = p.stdout.strip()
            if nxt and nxt != "n/a":
                d = subprocess.run(["date", "-d", nxt, "+%s"], capture_output=True, text=True, timeout=10)
                out["next"] = int(d.stdout.strip()) if d.returncode == 0 else None
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    try:
        last = json.loads(read("/var/lib/homelabmgr/autoupdate-last.json") or "null")
        if isinstance(last, dict):
            out["last"] = last
    except ValueError:
        pass
    return out


def agent_version():
    versions = [1]
    for f in (helper("docker"), helper("config")):
        m = re.search(r"^AGENT_VERSION = (\d+)", read(f), re.M)
        if m:
            versions.append(int(m.group(1)))
    return max(versions)


def _conf_servers(paths):
    """server/pool lines from chrony or ntpd config files (comments skipped)."""
    out = []
    for path in paths:
        for line in read(path).splitlines():
            m = re.match(r"^\s*(server|pool|peer)\s+(\S+)", line)
            if m and m.group(2) not in out:
                out.append(m.group(2))
    return out


def dns_info():
    """DNS servers the VM is using for its main interface (primary first)."""
    rc, out, _ = run(["ip", "-o", "route", "show", "default"])
    m = re.search(r"\bdev (\S+)", out)
    iface = m.group(1) if m else None
    clean = lambda s: s.split("#")[0].split("%")[0]
    info = {"dns_servers": [], "dns_iface": iface, "dns_current": None, "dns_global": []}
    if is_active("systemd-resolved"):
        rc, out, _ = run(["resolvectl", "dns"])
        for line in out.splitlines():
            label, _, vals = line.partition(":")
            vals = [clean(v) for v in vals.split()]
            if label.strip() == "Global":
                info["dns_global"] = vals
            elif iface and f"({iface})" in label:
                info["dns_servers"] = vals
        if not info["dns_servers"]:
            info["dns_servers"] = info["dns_global"]
        if iface:
            rc, out, _ = run(["resolvectl", "status", iface])
            m = re.search(r"Current DNS Server:\s*(\S+)", out)
            info["dns_current"] = clean(m.group(1)) if m else None
    else:
        info["dns_servers"] = re.findall(r"^\s*nameserver\s+(\S+)", read("/etc/resolv.conf"), re.M)
    return info


def time_info():
    """Timezone, which time-sync service runs, the NTP server(s) it's set to use."""
    rc, tz, _ = run(["timedatectl", "show", "-p", "Timezone", "--value"])
    tz = tz.strip()
    if not tz:   # fallback without systemd
        tz = read("/etc/timezone").strip() or os.path.realpath("/etc/localtime").split("zoneinfo/")[-1]
    info = {"timezone": tz, "ntp_service": None, "ntp_servers": [], "ntp_source": None, "ntp_current": None}
    if is_active("chrony") or is_active("chronyd"):
        import glob
        info["ntp_service"] = "chrony"
        files = (["/etc/chrony/chrony.conf"] + sorted(glob.glob("/etc/chrony/conf.d/*.conf"))
                 + sorted(glob.glob("/etc/chrony/sources.d/*.sources")))
        info["ntp_servers"] = _conf_servers(files)
        info["ntp_source"] = "configured"
        rc, out, _ = run(["chronyc", "-c", "tracking"], timeout=5)
        parts = out.strip().split(",")
        if rc == 0 and len(parts) > 1 and parts[1] not in ("", "0.0.0.0", "127.127.1.1"):
            info["ntp_current"] = parts[1]
    elif is_active("systemd-timesyncd"):
        info["ntp_service"] = "timesyncd"
        rc, out, _ = run(["timedatectl", "show-timesync"])
        kv = dict(l.split("=", 1) for l in out.splitlines() if "=" in l)
        for key, src in (("SystemNTPServers", "configured"), ("LinkNTPServers", "dhcp"),
                         ("FallbackNTPServers", "fallback")):
            if kv.get(key, "").split():
                info["ntp_servers"], info["ntp_source"] = kv[key].split(), src
                break
        info["ntp_current"] = kv.get("ServerName") or None
    elif is_active("ntpsec") or is_active("ntp"):
        info["ntp_service"] = "ntpd"
        info["ntp_servers"] = _conf_servers(["/etc/ntpsec/ntp.conf", "/etc/ntp.conf"])
        info["ntp_source"] = "configured"
    return info


def docker_info():
    has_docker = shutil.which("docker") is not None or os.path.exists("/var/run/docker.sock")
    if not has_docker:
        return {"installed": False}
    h = helper("docker")
    if not os.path.exists(h):
        return {"installed": True, "error": f"{os.path.basename(h)} helper missing; re-run setup"}
    rc, out, err = run(["sudo", "-n", h, "status"], timeout=60)
    if rc != 0:
        return {"installed": True, "error": (err.strip() or out.strip() or "helper failed")[-300:]}
    try:
        return json.loads(out)
    except ValueError:
        return {"installed": True, "error": "bad JSON from helper"}


def main():
    osr = os_release()
    up = float(read("/proc/uptime", "0").split()[0] or 0)
    load = [float(x) for x in read("/proc/loadavg", "0 0 0").split()[:3]]
    pkgs = apt_updates()
    rc, virt, _ = run(["systemd-detect-virt"])
    rc, cont, _ = run(["systemd-detect-virt", "--container"])
    cont = cont.strip() if rc == 0 and cont.strip() not in ("", "none") else ""     # lxc, docker…: the host keeps the clock
    rc, ntp, _ = run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"])
    rc, who, _ = run(["who"])
    data = {
        "ok": True,
        "hostname": socket.gethostname(),
        "os": osr.get("PRETTY_NAME", ""),
        "os_version": osr.get("VERSION_ID", ""),
        "kernel": os.uname().release,
        "arch": os.uname().machine,
        "virt": virt.strip(),
        "container": cont,
        "vmtools": is_active("open-vm-tools") or is_active("vmtoolsd"),
        "cpu_model": cpu_model(),
        "cpus": os.cpu_count() or 1,
        "load": load,
        "uptime": int(up),
        "mem": meminfo(),
        "disks": disks(),
        "ips": ips(),
        "failed_units": failed_units(),
        "ntp_synced": ntp.strip() == "yes",
        **time_info(),
        **({"ntp_service": "host", "ntp_servers": [], "ntp_source": "host", "ntp_current": None} if cont else {}),
        **dns_info(),
        "users": len([l for l in who.splitlines() if l.strip()]),
        "procs": len([d for d in os.listdir("/proc") if d.isdigit()]),
        "packages": pkgs,
        # counts only what an upgrade would actually install now
        "total": sum(1 for p in pkgs if not p.get("held")),
        "security": sum(1 for p in pkgs if p["security"] and not p.get("held")),
        "held": sum(1 for p in pkgs if p.get("held")),
        "reboot_required": os.path.exists("/var/run/reboot-required"),
        "reboot_pkgs": [l for l in read("/var/run/reboot-required.pkgs").splitlines() if l.strip()],
        "apt_lists_updated": max(mtime("/var/lib/apt/periodic/update-success-stamp"),
                                 mtime("/var/cache/apt/pkgcache.bin")),
        "last_upgrade": last_apt_upgrade(),
        "unattended_upgrades": unattended_enabled(),
        "autoupdate": autoupdate(),
        "agent_ok": os.path.exists(helper("upgrade")),
        "agent_version": agent_version(),
        "docker": docker_info(),
    }
    print(json.dumps(data))


if __name__ == "__main__":
    main()
