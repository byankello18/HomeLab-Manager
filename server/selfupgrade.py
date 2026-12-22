#!/usr/bin/env python3
"""
homelabmgr self-upgrade runner. Runs as ROOT, started by homelabmgr-selfupgrade.path
when the dashboard drops an upgrade request into /var/lib/homelabmgr/upgrade/.

It re-checks the uploaded archive itself (it doesn't trust the dashboard
process), extracts it into a private root-owned folder and runs install.sh
non-interactively (install.sh reuses the saved answers in /etc/homelabmgr.conf).
Status and log go to /var/lib/homelabmgr-upgrade/ (root-owned, readable by all).
"""
import json, os, re, shutil, stat, subprocess, sys, tarfile, tempfile, time

import archive

INBOX = os.environ.get("HOMELABMGR_UPGRADE_INBOX", "/var/lib/homelabmgr/upgrade")            # written by the API (homelabmgr user)
OUT = os.environ.get("HOMELABMGR_UPGRADE_OUT", "/var/lib/homelabmgr-upgrade")              # written only by root
STATUS = os.path.join(OUT, "status.json")
LOG = os.path.join(OUT, "upgrade.log")
MAX_BYTES = 30 * 1024 * 1024
VERSION_RE = archive.VERSION_RE
HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,62})(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}))*$")
CONF = os.environ.get("HOMELABMGR_CONF", "/etc/homelabmgr.conf")
# the release key as installed (root-owned), not the one in the archive being checked
RELEASE_KEY = os.environ.get("HOMELABMGR_RELEASE_KEY", os.path.join(os.path.dirname(os.path.abspath(__file__)), "release-key.pem"))
SITE = os.environ.get("HOMELABMGR_SITE", "/etc/nginx/sites-available/homelabmgr")


def change_site(rid, kind, updates, label):
    """Change /etc/homelabmgr.conf (web address or HTTPS), then rewrite the nginx site and
    certificates from it. Everything is put back if nginx won't take it."""
    import nginxsite
    write_status(state="running", id=rid, kind=kind, to=label)
    old_conf = open(CONF).read() if os.path.exists(CONF) else ""
    old_site = open(SITE).read() if os.path.exists(SITE) else None
    with open(LOG, "w") as log:
        os.chmod(LOG, 0o644)
        log.write(f"### {label}\n")
        nginxsite.set_conf(updates, CONF)
        ok = nginxsite.apply(nginxsite.read_conf(CONF), log)
        if not ok:
            with open(CONF, "w") as f:
                f.write(old_conf)
            if old_site is not None:
                with open(SITE, "w") as f:
                    f.write(old_site)
                subprocess.run(["systemctl", "reload", "nginx"], capture_output=True)
            log.write("!! Nothing was changed\n")
    conf = nginxsite.read_conf(CONF)
    write_status(state="done" if ok else "failed", id=rid, kind=kind, to=label,
                 names=nginxsite.names_of(conf), https=nginxsite.https_on(conf),
                 **({} if ok else {"error": "see the log"}))
    return 0 if ok else 1


SITES_STATUS = os.path.join(OUT, "sites-status.json")
SITES_LOG = os.path.join(OUT, "sites.log")


def apply_sites(rid):
    """The Sites tab changed: rewrite the nginx sites from sites.json (nginxsite checks every
    entry itself), test and reload. Its own status and log, so the last upgrade's stay put."""
    import nginxsite
    def status(**kw):
        kw["at"] = int(time.time())
        with open(SITES_STATUS + ".tmp", "w") as f:
            json.dump(kw, f)
        os.chmod(SITES_STATUS + ".tmp", 0o644)
        os.replace(SITES_STATUS + ".tmp", SITES_STATUS)
    os.makedirs(OUT, mode=0o755, exist_ok=True)
    status(state="running", id=rid)
    with open(SITES_LOG, "w") as log:
        os.chmod(SITES_LOG, 0o644)
        log.write(f"### Applying the Sites tab ({time.strftime('%Y-%m-%d %H:%M:%S')})\n")
        conf = nginxsite.read_conf(CONF)
        try:
            ok = nginxsite.apply(conf, log)
        except Exception as e:  # noqa
            if hasattr(e, "reason") and not isinstance(e, RuntimeError):     # urllib: say it plainly
                e = f"Couldn't reach pkgs.tailscale.com ({e.reason}). Is the internet reachable from this VM?"
            log.write(f"!! {e}\n")
            ok = False
    active = [x["name"] for x in nginxsite.load_sites(conf) if x["enabled"]] if ok else None
    status(state="done" if ok else "failed", id=rid, **({"active": active} if ok else {"error": "see the log"}))
    return 0 if ok else 1


TS_STATUS = os.path.join(OUT, "tailscale-status.json")
TS_LOG = os.path.join(OUT, "tailscale.log")
TS_SYSCTL = "/etc/sysctl.d/99-homelabmgr-tailscale.conf"


