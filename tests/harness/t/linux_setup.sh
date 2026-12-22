#!/bin/bash
# HomeLab Manager setup — run as root on a VM (the app does this for you when
# you add a VM or click Re-run setup). Safe to run again; it just re-applies the same config.
#
# Creates the 'homelabmgr' user (SSH key login only, no password), installs three
# helper scripts, and lets homelabmgr run ONLY those scripts as root.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Must run as root." >&2; exit 1; }

echo "==> Creating homelabmgr user"
id homelabmgr >/dev/null 2>&1 || useradd -m -s /bin/bash -c "HomeLab Manager" homelabmgr
passwd -l homelabmgr >/dev/null 2>&1 || true
install -d -m 700 -o homelabmgr -g homelabmgr /home/homelabmgr/.ssh
cat > /home/homelabmgr/.ssh/authorized_keys <<'HOMELABMGR_KEY_EOF'
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITESTKEYTESTKEYTESTKEY homelabmgr
HOMELABMGR_KEY_EOF
chown homelabmgr:homelabmgr /home/homelabmgr/.ssh/authorized_keys
chmod 600 /home/homelabmgr/.ssh/authorized_keys

echo "==> Installing /usr/local/sbin/homelabmgr-upgrade"
cat > /usr/local/sbin/homelabmgr-upgrade <<'HOMELABMGR_UPGRADE_EOF'
#!/bin/bash
# /usr/local/sbin/homelabmgr-upgrade  (root:root, mode 0755) on each VM.
# The homelabmgr user may run ONLY this, via sudo, with one of the fixed
# arguments below (see /etc/sudoers.d/homelabmgr).
set -o pipefail
export DEBIAN_FRONTEND=noninteractive
export NEEDRESTART_MODE=a   # restart affected services without prompting
# Wait for unattended-upgrades instead of failing on the dpkg lock;
# keep your existing config files when a package ships a new one.
APT=(apt-get -o DPkg::Lock::Timeout=600
     -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

refresh() {
  echo "==> apt-get update"
  "${APT[@]}" update
}

upgrade() {
  refresh || return 1
  echo; echo "==> apt-get dist-upgrade"
  "${APT[@]}" -y dist-upgrade || return 1
  echo; echo "==> apt-get autoremove"
  "${APT[@]}" -y autoremove --purge
  "${APT[@]}" -y autoclean >/dev/null
  if [ -f /var/run/reboot-required ]; then
    echo; echo "==> Reboot required for: $(tr '\n' ' ' < /var/run/reboot-required.pkgs 2>/dev/null)"
  fi
}

schedule_reboot() {
  echo "==> Rebooting in 10 seconds"
  # detached, so this SSH session can exit cleanly first
  systemd-run --quiet --on-active=10 /bin/systemctl reboot
}

case "$1" in
  refresh)        refresh ;;
  upgrade)        upgrade ;;
  upgrade-reboot) upgrade || exit 1
                  if [ -f /var/run/reboot-required ]; then schedule_reboot
                  else echo; echo "==> No reboot needed"; fi ;;
  reboot)         schedule_reboot ;;
  *) echo "usage: $0 {refresh|upgrade|upgrade-reboot|reboot}" >&2; exit 2 ;;
esac
HOMELABMGR_UPGRADE_EOF

echo "==> Installing /usr/local/sbin/homelabmgr-docker"
cat > /usr/local/sbin/homelabmgr-docker <<'HOMELABMGR_DOCKER_EOF'
#!/usr/bin/env python3
"""
/usr/local/sbin/homelabmgr-docker  (root:root 0755) on each VM.

The 'homelabmgr' user may run only these exact commands, via sudo:
  homelabmgr-docker status            JSON: containers + local image digests
  homelabmgr-docker update            pull new image and recreate (compose) / pull only (standalone)
  homelabmgr-docker restart

For update/restart, the container names come on stdin, one per line. (The
sudo rule has no wildcards, which also keeps it compatible with sudo-rs.)
Names are checked against the containers that actually exist.
"""
import json, os, re, shutil, subprocess, sys

