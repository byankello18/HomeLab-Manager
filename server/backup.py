"""
Encrypted backup and restore of everything needed to rebuild the app on a new machine: the VM list and
its defaults, saved credentials, every integration (vCenter, Proxmox, TrueNAS, IPMI, UPS, UniFi and DNS,
Veeam, Plex, Tailscale, email), Sites, Apps links and their icons, the name, logo, theme and tabs, alert
rules and phone alert devices, the shutdown plan (and which stages have been tested), the weekly summary,
update and backup settings, the rack and its photos, and the app's SSH key and known_hosts (so VMs don't
need setup again).

Not included, on purpose: sign-in accounts (a new install sets its own), readings and graph history
(collected again: vCenter and Proxmox hand their history back), logs, and the web address and HTTPS
certificate (they belong to the machine; set them in Settings → Web Address & HTTPS).

The file is a JSON bundle encrypted by openssl (AES-256-CBC, key from the passphrase
with PBKDF2, 600k iterations). It can be decrypted by hand with:
  openssl enc -d -aes-256-cbc -pbkdf2 -iter 600000 -in FILE
"""
import base64, json, os, subprocess, tempfile, time

import autobackup, bmc, brand, mailer, weekly, plex, proxmox, collect, dns, links, monitor, powerplan, rack, releases, schedule, sites, store, tailscale, truenas, ups, veeam, vsphere, webpush

FORMAT = "homelabmgr-backup-1"
ITER = "600000"
MAX_BYTES = 3 * 1024 * 1024


def _files():
    """name in the bundle -> (path, mode)"""
    return {
        "hosts.json": (collect.HOSTS_FILE, 0o644),
        "settings.json": (store.SETTINGS_FILE, 0o644),
        "credentials.json": (store.CREDS_FILE, 0o600),
        "vcenter.json": (vsphere.CONF_FILE, 0o600),
        "sites.json": (sites.SITES_FILE, 0o644),
        "brand.json": (brand.BRAND_FILE, 0o644),
        "brand-logo": (brand.LOGO_FILE, 0o644),
        "links.json": (links.LINKS_FILE, 0o644),
        "dns.json": (dns.DNS_FILE, 0o644),
        "dns-integrations.json": (dns.LINKS_FILE, 0o600),
        "ups.json": (ups.CONF_FILE, 0o600),
        "ups-events.json": (ups.EVENTS_FILE, 0o644),
        "truenas.json": (truenas.CONF_FILE, 0o600),
        "bmc.json": (bmc.CONF_FILE, 0o600),
        "mail.json": (mailer.CONF_FILE, 0o600),
        "weekly.json": (weekly.STATE_FILE, 0o640),
        "plex.json": (plex.CONF_FILE, 0o600),
        "proxmox.json": (proxmox.CONF_FILE, 0o600),
        "plex-plays.json": (plex.PLAYS_FILE, 0o640),
        "veeam.json": (veeam.STATE_FILE, 0o644),
        "veeam-conf.json": (veeam.CONF_FILE, 0o600),
        "alerts.json": (monitor.CONF_FILE, 0o644),
        "push.json": (webpush.PUSH_FILE, 0o600),
        "powerplan.json": (powerplan.CONF_FILE, 0o600),
        "powerplan-verified.json": (powerplan.VERIFIED_FILE, 0o600),
        "powerplan-runs.json": (powerplan.RUNS_FILE, 0o600),
        "tailscale.json": (tailscale.CONF_FILE, 0o644),
        "schedule.json": (schedule.FILE, 0o644),
        "releases.json": (releases.CONF_FILE, 0o600),
        "autobackup.json": (autobackup.CONF_FILE, 0o600),
        "rack.json": (rack.FILE, 0o640),
        "ssh_key": (collect.SSH_KEY, 0o600),
        "ssh_key.pub": (collect.SSH_KEY + ".pub", 0o644),
        "known_hosts": (collect.KNOWN_HOSTS, 0o644),
        **{name: (path, 0o644) for name, path in links.icon_files().items()},
        **{name: (path, 0o640) for name, path in rack.photo_files().items()},
    }