def tailscale(rid, action, on=False):
    """Settings → Remote access: install Tailscale from its own package source and make the
    dashboard its operator, or turn IP forwarding on/off for the subnet router."""
    import urllib.request

    def status(**kw):
        kw.update(at=int(time.time()), id=rid, action=action)
        with open(TS_STATUS + ".tmp", "w") as f:
            json.dump(kw, f)
        os.chmod(TS_STATUS + ".tmp", 0o644)
        os.replace(TS_STATUS + ".tmp", TS_STATUS)
    os.makedirs(OUT, mode=0o755, exist_ok=True)
    status(state="running")
    ok = True
    with open(TS_LOG, "w") as log:
        os.chmod(TS_LOG, 0o644)

        def run(cmd, **kw):
            log.write("$ " + " ".join(cmd) + "\n")
            log.flush()
            p = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               env=dict(os.environ, DEBIAN_FRONTEND="noninteractive"), **kw)
            if p.returncode != 0:
                raise RuntimeError(f"{cmd[0]} failed (exit code {p.returncode})")
        try:
            if action == "install":
                osr = {}
                for line in open("/etc/os-release"):
                    k, _, v = line.strip().partition("=")
                    osr[k] = v.strip('"')
                distro = osr.get("ID", "")
                code = osr.get("VERSION_CODENAME", "")
                if distro not in ("ubuntu", "debian") or not re.match(r"^[a-z]+$", code):
                    raise RuntimeError(f"Only Ubuntu and Debian are supported here (this is {distro} {code})")
                if not shutil.which("tailscale"):
                    base = f"https://pkgs.tailscale.com/stable/{distro}/{code}"
                    log.write(f"==> Adding Tailscale's package source ({base})\n")
                    with urllib.request.urlopen(base + ".noarmor.gpg", timeout=60) as r:
                        key = r.read(200000)
                    with urllib.request.urlopen(base + ".tailscale-keyring.list", timeout=60) as r:
                        lst = r.read(4000).decode()
                    if "pkgs.tailscale.com" not in lst:
                        raise RuntimeError("Tailscale's package list looks wrong")
                    with open("/usr/share/keyrings/tailscale-archive-keyring.gpg", "wb") as f:
                        f.write(key)
                    with open("/etc/apt/sources.list.d/tailscale.list", "w") as f:
                        f.write(lst)
                    run(["apt-get", "-o", "DPkg::Lock::Timeout=300", "update"], timeout=600)
                    run(["apt-get", "-o", "DPkg::Lock::Timeout=300", "install", "-y", "tailscale"], timeout=900)
                run(["systemctl", "enable", "--now", "tailscaled"], timeout=60)
                time.sleep(2)
                run(["tailscale", "set", "--operator=homelabmgr"], timeout=60)
                log.write("==> Tailscale is installed; the dashboard can run it\n")
            elif action == "forwarding":
                if on:
                    with open(TS_SYSCTL, "w") as f:
                        f.write("# HomeLab Manager: this VM is a Tailscale subnet router\n"
                                "net.ipv4.ip_forward = 1\nnet.ipv6.conf.all.forwarding = 1\n")
                    run(["sysctl", "-p", TS_SYSCTL], timeout=30)
                elif os.path.exists(TS_SYSCTL):
                    os.remove(TS_SYSCTL)
                    run(["sysctl", "-w", "net.ipv4.ip_forward=0"], timeout=30)
                    run(["sysctl", "-w", "net.ipv6.conf.all.forwarding=0"], timeout=30)
                log.write(f"==> IP forwarding {'on' if on else 'off'}\n")
        except Exception as e:  # noqa
            log.write(f"!! {e}\n")
            ok = False
    status(state="done" if ok else "failed", **({} if ok else {"error": open(TS_LOG).read().strip().splitlines()[-1][3:] if os.path.exists(TS_LOG) else "failed"}))
    return 0 if ok else 1


def set_server_name(rid, names):
    if not (1 <= len(names) <= 4) or not all(HOST_RE.match(n) and len(n) <= 253 for n in names):
        write_status(state="failed", id=rid, kind="server_name", error="bad name")
        return 1
    return change_site(rid, "server_name", {"SERVER_NAME": " ".join(names)},
                       "Changing the dashboard address to " + " ".join(names))


def set_https(rid, on):
    return change_site(rid, "https", {"HTTPS": "y" if on else "n"},
                       "Turning HTTPS " + ("on" if on else "off"))


ID_RE = re.compile(r"^[0-9a-f]{16,64}$")


def read_nofollow(path, limit):
    """Read a file without following symlinks (the inbox is writable by homelabmgr)."""
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ValueError("not a regular file")
        data = b""
        while len(data) <= limit:
            chunk = os.read(fd, 1 << 20)
            if not chunk:
                break
            data += chunk
        if len(data) > limit:
            raise ValueError("file too large")
        return data
    finally:
        os.close(fd)


def unsigned_allowed():
    """Unsigned upgrades only if root turned them on in /etc/homelabmgr.conf (ALLOW_UNSIGNED_UPGRADES='y')."""
    try:
        import nginxsite
        return nginxsite.read_conf(CONF).get("ALLOW_UNSIGNED_UPGRADES", "").lower() in ("y", "yes")
    except Exception:  # noqa
        return False