AGENT_VERSION = 6   # 2: names on stdin, fixed sudo rule; 3: + config helper; 4: + DNS; 5: chrony fix; 6: homelabmgr names
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


def sh(cmd, check=True, capture=True, cwd=None):
    p = subprocess.run(cmd, capture_output=capture, text=True, cwd=cwd, stdin=subprocess.DEVNULL)
    if check and p.returncode != 0:
        raise RuntimeError((p.stderr or p.stdout or "").strip() or f"{cmd[0]} failed")
    return p


def docker_ok():
    if not shutil.which("docker"):
        return False
    return sh(["docker", "info", "--format", "{{.ServerVersion}}"], check=False).returncode == 0


def inspect_all():
    ids = sh(["docker", "ps", "-aq", "--no-trunc"]).stdout.split()
    if not ids:
        return []
    return json.loads(sh(["docker", "inspect"] + ids).stdout)


def compose_cmd():
    if sh(["docker", "compose", "version"], check=False).returncode == 0:
        return ["docker", "compose"]
    if shutil.which("docker-compose"):
        return ["docker-compose"]
    return None


def status():
    if not docker_ok():
        running = shutil.which("docker") is not None
        print(json.dumps({"installed": running, "daemon": False,
                          "error": "Docker daemon not running" if running else None}))
        return
    version = sh(["docker", "version", "--format", "{{.Server.Version}}"], check=False).stdout.strip()
    containers = inspect_all()
    refs = sorted({c["Config"]["Image"] for c in containers})
    images = {}
    for ref in refs:
        p = sh(["docker", "image", "inspect", ref], check=False)
        if p.returncode == 0:
            img = json.loads(p.stdout)[0]
            images[ref] = {"id": img["Id"], "repo_digests": img.get("RepoDigests") or [],
                           "created": img.get("Created", "")}
    out = []
    for c in containers:
        labels = c["Config"].get("Labels") or {}
        ref = c["Config"]["Image"]
        st = c["State"]
        ports = []
        for cport, binds in (c.get("NetworkSettings", {}).get("Ports") or {}).items():
            for b in binds or []:
                if b.get("HostIp") in ("0.0.0.0", "", None):
                    ports.append(f'{b["HostPort"]}->{cport}')
        out.append({
            "name": c["Name"].lstrip("/"),
            "id": c["Id"][:12],
            "image": ref,
            "image_id": c["Image"],                       # image the container runs
            "tag_image_id": images.get(ref, {}).get("id"),  # image the tag points to now
            "repo_digests": images.get(ref, {}).get("repo_digests", []),
            "state": st.get("Status"),
            "health": (st.get("Health") or {}).get("Status"),
            "started": st.get("StartedAt"),
            "restart_count": c.get("RestartCount", 0),
            "ports": sorted(set(ports)),
            "compose_project": labels.get("com.docker.compose.project"),
            "compose_service": labels.get("com.docker.compose.service"),
            "compose_dir": labels.get("com.docker.compose.project.working_dir"),
            "compose_files": labels.get("com.docker.compose.project.config_files"),
        })
    out.sort(key=lambda x: x["name"])
    df = sh(["docker", "system", "df", "--format", "{{json .}}"], check=False).stdout
    usage = []
    for line in df.splitlines():
        try:
            usage.append(json.loads(line))
        except ValueError:
            pass
    print(json.dumps({"installed": True, "daemon": True, "version": version,
                      "compose": bool(compose_cmd()), "containers": out, "usage": usage}))


def pick(names):
    if not names:
        sys.exit("no container names given")
    existing = {c["Name"].lstrip("/"): c for c in inspect_all()}
    chosen = []
    for n in names:
        if not NAME_RE.match(n) or n not in existing:
            sys.exit(f"unknown container: {n}")
        chosen.append(existing[n])
    return chosen


