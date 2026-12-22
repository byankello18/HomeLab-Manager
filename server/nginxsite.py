#!/usr/bin/env python3
"""
nginx site and HTTPS certificates for the dashboard. Runs as ROOT, from install.sh,
from selfupgrade.py (web address / HTTPS changes made on the page) and from cron
(certificate renewal).

Settings come from /etc/homelabmgr.conf:
  SERVER_NAME   names the dashboard answers on (space separated)
  LAN_CIDR      network allowed to open it
  HTTPS         y / n
  CERT_FILE, KEY_FILE   optional: use your own certificate instead of the dashboard's CA

With HTTPS=y and no CERT_FILE, the dashboard keeps a small private certificate
authority in /etc/homelabmgr/tls. Its certificate (homelabmgr-ca.crt, downloadable from the
dashboard) is what you trust on your PCs. The CA is limited (X.509 name constraints)
to the dashboard's own domain(s) and LAN, so even if its key leaked it couldn't be
used to impersonate other sites.

It also writes the Sites tab's reverse proxies (from /var/lib/homelabmgr/sites.json, which
the API keeps) into a second nginx site, homelabmgr-sites, each with its own certificate
from the same CA. The API can't write nginx's files, so this re-checks everything in
sites.json itself before using it.

  python3 nginxsite.py apply    write both sites (and certificates), test, reload nginx
  python3 nginxsite.py renew    reissue certificates that expire within 30 days
"""
import ipaddress, json, os, re, secrets, shutil, subprocess, sys, tempfile

CONF = os.environ.get("HOMELABMGR_CONF", "/etc/homelabmgr.conf")
SITE = os.environ.get("HOMELABMGR_SITE", "/etc/nginx/sites-available/homelabmgr")
ENABLED = os.environ.get("HOMELABMGR_SITE_ENABLED", "/etc/nginx/sites-enabled/homelabmgr")
PROXIES = os.environ.get("HOMELABMGR_PROXIES", "/etc/nginx/sites-available/homelabmgr-sites")
PROXIES_ENABLED = os.environ.get("HOMELABMGR_PROXIES_ENABLED", "/etc/nginx/sites-enabled/homelabmgr-sites")
SITES_FILE = os.environ.get("HOMELABMGR_SITES", "/var/lib/homelabmgr/sites.json")
TLS = os.environ.get("HOMELABMGR_TLS", "/etc/homelabmgr/tls")
WEB = os.environ.get("HOMELABMGR_WEB", "/var/www/homelabmgr")
NGINX_TEST = os.environ.get("HOMELABMGR_NGINX_TEST", "nginx -t").split()
NGINX_RELOAD = os.environ.get("HOMELABMGR_NGINX_RELOAD", "systemctl reload-or-restart nginx").split()
HOST_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,62})(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}))*$")
LEAF_DAYS = 397          # browsers reject server certificates valid for much longer
RENEW_SECONDS = 30 * 86400


# ------------------------------------------------------------------ settings file
def read_conf(path=CONF):
    conf = {}
    try:
        for line in open(path):
            m = re.match(r"^([A-Z_]+)=(.*)$", line.strip())
            if m:
                conf[m.group(1)] = m.group(2).strip().strip("'\"")
    except OSError:
        pass
    return conf


def set_conf(updates, path=CONF):
    text = open(path).read() if os.path.exists(path) else ""
    for key, value in updates.items():
        if value is None:
            text = re.sub(rf"(?m)^{key}=.*\n?", "", text)
            continue
        line = f"{key}='{value}'" if re.search(r"[\s'\"$`\\]", value) or value == "" else f"{key}={value}"
        if re.search(rf"(?m)^{key}=", text):
            text = re.sub(rf"(?m)^{key}=.*$", lambda m: line, text)
        else:
            text = text + ("" if text.endswith("\n") or not text else "\n") + line + "\n"
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def names_of(conf):
    return [n for n in (conf.get("SERVER_NAME") or "").split() if HOST_RE.match(n)]


def https_on(conf):
    return (conf.get("HTTPS") or "n")[:1].lower() == "y"


def custom_cert(conf):
    c, k = conf.get("CERT_FILE"), conf.get("KEY_FILE")
    return (c, k) if c and k else None