def _path_of(name):
    """Where a bundle item goes; link icons are named by their link's id."""
    if name.startswith("link-icons/") and links.ID_RE.match(name[len("link-icons/"):]):
        return os.path.join(links.ICON_DIR, name[len("link-icons/"):]), 0o644
    if name.startswith("rack-photos/") and rack.PHOTO_RE.match(name[len("rack-photos/"):]):
        return os.path.join(rack.PHOTO_DIR, name[len("rack-photos/"):]), 0o640
    return _files().get(name)


def _openssl(args, data, passphrase):
    env = dict(os.environ, HOMELABMGR_BACKUP_PASS=passphrase)
    p = subprocess.run(["openssl", "enc", "-aes-256-cbc", "-pbkdf2", "-iter", ITER, "-md", "sha256",
                        "-pass", "env:HOMELABMGR_BACKUP_PASS"] + args,
                       input=data, capture_output=True, env=env, timeout=60)
    return p


def make(passphrase, version):
    if len(passphrase) < 8:
        raise ValueError("Use a passphrase of at least 8 characters")
    bundle = {"format": FORMAT, "version": version, "made": int(time.time()), "files": {}}
    for name, (path, _) in _files().items():
        try:
            with open(path, "rb") as f:
                bundle["files"][name] = base64.b64encode(f.read()).decode()
        except FileNotFoundError:
            pass
    p = _openssl(["-salt"], json.dumps(bundle).encode(), passphrase)
    if p.returncode != 0:
        raise RuntimeError("openssl couldn't encrypt the backup: " + p.stderr.decode("utf-8", "replace").strip())
    if len(p.stdout) > MAX_BYTES:
        raise ValueError("The backup would be too big to restore; remove some uploaded link icons first")
    return p.stdout


def read(data, passphrase):
    """Decrypt and check a backup. Returns the bundle."""
    if not data.startswith(b"Salted__") or len(data) > MAX_BYTES:
        raise ValueError("That isn't a dashboard backup file")
    p = _openssl(["-d"], data, passphrase)
    if p.returncode != 0:
        raise ValueError("Wrong passphrase (or the file is damaged)")
    try:
        bundle = json.loads(p.stdout)
    except ValueError:
        raise ValueError("Wrong passphrase (or the file is damaged)")
    if not isinstance(bundle, dict) or bundle.get("format") != FORMAT or not isinstance(bundle.get("files"), dict):
        raise ValueError("That isn't a dashboard backup file")
    files = {}
    for name, b64 in bundle["files"].items():
        if not _path_of(name) or not isinstance(b64, str):
            raise ValueError(f"Unexpected item in the backup: {name}")
        files[name] = base64.b64decode(b64)
    # sanity checks before anything is overwritten
    for name, d in files.items():
        if name.endswith(".json"):
            try:
                json.loads(d)
            except ValueError:
                raise ValueError(f"{name} in the backup is damaged")
    hosts = json.loads(files.get("hosts.json", b"[]"))
    if not isinstance(hosts, list) or not all(isinstance(h, dict) and collect.valid_host(h.get("host", "")) for h in hosts):
        raise ValueError("The VM list in the backup isn't valid")
    if "brand-logo" in files and not brand.logo_type(files["brand-logo"]):
        raise ValueError("The logo in the backup isn't a picture")
    if any(n.startswith("link-icons/") and not brand.logo_type(d) for n, d in files.items()):
        raise ValueError("A link icon in the backup isn't a picture")
    if any(n.startswith("rack-photos/") and not (d[:3] == b"\xff\xd8\xff" or d[:8] == b"\x89PNG\r\n\x1a\n") for n, d in files.items()):
        raise ValueError("A rack photo in the backup isn't a picture")
    if "ssh_key" in files and b"PRIVATE KEY" not in files["ssh_key"]:
        raise ValueError("The SSH key in the backup isn't valid")
    bundle["files"] = files
    return bundle


def restore(bundle):
    """Write the backed-up files in place (each atomically). Returns a short summary."""
    for name, data in bundle["files"].items():
        path, mode = _path_of(name)
        d = os.path.dirname(path)
        os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".restore-")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    hosts = json.loads(bundle["files"].get("hosts.json", b"[]"))
    creds = json.loads(bundle["files"].get("credentials.json", b"[]"))
    return {"vms": len(hosts), "credentials": len(creds) if isinstance(creds, list) else 0,
            "key": "ssh_key" in bundle["files"], "version": bundle.get("version"), "made": bundle.get("made")}