def say(msg):
    print(msg, flush=True)


def stream(cmd, cwd=None):
    say("$ " + " ".join(cmd))
    p = subprocess.run(cmd, cwd=cwd, stdin=subprocess.DEVNULL)
    if p.returncode != 0:
        raise RuntimeError(f"command failed with exit code {p.returncode}")


def update(names):
    chosen = pick(names)
    compose = compose_cmd()
    # group compose services by project so each project is pulled/upped once
    projects, standalone = {}, []
    for c in chosen:
        lab = c["Config"].get("Labels") or {}
        proj, svc = lab.get("com.docker.compose.project"), lab.get("com.docker.compose.service")
        if proj and svc and compose:
            key = (proj, lab.get("com.docker.compose.project.working_dir") or "",
                   lab.get("com.docker.compose.project.config_files") or "")
            projects.setdefault(key, []).append(svc)
        else:
            standalone.append(c)

    failed = False
    for (proj, wd, files), svcs in projects.items():
        say(f"\n==> Compose project '{proj}': {', '.join(svcs)}")
        base = list(compose)
        for f in [x for x in files.split(",") if x]:
            if not os.path.exists(f):
                say(f"!! compose file not found: {f} (was the project moved?)")
                failed = True
                break
            base += ["-f", f]
        else:
            if wd:
                base += ["--project-directory", wd]
            base += ["-p", proj]
            try:
                stream(base + ["pull"] + svcs, cwd=wd or None)
                stream(base + ["up", "-d", "--no-deps"] + svcs, cwd=wd or None)
            except RuntimeError as e:
                say(f"!! {e}")
                failed = True

    for c in standalone:
        name, ref = c["Name"].lstrip("/"), c["Config"]["Image"]
        say(f"\n==> Standalone container '{name}' ({ref})")
        try:
            stream(["docker", "pull", ref])
            say(f"Pulled the new image. '{name}' was started with plain 'docker run', so it\n"
                f"still runs the old image until you recreate it with your original\n"
                f"docker run command (or move it to docker compose for one-click updates).")
        except RuntimeError as e:
            say(f"!! {e}")
            failed = True

    say("\n==> Removing dangling images")
    sh(["docker", "image", "prune", "-f"], check=False, capture=False)
    sys.exit(1 if failed else 0)


def restart(names):
    for c in pick(names):
        stream(["docker", "restart", c["Name"].lstrip("/")])


def main():
    if len(sys.argv) < 2:
        sys.exit("usage: homelabmgr-docker status | update | restart   (names on stdin)")
    cmd, args = sys.argv[1], sys.argv[2:]
    if cmd in ("update", "restart") and not args:
        args = [l.strip() for l in sys.stdin.read(64 * 1024).splitlines() if l.strip()][:100]
    try:
        if cmd == "status" and not args:
            status()
        elif cmd == "update":
            update(args)
        elif cmd == "restart":
            restart(args)
        else:
            sys.exit("usage: homelabmgr-docker status | update <name>... | restart <name>...")
    except RuntimeError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
HOMELABMGR_DOCKER_EOF

echo "==> Installing /usr/local/sbin/homelabmgr-config"
cat > /usr/local/sbin/homelabmgr-config <<'HOMELABMGR_CONFIG_EOF'
#!/usr/bin/env python3
"""
/usr/local/sbin/homelabmgr-config  (root:root 0755) on each VM.

The 'homelabmgr' user may run only these exact commands, via sudo:
  homelabmgr-config timezone      set the timezone       (name on stdin, e.g. America/New_York)
  homelabmgr-config ntp           set the NTP server(s)  (hostnames/IPs on stdin, space separated)
  homelabmgr-config dns           set the DNS servers    (IP addresses on stdin, primary first)

Values come on stdin so the sudo rule has no wildcards (sudo-rs compatible),
and they're checked here before anything is changed.
NTP works with systemd-timesyncd (older Ubuntu) and chrony (newer Ubuntu).
DNS is set with a systemd-networkd drop-in for the main network interface,
which replaces whatever netplan/DHCP provide (netplan's own files aren't
touched), and is applied to the running resolver straight away.
"""
import glob, ipaddress, os, re, shutil, subprocess, sys, time