def my_ip():
    try:
        out = subprocess.run(["ip", "-o", "-4", "route", "get", "1.1.1.1"], capture_output=True, text=True).stdout
        m = re.search(r" src ([0-9.]+)", out)
        return m.group(1) if m else ""
    except OSError:
        return ""


# ------------------------------------------------------------------ certificates
def run(cmd, log):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        log.write(p.stdout + p.stderr)
        raise RuntimeError(f"{cmd[0]} {cmd[1]} failed")
    return p.stdout


def constraints_for(names, cidr):
    """X.509 name constraints for the CA: each name's parent domain (or the name itself
    if it has no dot), plus the LAN."""
    dns = []
    for n in names:
        d = n.split(".", 1)[1] if "." in n else n
        if d.lower() not in dns:
            dns.append(d.lower())
    parts = [f"permitted;DNS:{d}" for d in dns]
    try:
        net = ipaddress.ip_network(cidr, strict=False)
        parts.append(f"permitted;IP:{net.network_address}/{net.netmask}")
    except ValueError:
        pass
    return parts


def site_domains(conf):
    """Domains the CA can vouch for (the app's own), so the names a proxied site may use."""
    return [c.split(":", 1)[1] for c in constraints_for(names_of(conf), "") if c.startswith("permitted;DNS:")]


def name_allowed(name, domains):
    name = name.lower()
    return any(name == d or name.endswith("." + d) for d in domains)


def clean_site(x, domains, taken):
    """One entry of sites.json, checked field by field (it's written by a less trusted user),
    or raise ValueError with a message for the person."""
    if not isinstance(x, dict):
        raise ValueError("bad entry")
    name = str(x.get("name") or "").strip().lower()
    if not HOST_RE.match(name) or "." not in name or len(name) > 253:
        raise ValueError("Enter the full address, like example.home.lan")
    if not name_allowed(name, domains):
        raise ValueError(f"The address has to end in {' or '.join('.' + d for d in domains) or 'your domain'} "
                         "(that's what the app's certificate authority can vouch for)")
    if name in taken:
        raise ValueError(f"{name} is already in use")
    host = str(x.get("host") or "").strip()
    if not HOST_RE.match(host) or len(host) > 253:
        raise ValueError("Enter where to forward to: a hostname or IP address")
    try:
        port = int(x.get("port"))
    except (TypeError, ValueError):
        port = 0
    if not 1 <= port <= 65535:
        raise ValueError("The port has to be a number from 1 to 65535")
    return {"id": str(x.get("id") or "")[:32], "name": name, "host": host, "port": port,
            "https": x.get("https") is True, "enabled": x.get("enabled") is not False,
            "lan_only": x.get("lan_only") is not False}


def resolves(host):
    import socket
    try:
        socket.getaddrinfo(host, None, socket.AF_INET)
        return True
    except OSError:
        return False


def load_sites(conf):
    """The valid sites in sites.json (anything that doesn't pass clean_site is skipped)."""
    try:
        fd = os.open(SITES_FILE, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd) as f:
            data = json.loads(f.read(1 << 20))
    except (OSError, ValueError):
        return []
    domains, taken, out = site_domains(conf), set(n.lower() for n in names_of(conf)), []
    for x in data if isinstance(data, list) else []:
        try:
            site = clean_site(x, domains, taken)
        except ValueError:
            continue
        taken.add(site["name"])
        out.append(site)
    return out


def ensure_ca(names, cidr, log):
    """Create the CA if there isn't one, or a new one if the names moved outside what
    the current CA may sign for. Returns True if a new CA was made."""
    os.makedirs(TLS, mode=0o700, exist_ok=True)
    os.chmod(TLS, 0o700)
    want = constraints_for(names, cidr)
    have_file = os.path.join(TLS, "ca.constraints")
    have = open(have_file).read().split() if os.path.exists(have_file) else []
    ca_key, ca_crt = os.path.join(TLS, "ca.key"), os.path.join(TLS, "ca.crt")
    if os.path.exists(ca_key) and os.path.exists(ca_crt) and all(w in have for w in want):
        return False
    if os.path.exists(ca_crt):
        log.write("==> The new web address is outside what the current certificate authority covers,\n"
                  "    so a new one is being made. Trust the new homelabmgr-ca.crt on your PCs.\n")
        for f in ("ca.key", "ca.crt"):
            if os.path.exists(os.path.join(TLS, f)):
                os.replace(os.path.join(TLS, f), os.path.join(TLS, f + ".old"))
    host = (subprocess.run(["hostname", "-s"], capture_output=True, text=True).stdout.strip() or "dashboard")[:40]
    log.write(f"==> Creating the dashboard's certificate authority (limited to {', '.join(w.split(':', 1)[1] for w in want)})\n")
    old_umask = os.umask(0o077)
    try:
        run(["openssl", "req", "-x509", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256",
             "-nodes", "-keyout", ca_key, "-out", ca_crt, "-days", "3650", "-sha256",
             "-subj", f"/O=HomeLab Manager/CN=HomeLab Manager CA ({host})",
             "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
             "-addext", "keyUsage=critical,keyCertSign,cRLSign",
             "-addext", "subjectKeyIdentifier=hash",
             "-addext", "nameConstraints=critical," + ",".join(want)], log)
    finally:
        os.umask(old_umask)
    with open(have_file, "w") as f:
        f.write("\n".join(want) + "\n")
    return True