def signed(path, sig):
    """Is sig an Ed25519 signature of the file at path by the installed release key?"""
    if not sig or not os.path.exists(RELEASE_KEY):
        return False
    fd, sf = tempfile.mkstemp(prefix="hlm-sig-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(sig)
        p = subprocess.run(["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", RELEASE_KEY, "-rawin",
                            "-in", path, "-sigfile", sf], capture_output=True, timeout=60)
        return p.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        os.unlink(sf)


def write_status(**kw):
    os.makedirs(OUT, mode=0o755, exist_ok=True)
    kw["at"] = int(time.time())
    tmp = STATUS + ".tmp"
    with open(tmp, "w") as f:
        json.dump(kw, f)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATUS)


def main():
    req_path = os.path.join(INBOX, "request.json")
    try:
        req = json.loads(read_nofollow(req_path, 4096))
    except FileNotFoundError:
        return 0
    except Exception as e:  # noqa
        write_status(state="failed", error=f"bad request: {e}")
        return 1
    finally:
        try:
            os.unlink(req_path)       # consume it, so the path unit doesn't fire again
        except OSError:
            pass

    rid = str(req.get("id", ""))
    if req.get("type") == "server_name":
        if not ID_RE.match(rid) or not isinstance(req.get("names"), list):
            write_status(state="failed", error="bad request")
            return 1
        return set_server_name(rid, [str(n) for n in req["names"]])
    if req.get("type") == "sites":
        if not ID_RE.match(rid):
            return 1
        return apply_sites(rid)
    if req.get("type") == "tailscale":
        if not ID_RE.match(rid) or req.get("action") not in ("install", "forwarding"):
            write_status(state="failed", error="bad request")
            return 1
        return tailscale(rid, req["action"], req.get("on") is True)
    if req.get("type") == "https":
        if not ID_RE.match(rid) or not isinstance(req.get("on"), bool):
            write_status(state="failed", error="bad request")
            return 1
        return set_https(rid, req["on"])
    to = str(req.get("version", ""))
    if not ID_RE.match(rid) or not VERSION_RE.match(to):
        write_status(state="failed", error="bad request")
        return 1
    try:
        frm = open(os.environ.get("HOMELABMGR_VERSION_FILE", "/opt/homelabmgr/VERSION")).read().strip()
    except OSError:
        frm = "unknown"
    if not VERSION_RE.match(frm):
        frm = "unknown"

    work = tempfile.mkdtemp(prefix="homelabmgr-upgrade-")   # root-owned, 0700
    os.makedirs(OUT, mode=0o755, exist_ok=True)
    write_status(state="running", id=rid, frm=frm, to=to)
    rc = 1
    with open(LOG, "w") as log:
        os.chmod(LOG, 0o644)
        log.write(f"### Upgrading {frm} -> {to} ({time.strftime('%Y-%m-%d %H:%M:%S')})\n")
        log.flush()
        try:
            tar_copy = os.path.join(work, "upgrade.tar.gz")
            with open(tar_copy, "wb") as f:
                f.write(read_nofollow(os.path.join(INBOX, "pending.tar.gz"), MAX_BYTES))
            # The API checked the signature too, but it runs as a less trusted user: check our own copy
            try:
                sig = read_nofollow(os.path.join(INBOX, "pending.tar.gz.sig"), 4096)
            except (OSError, ValueError):
                sig = b""
            if signed(tar_copy, sig):
                log.write("==> Signature checked: a release signed with the release key\n")
            elif unsigned_allowed():
                log.write("==> Not signed by the release key; installing anyway (ALLOW_UNSIGNED_UPGRADES in /etc/homelabmgr.conf)\n")
            else:
                raise ValueError("this file isn't signed with the release key, so it wasn't installed. Install from "
                                 "GitHub, or upload the release's .tar.gz together with its .tar.gz.sig")
            members, version = archive.check(tar_copy)
            if version != to:
                raise ValueError(f"archive is version {version}, expected {to}")
            with tarfile.open(tar_copy, "r:gz") as tf:
                for m in members:
                    m.uid = m.gid = 0
                    m.uname = m.gname = "root"
                    tf.extract(m, work, set_attrs=True) if sys.version_info < (3, 12) else \
                        tf.extract(m, work, set_attrs=True, filter="data")
            log.write("==> Archive checked and unpacked\n")
            log.flush()
            env = dict(os.environ, DEBIAN_FRONTEND="noninteractive", HOMELABMGR_UNATTENDED="1")
            p = subprocess.run(["bash", "install.sh"], cwd=os.path.join(work, archive.TOP),
                               stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               env=env, timeout=1200)
            rc = p.returncode
        except Exception as e:  # noqa
            log.write(f"\n!! {e}\n")
            rc = 1
        log.write(f"\n### Finished with exit code {rc}\n")
    for n in ("pending.tar.gz", "pending.tar.gz.sig"):
        try:
            os.unlink(os.path.join(INBOX, n))
        except OSError:
            pass
    shutil.rmtree(work, ignore_errors=True)
    write_status(state="done" if rc == 0 else "failed", id=rid, frm=frm, to=to, exit_code=rc)
    return rc


if __name__ == "__main__":
    sys.exit(main())