AGENT_VERSION = 6   # 5: chrony also turns off Ubuntu's pools in sources.d (Ubuntu 24.10+); 6: homelabmgr names
HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,62})(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}))*$")
TIMESYNCD_DROPIN = "/etc/systemd/timesyncd.conf.d/50-homelabmgr.conf"
CHRONY_CONF = "/etc/chrony/chrony.conf"
CHRONY_SOURCES = "/etc/chrony/sources.d/homelabmgr.sources"
DISABLED = "#homelabmgr-disabled# "


def run(cmd, check=True):
    print("$ " + " ".join(cmd), flush=True)
    p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    out = (p.stdout + p.stderr).strip()
    if out:
        print(out, flush=True)
    if check and p.returncode != 0:
        sys.exit(f"!! command failed: {' '.join(cmd)}")
    return p


def active(unit):
    return subprocess.run(["systemctl", "is-active", "--quiet", unit], stdin=subprocess.DEVNULL).returncode == 0


def unit_exists(unit):
    return subprocess.run(["systemctl", "cat", unit], stdin=subprocess.DEVNULL,
                          capture_output=True).returncode == 0


def set_timezone(value):
    zones = subprocess.run(["timedatectl", "list-timezones"], capture_output=True, text=True,
                           stdin=subprocess.DEVNULL).stdout.split()
    if value not in zones:
        sys.exit(f"!! unknown timezone: {value}")
    run(["timedatectl", "set-timezone", value])
    print(f"==> Timezone is now {value}")


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".homelabmgr-tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def set_ntp_chrony(servers, unit):
    write(CHRONY_SOURCES, "# Managed by homelabmgr (Default settings)\n"
          + "".join(f"server {s} iburst\n" for s in servers))
    # Newer Ubuntu keeps its default (NTS) servers in sources.d/ubuntu-ntp-pools.sources.
    # Tell the package not to recreate it on upgrades (Ubuntu's supported switch)...
    if shutil.which("debconf-set-selections"):
        p = subprocess.run(["debconf-set-selections"], input="chrony chrony/configure_ubuntu_pools_in_sourcesd boolean false\n",
                           text=True, capture_output=True)
        if p.returncode == 0:
            print("==> Told the chrony package not to re-add Ubuntu's default time servers on upgrades")
    # ...and turn off every other .sources file (chrony only reads *.sources), keeping it as a backup
    for f in sorted(glob.glob(os.path.join(os.path.dirname(CHRONY_SOURCES), "*.sources"))):
        if os.path.abspath(f) != os.path.abspath(CHRONY_SOURCES):
            os.replace(f, f + ".homelabmgr-disabled")
            print(f"==> Turned off {f} (renamed to {os.path.basename(f)}.homelabmgr-disabled)")
    # server/pool lines in conf.d files would be used too
    for f in sorted(glob.glob(os.path.join(os.path.dirname(CHRONY_CONF), "conf.d", "*.conf"))):
        txt = open(f).read()
        new = re.sub(r"(?m)^(\s*(?:pool|server)\s)", DISABLED + r"\1", txt)
        if new != txt:
            write(f + ".homelabmgr-backup", txt)
            write(f, new)
            print(f"==> Turned off the server/pool lines in {f} (backup: {os.path.basename(f)}.homelabmgr-backup)")
    # and the main config file's own default pools (older Ubuntu)
    if os.path.exists(CHRONY_CONF):
        lines, changed = open(CHRONY_CONF).read().splitlines(True), False
        for i, l in enumerate(lines):
            if re.match(r"^\s*(pool|server)\s", l):
                lines[i] = DISABLED + l
                changed = True
        if changed:
            write(CHRONY_CONF + ".homelabmgr-backup", open(CHRONY_CONF).read())
            write(CHRONY_CONF, "".join(lines))
            print(f"==> Turned off the default pool/server lines in {CHRONY_CONF} (backup: {CHRONY_CONF}.homelabmgr-backup)")
    run(["systemctl", "restart", unit])
    out = subprocess.run(["chronyc", "-n", "sources"], capture_output=True, text=True,
                         stdin=subprocess.DEVNULL).stdout.strip()
    if out:
        print("==> chrony's sources now:\n" + out)