def issue_leaf(names, ip, log, key=None, crt=None):
    ca_key, ca_crt = os.path.join(TLS, "ca.key"), os.path.join(TLS, "ca.crt")
    key = key or os.path.join(TLS, "dashboard.key")
    crt = crt or os.path.join(TLS, "dashboard.crt")
    sans = [f"DNS:{n}" for n in names] + ([f"IP:{ip}"] if ip else [])
    log.write(f"==> Issuing the HTTPS certificate for {', '.join(s.split(':', 1)[1] for s in sans)}\n")
    work = tempfile.mkdtemp(dir=TLS)
    try:
        csr, ext = os.path.join(work, "req.csr"), os.path.join(work, "ext.cnf")
        nkey, ncrt = os.path.join(work, "new.key"), os.path.join(work, "new.crt")
        old_umask = os.umask(0o077)
        try:
            run(["openssl", "req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                 "-keyout", nkey, "-out", csr, "-subj", f"/CN={names[0]}"], log)
        finally:
            os.umask(old_umask)
        with open(ext, "w") as f:
            f.write("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\n"
                    "extendedKeyUsage=serverAuth\nsubjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n"
                    f"subjectAltName={','.join(sans)}\n")
        run(["openssl", "x509", "-req", "-in", csr, "-CA", ca_crt, "-CAkey", ca_key,
             "-set_serial", "0x" + secrets.token_hex(16), "-days", str(LEAF_DAYS), "-sha256",
             "-extfile", ext, "-out", ncrt], log)
        # nginx wants the chain: the certificate, then the CA
        with open(ncrt, "a") as f:
            f.write(open(ca_crt).read())
        os.replace(nkey, key)
        os.replace(ncrt, crt)
        os.chmod(key, 0o600)
        os.chmod(crt, 0o644)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if crt == os.path.join(TLS, "dashboard.crt"):
        with open(os.path.join(TLS, "dashboard.names"), "w") as f:
            f.write(" ".join(sans) + "\n")


def publish_ca():
    os.makedirs(WEB, exist_ok=True)
    dst = os.path.join(WEB, "homelabmgr-ca.crt")
    shutil.copyfile(os.path.join(TLS, "ca.crt"), dst + ".tmp")
    os.chmod(dst + ".tmp", 0o644)
    os.replace(dst + ".tmp", dst)


def signed_by_ca(crt):
    p = subprocess.run(["openssl", "verify", "-CAfile", os.path.join(TLS, "ca.crt"), crt], capture_output=True)
    return p.returncode == 0


def expires_soon(crt):
    p = subprocess.run(["openssl", "x509", "-checkend", str(RENEW_SECONDS), "-noout", "-in", crt],
                       capture_output=True)
    return p.returncode != 0


def ensure_certs(conf, log, force=False):
    """Returns (cert, key) paths for nginx."""
    own = custom_cert(conf)
    if own:
        for p in own:
            if not os.path.isfile(p):
                raise RuntimeError(f"{p} (from /etc/homelabmgr.conf) doesn't exist")
        log.write(f"==> Using your own certificate {own[0]}\n")
        return own
    names, ip = names_of(conf), my_ip()
    new_ca = ensure_ca(names, conf.get("LAN_CIDR", ""), log)
    crt = os.path.join(TLS, "dashboard.crt")
    want = " ".join([f"DNS:{n}" for n in names] + ([f"IP:{ip}"] if ip else []))
    have_file = os.path.join(TLS, "dashboard.names")
    have = open(have_file).read().strip() if os.path.exists(have_file) else ""
    if force or new_ca or have != want or not os.path.exists(crt) or expires_soon(crt):
        issue_leaf(names, ip, log)
    publish_ca()
    return crt, os.path.join(TLS, "dashboard.key")


# ------------------------------------------------------------------ nginx site
# Security headers for the dashboard. The page has no inline scripts, so the policy only allows its own
# files; styles keep 'unsafe-inline' (style="" attributes). The Rack view (rack.html, one page with its script
# inside) gets its own policy. nginx drops server-level add_header lines in a location that has its own, so
# each such location repeats them.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "connect-src 'self'; font-src 'self' data:; frame-src 'self'; worker-src 'self'; manifest-src 'self'; "
       "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")
RACK_CSP = CSP.replace("script-src 'self'", "script-src 'self' 'unsafe-inline'")


def _sec(csp=CSP, indent="    "):
    return "".join(f"{indent}add_header {k} \"{v}\" always;\n" for k, v in (
        ("Content-Security-Policy", csp), ("X-Content-Type-Options", "nosniff"), ("X-Frame-Options", "SAMEORIGIN"),
        ("Referrer-Policy", "same-origin"), ("Permissions-Policy", "camera=(), microphone=(), geolocation=()")))


def render(conf, cert=None):
    names, cidr = " ".join(names_of(conf)), conf.get("LAN_CIDR", "127.0.0.1/32")
    loc = lambda csp=CSP: _sec(csp, " " * 8)
    proxy = """        proxy_pass http://127.0.0.1:8088;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;"""
    body = f"""    root {WEB};
    index index.html;

    # LAN only (and Tailscale, for Settings → Remote access). Sign-in happens on the page itself;
    # the API checks it.
    allow {cidr};
    allow 100.64.0.0/10;
    allow fd7a:115c:a1e0::/48;
    deny all;

    gzip on;
    gzip_min_length 1024;
    gzip_comp_level 5;
    gzip_vary on;
    gzip_types application/json text/css application/javascript image/svg+xml application/manifest+json text/plain;

{_sec()}
    # the page always revalidates, so an upgrade shows up at once; its scripts and styles are
    # loaded with ?v=<version>, so they never change under the same address and are kept as they are
    location = /index.html {{
        add_header Cache-Control "no-cache";
{loc()}    }}
    location ~ ^/(css|js)/ {{
        add_header Cache-Control "public, max-age=31536000, immutable";
{loc()}    }}
    location = /rack.html {{
{loc(RACK_CSP)}    }}

    location = /homelabmgr-ca.crt {{ default_type application/x-x509-ca-cert; }}
    # phone and browser alerts: the service worker must always be fresh and is allowed the whole site
    location = /sw.js {{
        add_header Cache-Control "no-cache";
        add_header Service-Worker-Allowed "/";
{loc()}    }}

    location = /api/upgrade {{          # new dashboard versions are uploaded here
{proxy}
        proxy_read_timeout 120s;
        client_max_body_size 30m;
    }}

    location = /api/restore {{         # backup files are uploaded here
{proxy}
        client_max_body_size 4m;
    }}

    location = /api/brand/logo {{      # your logo is uploaded here (the app allows up to 1 MB)
{proxy}
        client_max_body_size 2m;
    }}

    location = /api/brand/icon {{      # app icons made from your logo (the app allows up to 512 KB)
{proxy}
        client_max_body_size 1m;
    }}

    location = /api/links/icon {{      # Apps tab link icons (the app allows up to 300 KB)
{proxy}
        client_max_body_size 1m;
    }}

    location = /api/rack/photo {{       # Rack tab photos are uploaded here (the app allows up to 1 MB)
{proxy}
        client_max_body_size 2m;
    }}

    location = /api/rack/save {{        # the Rack tab's layout (the app allows up to 400 KB)
{proxy}
        client_max_body_size 1m;
    }}

    location /api/ {{
{proxy}
        proxy_read_timeout 60s;
        client_max_body_size 16k;
    }}

    location ~ /\\. {{ deny all; }}   # lock and temp files
"""
    head = ("# HomeLab Manager. Written by /opt/homelabmgr/nginxsite.py from /etc/homelabmgr.conf;\n"
            "# change the address or HTTPS from the dashboard's Settings, or edit /etc/homelabmgr.conf\n"
            "# and run: sudo python3 /opt/homelabmgr/nginxsite.py apply\n")
    if not cert:
        return head + f"server {{\n    listen 80;\n    server_name {names};\n\n{body}}}\n"
    return head + f"""server {{
    listen 80;
    server_name {names};
    allow {cidr};
    allow 100.64.0.0/10;
    allow fd7a:115c:a1e0::/48;
    deny all;
    root {WEB};
    # the CA certificate stays reachable over plain HTTP, so it can be fetched before it's trusted
    location = /homelabmgr-ca.crt {{ default_type application/x-x509-ca-cert; }}
    location / {{ return 301 https://$host$request_uri; }}
}}

server {{
    listen 443 ssl;
    server_name {names};
    ssl_certificate {cert[0]};
    ssl_certificate_key {cert[1]};
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_session_cache shared:homelabmgr:1m;

{body}}}
"""


# ------------------------------------------------------------------ proxied sites
def site_cert(name, conf, log):
    """(cert, key) for a proxied site, issued by the app's CA; reissued when it's missing,
    expiring, or from an older CA (the app's address moved to another domain)."""
    ensure_ca(names_of(conf), conf.get("LAN_CIDR", ""), log)
    publish_ca()
    d = os.path.join(TLS, "sites")
    os.makedirs(d, mode=0o700, exist_ok=True)
    crt, key = os.path.join(d, name + ".crt"), os.path.join(d, name + ".key")
    if not (os.path.exists(crt) and os.path.exists(key)) or expires_soon(crt) or not signed_by_ca(crt):
        issue_leaf([name], None, log, key=key, crt=crt)
    return crt, key


def dns_servers():
    """The VM's DNS servers, for nginx's resolver (Ubuntu: systemd-resolved at 127.0.0.53)."""
    out = []
    try:
        with open("/etc/resolv.conf") as f:
            for line in f:
                p = line.split()
                if len(p) >= 2 and p[0] == "nameserver" and re.match(r"^\d+(\.\d+){3}$", p[1]):
                    out.append(p[1])
    except OSError:
        pass
    return out[:3] or ["127.0.0.53"]


def full_name(host):
    """nginx's resolver ignores the search domains in resolv.conf, so turn a short name
    ("pirate") into the full one ("pirate.example.home") that the VM itself would use."""
    if "." in host or re.match(r"^\d+(\.\d+){3}$", host) or host == "localhost":
        return host
    import socket
    try:
        with open("/etc/resolv.conf") as f:
            doms = [d for line in f if line.split()[:1] in (["search"], ["domain"]) for d in line.split()[1:]]
    except OSError:
        doms = []
    for d in doms:
        try:
            socket.getaddrinfo(f"{host}.{d}", None, socket.AF_INET)
            return f"{host}.{d}"
        except OSError:
            continue
    return host


def render_sites(conf, sites, certs):
    cidr = conf.get("LAN_CIDR", "127.0.0.1/32")
    out = ["# HomeLab Manager: the sites on its Sites tab. Written by /opt/homelabmgr/nginxsite.py;",
           "# change them on the Sites tab (edits here are overwritten).",
           "",
           "# websockets: pass the browser's Upgrade request on, keep-alive otherwise",
           "map $http_upgrade $homelabmgr_connection { default upgrade; '' close; }", "",
           "# look sites' addresses up when a request comes in, not when nginx starts: a name that",
           "# can't be found yet (DNS still starting after a reboot) must not stop nginx from starting",
           f"resolver {' '.join(dns_servers())} valid=30s ipv6=off;",
           "resolver_timeout 5s;", ""]
    for s in sites:
        if not s["enabled"]:
            continue
        crt, key = certs[s["name"]]
        lan = f"    allow {cidr};\n    allow 100.64.0.0/10;\n    allow fd7a:115c:a1e0::/48;\n    deny all;\n" if s["lan_only"] else ""
        scheme = "https" if s["https"] else "http"
        backend_tls = ("        proxy_ssl_verify off;            # its own (self-signed) certificate\n"
                       "        proxy_ssl_server_name on;\n") if s["https"] else ""
        out.append(f"""# {s["name"]} -> {scheme}://{s["host"]}:{s["port"]}
server {{
    listen 80;
    server_name {s["name"]};
{lan}    location / {{ return 301 https://$host$request_uri; }}
}}
server {{
    listen 443 ssl;
    server_name {s["name"]};
    ssl_certificate {crt};
    ssl_certificate_key {key};
    ssl_protocols TLSv1.2 TLSv1.3;
{lan}    client_max_body_size 0;               # no upload limit
    location / {{
        set $homelabmgr_up "{full_name(s["host"])}";
        proxy_pass {scheme}://$homelabmgr_up:{s["port"]};
{backend_tls}        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection $homelabmgr_connection;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;                 # stream (video, logs) as it comes
        proxy_read_timeout 1h;
        proxy_send_timeout 1h;
    }}
}}
""")
    return "\n".join(out)


def apply(conf=None, log=sys.stdout, force_cert=False):
    """Write the site from the settings, test it and reload nginx. On failure the old
    site is put back. Returns True on success."""
    conf = conf or read_conf()
    if not names_of(conf):
        log.write("!! No valid SERVER_NAME in /etc/homelabmgr.conf\n")
        return False
    cert = None
    if https_on(conf):
        try:
            cert = ensure_certs(conf, log, force=force_cert)
        except (RuntimeError, OSError) as e:
            log.write(f"!! Couldn't set up the HTTPS certificate: {e}\n")
            return False
    sites, certs = load_sites(conf), {}
    for s in sites:
        if s["enabled"] and not re.match(r"^\d+(\.\d+){3}$", s["host"]) and not resolves(s["host"]):
            log.write(f"!! {s['name']}: {s['host']} doesn't resolve, so the site is left off for now\n")
            s["enabled"] = False
    try:
        for s in sites:
            if s["enabled"]:
                certs[s["name"]] = site_cert(s["name"], conf, log)
    except (RuntimeError, OSError) as e:
        log.write(f"!! Couldn't set up a site's HTTPS certificate: {e}\n")
        return False
    files = {SITE: render(conf, cert), PROXIES: render_sites(conf, sites, certs)}
    old = {path: (open(path).read() if os.path.exists(path) else None) for path in files}
    for path, text in files.items():
        with open(path + ".tmp", "w") as f:
            f.write(text)
        os.replace(path + ".tmp", path)
    for path, link in ((SITE, ENABLED), (PROXIES, PROXIES_ENABLED)):
        if not os.path.lexists(link):
            os.symlink(path, link)
    p = subprocess.run(NGINX_TEST, capture_output=True, text=True)
    if p.returncode != 0:
        log.write(p.stdout + p.stderr + "!! nginx rejected the change; the previous setup was put back\n")
        for path, text in old.items():
            if text is None:
                os.remove(path)
                if path == PROXIES and os.path.islink(PROXIES_ENABLED):
                    os.remove(PROXIES_ENABLED)
            else:
                with open(path, "w") as f:
                    f.write(text)
        return False
    p = subprocess.run(NGINX_RELOAD, capture_output=True, text=True)
    log.write(p.stdout + p.stderr)
    on = [s["name"] for s in sites if s["enabled"]]
    log.write("==> nginx reloaded (" + ("HTTPS" if cert else "HTTP") + f" on {' '.join(names_of(conf))}"
              + (f"; sites: {', '.join(on)}" if on else "") + ")\n")
    return True


def renew(log=sys.stdout):
    """Daily (cron): reissue whichever certificates expire within 30 days."""
    conf = read_conf()
    crt = os.path.join(TLS, "dashboard.crt")
    app_due = https_on(conf) and not custom_cert(conf) and (not os.path.exists(crt) or expires_soon(crt))
    def due(s):
        crt = os.path.join(TLS, "sites", s["name"] + ".crt")
        if not os.path.exists(crt):      # never issued: only once its destination resolves
            return re.match(r"^\d+(\.\d+){3}$", s["host"]) is not None or resolves(s["host"])
        return expires_soon(crt)
    sites_due = any(s["enabled"] and due(s) for s in load_sites(conf))
    return apply(conf, log, force_cert=app_due) if app_due or sites_due else True


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "apply":
        sys.exit(0 if apply() else 1)
    if cmd == "renew":
        sys.exit(0 if renew() else 1)
    print(__doc__.strip())
    sys.exit(2)