def set_ntp_timesyncd(servers):
    write(TIMESYNCD_DROPIN, "# Managed by homelabmgr (Default settings)\n[Time]\nNTP=" + " ".join(servers) + "\n")
    run(["timedatectl", "set-ntp", "true"], check=False)
    run(["systemctl", "restart", "systemd-timesyncd"])


def set_ntp(servers):
    if not 1 <= len(servers) <= 5 or not all(HOST_RE.match(s) and len(s) <= 253 for s in servers):
        sys.exit("!! give 1 to 5 NTP servers (hostnames or IP addresses)")
    chrony = next((u for u in ("chrony", "chronyd") if active(u)), None)
    if chrony:
        print(f"==> Using chrony; setting NTP server(s): {' '.join(servers)}")
        set_ntp_chrony(servers, chrony)
    elif active("systemd-timesyncd") or unit_exists("systemd-timesyncd.service"):
        print(f"==> Using systemd-timesyncd; setting NTP server(s): {' '.join(servers)}")
        set_ntp_timesyncd(servers)
    else:
        sys.exit("!! no time-sync service found (install chrony or systemd-timesyncd)")
    for _ in range(10):      # give it a moment to sync
        time.sleep(1)
        p = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if p.stdout.strip() == "yes":
            print("==> Clock is synchronized")
            return
    print("==> Settings applied; the clock hasn't reported a sync yet (it can take a minute)")


def default_iface():
    out = subprocess.run(["ip", "-o", "route", "show", "default"], capture_output=True, text=True,
                         stdin=subprocess.DEVNULL).stdout
    m = re.search(r"\bdev (\S+)", out)
    return m.group(1) if m else None


def set_dns(servers):
    try:
        servers = [str(ipaddress.ip_address(s)) for s in servers]
    except ValueError:
        sys.exit("!! DNS servers must be IP addresses")
    if not 1 <= len(servers) <= 3:
        sys.exit("!! give 1 to 3 DNS servers")
    iface = default_iface()
    if not iface:
        sys.exit("!! couldn't find the main network interface (no default route)")
    netfile = None
    if active("systemd-networkd"):
        out = subprocess.run(["networkctl", "status", iface, "--no-pager"], capture_output=True, text=True,
                             stdin=subprocess.DEVNULL).stdout
        m = re.search(r"Network File:\s*(\S+)", out)
        if m and m.group(1) not in ("n/a", "-"):
            netfile = m.group(1)
    if netfile:
        dropin = f"/etc/systemd/network/{os.path.basename(netfile)}.d/50-homelabmgr-dns.conf"
        write(dropin, "# Managed by homelabmgr (Default settings): use only these DNS servers\n"
              "[Network]\nDNS=\n" + "".join(f"DNS={s}\n" for s in servers)
              + "\n[DHCPv4]\nUseDNS=no\n\n[DHCPv6]\nUseDNS=no\n\n[IPv6AcceptRA]\nUseDNS=no\n")
        print(f"==> {iface}: DNS set to {' '.join(servers)} in {dropin}")
        if shutil.which("resolvectl"):              # take effect now, without touching the network
            run(["resolvectl", "dns", iface] + servers)
            run(["resolvectl", "flush-caches"], check=False)
        # make networkd pick up the drop-in a moment after this SSH session ends
        run(["systemd-run", "--quiet", "--on-active=5", "/usr/bin/networkctl", "reload"], check=False)
    elif active("systemd-resolved"):
        write("/etc/systemd/resolved.conf.d/50-homelabmgr-dns.conf",
              "# Managed by homelabmgr (Default settings)\n[Resolve]\nDNS=" + " ".join(servers) + "\n")
        run(["systemctl", "restart", "systemd-resolved"])
        print(f"==> Set as the global DNS servers. {iface} isn't managed by systemd-networkd, so DNS "
              "servers handed out by DHCP may still be used alongside these.")
    else:
        sys.exit("!! this VM doesn't use systemd-networkd or systemd-resolved; set DNS by hand")
    out = subprocess.run(["resolvectl", "dns", iface], capture_output=True, text=True,
                         stdin=subprocess.DEVNULL).stdout.strip()
    if out:
        print("==> Now: " + out)


def main():
    if len(sys.argv) != 2 or sys.argv[1] not in ("timezone", "ntp", "dns"):
        sys.exit("usage: homelabmgr-config timezone|ntp|dns   (value on stdin)")
    value = sys.stdin.read(4096)
    if sys.argv[1] == "timezone":
        tz = value.strip()
        if not re.match(r"^[A-Za-z0-9_+\-]+(/[A-Za-z0-9_+\-]+){0,2}$", tz):
            sys.exit("!! bad timezone name")
        set_timezone(tz)
    elif sys.argv[1] == "dns":
        set_dns(value.split())
    else:
        set_ntp(value.split())


if __name__ == "__main__":
    main()
HOMELABMGR_CONFIG_EOF
chown root:root /usr/local/sbin/homelabmgr-upgrade /usr/local/sbin/homelabmgr-docker /usr/local/sbin/homelabmgr-config
chmod 755 /usr/local/sbin/homelabmgr-upgrade /usr/local/sbin/homelabmgr-docker /usr/local/sbin/homelabmgr-config

echo "==> Installing sudo rule /etc/sudoers.d/homelabmgr"
tmp=$(mktemp)
cat > "$tmp" <<'HOMELABMGR_SUDO_EOF'
# Managed by homelabmgr. The homelabmgr user may run only these commands as root.
Cmnd_Alias HOMELABMGR_APT = /usr/local/sbin/homelabmgr-upgrade refresh, \
                        /usr/local/sbin/homelabmgr-upgrade upgrade, \
                        /usr/local/sbin/homelabmgr-upgrade upgrade-reboot, \
                        /usr/local/sbin/homelabmgr-upgrade reboot
Cmnd_Alias HOMELABMGR_DOCKER = /usr/local/sbin/homelabmgr-docker status, \
                           /usr/local/sbin/homelabmgr-docker update, \
                           /usr/local/sbin/homelabmgr-docker restart
Cmnd_Alias HOMELABMGR_CONFIG = /usr/local/sbin/homelabmgr-config timezone, \
                           /usr/local/sbin/homelabmgr-config ntp, \
                           /usr/local/sbin/homelabmgr-config dns
homelabmgr ALL=(root) NOPASSWD: HOMELABMGR_APT, HOMELABMGR_DOCKER, HOMELABMGR_CONFIG
HOMELABMGR_SUDO_EOF
if ! visudo -cf "$tmp"; then
  rm -f "$tmp"
  echo "!! This VM's sudo rejected the homelabmgr rule (see above)." >&2
  exit 3
fi
install -m 440 -o root -g root "$tmp" /etc/sudoers.d/homelabmgr
rm -f "$tmp"

if ! command -v python3 >/dev/null; then
  echo "==> Installing python3 (needed for health checks)"
  apt-get update -qq && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3
fi

echo "==> Done: $(hostname) is ready for the dashboard"