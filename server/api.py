#!/usr/bin/env python3
"""
homelabmgr API — runs on the nginx VM as the 'homelabmgr' user, listening on
127.0.0.1 only. nginx proxies /api/ to it (LAN only).
Standard library only.

Sign-in: POST /api/login {username, password} sets an HttpOnly session
cookie; everything else below needs it (401 otherwise).

  POST /api/login          {username, password}
  POST /api/logout
  GET  /api/me                         {user, version}, or {user: null} when signed out
  GET  /api/status                     the Servers tab's data (status.json; 304 if unchanged)
  GET  /api/setup-link                 short-lived link to the setup script
  GET  /api/version                    {version} (no sign-in needed)
  GET  /api/upgrade                    version, changelog, web-upgrade status + log
  POST /api/upgrade                    body: a homelab-manager-x.y.z.tar.gz,
                                       header X-Confirm-Password (URL-encoded)
  GET  /api/autobackup                 automatic backups: settings (no secrets), last and next run
  POST /api/autobackup/save | /test | /run   settings; try the share; back up now
  GET  /api/releases                   new versions on GitHub, and where they come from
  POST /api/releases/settings {check, rc}   POST /api/releases/check
  POST /api/releases/install {version}  a newer release: download, check its signature, install
  GET  /api/jobs                       recent jobs
  GET  /api/jobs/<id>?offset=N         job info + log from byte offset N
  GET  /api/setup.sh?token=...         setup script (for VMs without password SSH)
  POST /api/hosts          {host, port, username, password, sudo_password, skip_setup}
                                       add a VM: logs in once with your credentials,
                                       installs the agent, then forgets them
  POST /api/hosts/remove   {host}
  POST /api/hosts/rename   {host, name}
  POST /api/hosts/setup    {host, credential_id | username, password, ...}   re-run setup on a VM
  POST /api/action         {host, action: upgrade|upgrade-reboot|refresh|reboot}
  POST /api/docker         {host, action: update|restart, containers: [names]}
  POST /api/recheck        {host?}     recheck one host (or all)
  POST /api/apply-defaults {host, only?}   set the default timezone / NTP / DNS on a Linux VM
  GET  /api/settings                   VM defaults, timezones, the app's web addresses and HTTPS
  POST /api/settings       {timezone, ntp_servers, dns_primary, dns_secondary}
  GET  /api/credentials                saved logins (never the passwords)
  POST /api/credentials    {name, username, password, sudo_password, os, domain}
  POST /api/credentials/delete {id}
  GET  /api/history                    the last 24 hours for the graphs (vCenter, Proxmox and the VMs' own samples)
  POST /api/backup         {passphrase}   an encrypted backup file
  POST /api/restore        (the file as the body, passphrase in a header)
  POST /api/server-name    {names}     the app's web addresses (applied to nginx as root)
  POST /api/https          {on}        turn HTTPS on or off for the app
  GET  /api/vsphere                    the vCenter link (never the password)
  POST /api/vsphere/config|test {url, username, password?, verify, snapshot_days, ca_pem?}
  POST /api/vsphere/remove   POST /api/vsphere/recheck
  POST /api/vsphere/hide   {id, hidden}   hide a vCenter-only VM (or show it)
  GET  /api/vsphere/power?id=   {blocked: {action: why}, now: {power, tools, name}}: for the Power dialog
  GET  /api/vsphere/snapshot?id=  {busy, error}: a snapshot task running on this VM, or the last one that failed
  POST /api/vsphere/snapshot {id, action: take, name, note} | {id, action: delete, snapshot}
  POST /api/vsphere/power  {id, action}   action: on | restart | shutdown (guest OS) | reset | off
  GET  /api/ups  /api/ups/config       the UPS now (with 24 hours and its power events) / its settings
  POST /api/ups/config|test {host, name, label, username, password?}
  POST /api/ups/outlet     {n, name}   name an outlet ("" goes back to the UPS's own name)
  POST /api/ups/remove
  GET  /api/brand                      the app's name and logo (no sign-in needed: the sign-in page shows them)
  GET  /api/brand/logo                 the uploaded logo
  POST /api/brand          {name?, reset_logo?}
  POST /api/brand/logo     (the picture as the body)  PNG, JPEG, GIF or WebP, up to 1 MB
  GET  /api/manifest                   the web app manifest (no sign-in: browsers fetch it without the cookie)
  GET  /api/brand/icon?s=192|512|m512  the app icons made from the logo
  POST /api/brand/icon?s=&from=        (a PNG as the body) the page makes them from the logo and sends them here
  GET  /api/users                      accounts (who you are, and whether you're a super admin)
  POST /api/users/password {username?, password, current?}  change yours (with current), or reset someone's (super)
  POST /api/users/create   {username, password, super}      super admins only
  POST /api/users/delete   {username}                       super admins only
  POST /api/users/super    {username, super}                super admins only
  GET  /api/sites                      Sites tab: the reverse proxies, whether each destination answers,
                                       and how the last change to nginx went
  POST /api/sites/detect   {host, port}  is something there, and does it speak HTTPS?
  POST /api/sites/save     {site}      add (no id) or change a site, then apply it to nginx
  POST /api/sites/enable   {id, enabled}
  POST /api/sites/delete   {id}
  POST /api/sites/apply                apply what's saved again (after a failed or skipped apply)
  GET  /api/dns                        DNS tab: zones, subnets (with UniFi's), records, UniFi's devices
  GET  /api/dns/sync?fresh=1           differences between the list and each linked DNS server
  GET  /api/dns/history                changes to the list, newest first
  GET  /api/dns/integrations           the DC and UniFi links (never the API key)
  POST /api/dns/records/save {record}  add (no id) or change a record; copied to the linked servers
  POST /api/dns/records/delete {id}
  POST /api/dns/records/clear {confirm: true}   empty the list (the DNS servers aren't touched)
  POST /api/dns/zones      {zones}     the domains the tab manages
  POST /api/dns/subnets/save {subnet, old_cidr?}   POST /api/dns/subnets/delete {cidr}
  POST /api/dns/subnets/hide {cidr, hidden}         hide a network from the DNS tab's tabs (or show it)
  POST /api/dns/resolve    {which: dc|unifi, action: push|adopt|remove|drop, fqdn}
  POST /api/dns/resolve-all {which, action: push|adopt}   runs in the background (202)
  GET  /api/dns/job                    how that's going: {running, text, done, total, count, error}
  POST /api/dns/reserve    {reservation: {ip, name, note}, old_ip?}   hold an address without DNS (bookkeeping)
  POST /api/dns/release    {ip}
  POST /api/dns/undo       {id}        a history entry
  POST /api/dns/ping       {ips}
  POST /api/dns/integrations/dc    {host}   ("" unlinks)
  POST /api/dns/integrations/unifi {url, api_key?, site, verify} or {remove: true}
  POST /api/dns/integrations/test  {which, url?, api_key?, site?, verify?, host?}
  GET  /api/links                      Apps tab: layout, options, groups and links
  GET  /api/links/web                  website monitoring: {links: {id: {up, code, error, ms, checked, hist}}}
  GET  /api/links/status               {id: answering?} for each link
  GET  /api/links/icon?id=             a link's uploaded icon
  POST /api/links/save     {link}      add (no id) or change a link (remove_icon: true drops its picture)
  POST /api/links/delete   {id}
  POST /api/links/arrange  {order: [{id, group}]}   after a drag
  POST /api/links/options  {layout?, status?, new_tab?}
  POST /api/links/group-save   {group: {id?, name}}
  POST /api/links/group-delete {id}    its links move to Other
  POST /api/links/group-order  {ids}
  POST /api/links/icon?id= (the picture as the body)  shrunk by the page first, up to 300 KB
  GET  /api/truenas  /api/truenas/config          the servers now / their settings (never the API keys)
  GET  /api/bmc  /api/bmc/config                  server BMCs (IPMI, iDRAC) now / their settings (never the passwords)
  POST /api/bmc/save|test|remove|recheck|power    super admins: settings, and the power buttons {id, action}
  GET  /api/proxmox  /api/proxmox/config          Proxmox nodes, guests, storage now / its connections (never the secrets)
  POST /api/proxmox/save|test|remove|options|discover   super admins: connections (discover: the other nodes' addresses), the old-snapshot age; recheck: everyone
  POST /api/proxmox/power {id, vmid, action}  /api/proxmox/snapshot {id, vmid, action: take|delete|rollback, name, note, ram}
  GET  /api/mail/config  /api/mail/preview?mode=    email settings (never the password) / this week's summary as it would send
  POST /api/mail/save|remove|test|weekly|send-now   super admins: the mail server, a test email, the weekly summary's settings
  GET  /api/plex[?fresh=1]  /api/plex/config  /api/plex/thumb?p=&w=   what's playing / settings (never the token) / a poster
  POST /api/plex/signin|signin-check|save|remove|test   super admins: sign in with Plex, the address and VM
  POST /api/truenas/save|test {id?, label, host, username, api_key, verify}
  POST /api/truenas/remove {id}   POST /api/truenas/recheck
  GET  /api/veeam/config      the Veeam VM, with the Windows VMs to pick from
  POST /api/veeam/config {host}   ("" unlinks it)
  POST /api/veeam/remove      forget the Veeam settings and history
  GET  /api/monitoring         open problems, alert rules, connected devices, and the shutdown plan in short
  GET  /api/monitoring/badge   {n, bad, plan_active}: just the Monitoring tab's badge
  GET  /api/alerts/history     every alert sent (90 days)       GET /api/push/key   this app's Web Push key
  POST /api/alerts/rules       {rules: {cat: off|serious|all}, wait_min, remind_h, resolved, quiet: {on, from, to, red}}
  POST /api/alerts/devices/add {sub, name, agent}    /rename {id, name}    /remove {id | endpoint}    /test {id?}
  GET  /api/plan               the shutdown plan, its run (and dry run), its last checks    GET /api/plan/options  VMs and hosts
  POST /api/plan/save {plan}   POST /api/plan/checks   POST /api/plan/dry   POST /api/plan/stop
  POST /api/plan/step {id (a stage's), dry}   one stage now: a dry run, or for real
  GET  /api/tailscale          Tailscale on this VM (and the root service's install, if one's running)
  POST /api/tailscale/install  POST /api/tailscale/connect {hostname, advertise, route}  /routes  /disconnect  /logout
  GET|POST /api/schedule       how often things are checked {vms, vcenter, truenas (minutes), ups (seconds)}
"""
import json, os, re, secrets, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import autobackup
import auth
import base64
import brand
import collect
import dns
import history
import links
import nginxsite
import sites
import vsphere
import vmpower
import vmsnap
import truenas
import bmc
import proxmox
import mailer
import plex
import weekly
import veeam
import monitor
import wintasks
import powerplan
import releases
import schedule
import webmon
import webpush
import ups
import rack
import store
from api_admin import AdminRoutes, BMCRoutes, MailRoutes, PlexRoutes, ProxmoxRoutes
from api_areas import AreaRoutes
from api_addvm import build_setup_script, start_add_host
from api_info import BIND, CONF_FILE, COOKIE, PORT, SETUP_TOKEN_TTL, _stamp, changelog_for, current_version, runs_in, https_info, login_limit, request_ctx, server_names, sessions, setup_tokens, site_aliases_soon, sites_pending, sites_state, tailscale_state, upgrade_state, web_upgrade_enabled
from api_jobs import APT_ACTIONS, CONTAINER_RE, Conflict, DOCKER_ACTIONS, JOB_DIR, JOB_ID_RE, _after_power, apply_steps, collect_all_running, hosts_lock, jobs, lock, public, recheck, run_collect_all, start_remote_job


# ---------- apt / docker jobs ----------


# ---------- adding a VM ----------


# ---------- HTTP ----------

class Handler(AdminRoutes, BMCRoutes, MailRoutes, PlexRoutes, ProxmoxRoutes, AreaRoutes, BaseHTTPRequestHandler):
    server_version = "homelabmgr"

    def log_message(self, fmt, *args):
        pass

    def send(self, code, obj=None, text=None, ctype="application/json", headers=(), cache="no-store", raw=None):
        body = b"" if code == 304 else raw if raw is not None else text.encode() if text is not None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    # ---- sign-in helpers
    def token(self):
        c = SimpleCookie()
        try:
            c.load(self.headers.get("Cookie") or "")
        except Exception:
            return None
        return c[COOKIE].value if COOKIE in c else None

    def user(self):
        return sessions.user(self.token())

    def client_ip(self):
        # nginx sets X-Real-IP; the API only listens on 127.0.0.1, so it can be trusted
        return self.headers.get("X-Real-IP") or self.client_address[0]

    def cookie(self, value, max_age):
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
        return ("Set-Cookie", f"{COOKIE}={value}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Strict{secure}")

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/setup.sh":
            tok = (parse_qs(u.query).get("token") or [""])[0]
            if setup_tokens.get(tok, 0) < time.time():
                return self.send(403, text="This setup link has expired. Get a new one from the Add VM dialog.\n",
                                 ctype="text/plain; charset=utf-8")
            try:
                return self.send(200, text=build_setup_script(), ctype="text/x-shellscript; charset=utf-8")
            except OSError as e:
                return self.send(500, {"error": f"can't build setup script: {e}"})
        if u.path == "/api/version":
            return self.send(200, {"version": current_version()})
        # the name and logo are public: the sign-in page shows them
        if u.path == "/api/brand":
            return self.send(200, brand.get())
        if u.path == "/api/manifest":
            return self.send(200, brand.manifest(), ctype="application/manifest+json", cache="no-cache")
        if u.path == "/api/brand/icon":
            got = brand.app_icon((parse_qs(u.query).get("s") or [""])[0])
            if not got:
                return self.send(404, {"error": "no icon"})
            return self.send(200, raw=got, ctype="image/png", cache="public, max-age=31536000, immutable")
        if u.path == "/api/brand/logo":
            got = brand.logo()
            if not got:
                return self.send(404, {"error": "no custom logo"})
            return self.send(200, raw=got[0], ctype=got[1], cache="public, max-age=31536000, immutable")
        user = self.user()
        if u.path == "/api/me":
            # 200 either way, so the page's sign-in check doesn't log an error in the browser
            return self.send(200, {"user": user, "version": current_version()} if user else {"user": None})
        if not user:
            return self.send(401, {"error": "sign in"})
        if u.path == "/api/status":
            # The page asks every minute; usually nothing changed, so answer 304 when it already has it
            try:
                with open(collect.OUT_FILE, "rb") as f:
                    st = os.fstat(f.fileno())
                    etag = f'"{st.st_mtime_ns:x}-{st.st_size:x}"'
                    if (self.headers.get("If-None-Match") or "").replace("W/", "") == etag:
                        return self.send(304, headers=(("ETag", etag),), cache="no-cache")
                    return self.send(200, raw=f.read(), headers=(("ETag", etag),), cache="no-cache")
            except OSError:
                return self.send(200, {"generated": 0, "hosts": []})
        if u.path == "/api/settings":
            return self.send(200, {**store.get_settings(), "timezones": store.timezones(),
                                   "server_names": server_names(), "web_admin": web_upgrade_enabled(),
                                   "https": https_info()})
        if u.path == "/api/credentials":
            return self.send(200, {"credentials": store.list_credentials()})
        if u.path == "/api/users":
            return self.send(200, {"me": user, "super": auth.is_super(user), "min_password": auth.MIN_PASSWORD,
                                   "users": [dict(x, me=x["name"] == user) for x in auth.list_users()]})
        if u.path == "/api/sites":
            conf = nginxsite.read_conf(CONF_FILE)
            lst, vm = sites.load(), sites.this_vm()
            with ThreadPoolExecutor(max_workers=2) as ex:      # both wait on the network: at the same time
                up = ex.submit(sites.reachable, lst)
                dns_ok = ex.submit(sites.dns_check, lst, server_names(), vm["ip"])
                up, dns_ok = up.result(), dns_ok.result()
            aliases = dns.site_aliases()
            return self.send(200, {"sites": [dict(x, up=up.get(x.get("id")), dns_ok=dns_ok.get(x.get("id")),
                                                  alias=aliases.get(x.get("id"))) for x in lst],
                                   "app": {"names": server_names(), "https": https_info()["on"]},
                                   "domains": nginxsite.site_domains(conf), "vm": vm,
                                   "apply": sites_state(), "pending": sites_pending(), "can_change": web_upgrade_enabled()})
        if u.path == "/api/dns":
            return self.send(200, dns.state())
        if u.path == "/api/dns/sync":
            return self.send(200, dns.sync_state(fresh=bool(parse_qs(u.query).get("fresh"))))
        if u.path == "/api/dns/job":
            return self.send(200, dict(dns.job))
        if u.path == "/api/dns/history":
            return self.send(200, {"history": dns.history()})
        if u.path == "/api/dns/integrations":
            return self.send(200, dns.public_links())
        if u.path == "/api/links":
            return self.send(200, links.get())
        if u.path == "/api/links/web":
            return self.send(200, {"links": webmon.state()})
        if u.path == "/api/links/status":
            return self.send(200, links.status())
        if u.path == "/api/links/icon":
            got = links.icon((parse_qs(u.query).get("id") or [""])[0])
            if not got:
                return self.send(404, {"error": "no icon"})
            return self.send(200, raw=got[0], ctype=got[1], cache="private, max-age=31536000, immutable")
        if u.path == "/api/vsphere":
            return self.send(200, vsphere.public_conf())
        if u.path == "/api/vsphere/snapshot":
            vid = (parse_qs(u.query).get("id") or [""])[0]
            if not re.match(r"^vm-\d+$", vid):
                return self.send(400, {"error": "bad request"})
            return self.send(200, vmsnap.state(vid))
        if u.path == "/api/vsphere/power":
            vid = (parse_qs(u.query).get("id") or [""])[0]
            if not re.match(r"^vm-\d+$", vid):
                return self.send(400, {"error": "bad request"})
            out = {"blocked": {a: w for a in vmpower.ACTIONS if (w := vmpower.blocked(vid, a))}}
            try:
                out["now"] = vmpower.state(vid)         # as vCenter has it now (the page's copy can be minutes old)
            except (ValueError, vsphere.VCenterError) as e:
                out["now_error"] = str(e)
            return self.send(200, out)
        if u.path == "/api/truenas":
            return self.send(200, truenas.state())
        if u.path == "/api/bmc":
            return self.send(200, dict(bmc.state(), can_power=auth.is_super(self.user())))
        if u.path == "/api/bmc/config":
            return self.send(200, bmc.public_conf())
        if u.path == "/api/proxmox":
            return self.send(200, proxmox.state())
        if u.path == "/api/proxmox/config":
            return self.send(200, proxmox.public_conf())
        if u.path == "/api/mail/config":
            return self.send(200, mailer.public())
        if u.path == "/api/mail/preview":
            q = parse_qs(u.query)
            mode = (q.get("mode") or ["auto"])[0]
            icon = brand.app_icon("192")
            subject, doc, _ = mailer.render(weekly.summary(), mode if mode in ("auto", "light", "dark") else "auto", brand.theme(),
                                            brand.get().get("name") or "HomeLab Manager",
                                            logo="data:image/png;base64," + base64.b64encode(icon).decode() if icon else None)
            return self.send(200, {"subject": subject, "html": doc})
        if u.path == "/api/plex":
            return self.send(200, plex.state(fresh=(parse_qs(u.query).get("fresh") or [""])[0] == "1"))
        if u.path == "/api/plex/config":
            return self.send(200, plex.public())
        if u.path == "/api/plex/thumb":
            q = parse_qs(u.query)
            try:
                w = int((q.get("w") or ["160"])[0])
            except ValueError:
                w = 160
            got = plex.thumb((q.get("p") or [""])[0], w)
            if not got:
                return self.send(404, {"error": "no poster"})
            return self.send(200, raw=got[0], ctype=got[1], cache="private, max-age=86400")
        if u.path == "/api/veeam/config":
            return self.send(200, veeam.public_conf())
        if u.path == "/api/monitoring":
            st = monitor.state()
            pl = powerplan.load_conf()
            run = powerplan.load_run()
            st["plan"] = {"armed": pl.get("armed"), "stages": [{"name": x["name"], "pct": x["pct"], "on_batt": bool(x.get("on_batt")),
                                                                "n": len(x["members"])} for x in pl["stages"]],
                          "active": bool(run.get("active")), "run": run if run.get("active") else None,
                          "last": powerplan.last_run()}
            return self.send(200, st)
        if u.path == "/api/monitoring/badge":
            return self.send(200, dict(monitor.badge(), plan_active=powerplan.running()))
        if u.path == "/api/alerts/history":
            return self.send(200, {"history": monitor.history()})
        if u.path == "/api/push/key":
            if not webpush.available():
                return self.send(503, {"error": "python3-cryptography isn't installed on the dashboard's VM (run the installer again)"})
            return self.send(200, {"key": webpush.public_key()})
        if u.path == "/api/plan":
            return self.send(200, powerplan.state())
        if u.path == "/api/plan/options":
            try:
                return self.send(200, powerplan.options())
            except vsphere.VCenterError as e:
                return self.send(400, {"error": str(e)})
        if u.path == "/api/tailscale":
            return self.send(200, tailscale_state())
        if u.path == "/api/schedule":
            return self.send(200, schedule.public())
        if u.path == "/api/truenas/config":
            return self.send(200, truenas.public_conf())
        if u.path == "/api/ups":
            return self.send(200, ups.state())
        if u.path == "/api/rack":
            return self.send(200, rack.get())
        if u.path == "/api/rack/live":
            return self.send(200, rack.live())
        if u.path == "/api/rack/photo":
            got = rack.photo((parse_qs(u.query).get("id") or [""])[0])
            if not got:
                return self.send(404, {"error": "no photo"})
            return self.send(200, raw=got[0], ctype=got[1], cache="private, max-age=31536000, immutable")
        if u.path == "/api/ups/config":
            return self.send(200, ups.public_conf())
        if u.path == "/api/history":
            # new points come every 5 minutes, so the start is kept to a 5-minute step: until something
            # changes, the answer is the same and a page that has it gets a 304
            now = int(time.time())
            since = -(-(now - 86400) // history.STEP) * history.STEP
            vc_on = bool(vsphere.load_conf().get("url"))
            # vCenter's and Proxmox's history are in the same database, so its time stamp covers them all
            etag = '"h%x-%s-%s-%d"' % (since, _stamp(history.DB), "v" if vc_on else "-", history.STEP)
            if (self.headers.get("If-None-Match") or "").replace("W/", "") == etag:
                return self.send(304, headers=(("ETag", etag),), cache="no-cache")
            vc = vsphere.load_history(since) if vc_on else {}
            vcs = vc.get("series") or {}
            return self.send(200, {"now": now, "since": since, "step": history.STEP,
                                   "vc": vcs, "vc_fetched": vc.get("fetched"), "os": history.series(since),
                                   "pve": proxmox.history(since) if proxmox.load_conf() else {}},
                             headers=(("ETag", etag),), cache="no-cache")
        if u.path == "/api/autobackup":
            return self.send(200, autobackup.state())
        if u.path == "/api/releases":
            return self.send(200, releases.state(current_version()))
        if u.path == "/api/upgrade":
            st, log = upgrade_state()
            v = current_version()
            return self.send(200, {"version": v, "enabled": web_upgrade_enabled(), "status": st,
                                   "log": log, "changelog": changelog_for(v), "runs_in": runs_in()})
        if u.path == "/api/setup-link":
            now = time.time()
            for t in [t for t, exp in setup_tokens.items() if exp < now]:
                setup_tokens.pop(t, None)
            tok = secrets.token_urlsafe(24)
            setup_tokens[tok] = now + SETUP_TOKEN_TTL
            return self.send(200, {"path": f"api/setup.sh?token={tok}", "expires_in": SETUP_TOKEN_TTL})
        if u.path == "/api/jobs":
            with lock:
                lst = sorted((public(j) for j in jobs.values()), key=lambda j: j["started"], reverse=True)
            return self.send(200, {"jobs": lst[:50], "collecting": collect_all_running.is_set()})
        m = re.fullmatch(r"/api/jobs/([^/]+)", u.path)
        if m and JOB_ID_RE.match(m.group(1)):
            jid = m.group(1)
            path = os.path.join(JOB_DIR, jid + ".log")
            if not os.path.exists(path):
                return self.send(404, {"error": "no such job"})
            with lock:
                info = public(jobs[jid]) if jid in jobs else None
            try:
                offset = max(0, int((parse_qs(u.query).get("offset") or ["0"])[0]))
            except ValueError:
                offset = 0
            with open(path, "rb") as f:
                f.seek(offset)
                chunk = f.read(256 * 1024)
            return self.send(200, {"job": info, "offset": offset + len(chunk),
                                   "text": chunk.decode("utf-8", "replace")})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        # CSRF guard: a cross-site page can't add this header without a CORS
        # preflight, which this server never approves.
        if self.headers.get("X-Homelabmgr") != "1":
            return self.send(403, {"error": "missing X-Homelabmgr header"})
        # every handler reads Content-Length bytes: a missing, negative or odd one would mean "read until closed"
        cl = self.headers.get("Content-Length")
        if cl is not None and not cl.isdigit() or self.headers.get("Transfer-Encoding"):
            return self.send(400, {"error": "bad request"})
        if urlparse(self.path).path == "/api/upgrade":
            return self.upload_upgrade()
        if urlparse(self.path).path == "/api/brand/logo":
            return self.upload_logo()
        if urlparse(self.path).path == "/api/links/icon":
            return self.upload_link_icon()
        if urlparse(self.path).path == "/api/rack/photo":
            return self.upload_rack_photo()
        if urlparse(self.path).path == "/api/brand/icon":
            return self.upload_app_icon()
        if urlparse(self.path).path == "/api/backup":
            return self.make_backup()
        if urlparse(self.path).path == "/api/restore":
            return self.restore_backup()
        if urlparse(self.path).path == "/api/server-name":
            return self.change_server_name()
        if urlparse(self.path).path == "/api/https":
            return self.change_https()
        if urlparse(self.path).path == "/api/releases/install":
            return self.install_release()
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n > (rack.MAX_LAYOUT if urlparse(self.path).path == "/api/rack/save" else 64000):     # a rack layout can be bigger
                raise ValueError
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self.send(400, {"error": "bad request"})

        path = urlparse(self.path).path
        if path == "/api/login":
            ip = self.client_ip()
            if login_limit.blocked(ip):
                return self.send(429, {"error": "Too many failed sign-ins. Try again in a few minutes."})
            username, password = body.get("username"), body.get("password")
            if (isinstance(username, str) and isinstance(password, str)
                    and auth.check_password(username.strip(), password)):
                login_limit.clear(ip)
                auth.note_login(username.strip())
                tok = sessions.create(username.strip())
                return self.send(200, {"user": username.strip()},
                                 headers=[self.cookie(tok, auth.SESSION_TTL)])
            login_limit.fail(ip)
            return self.send(401, {"error": "Wrong username or password"})
        if path == "/api/logout":
            sessions.delete(self.token())
            return self.send(200, {"ok": True}, headers=[self.cookie("", 0)])
        request_ctx.user = self.user()
        if not request_ctx.user:
            return self.send(401, {"error": "sign in"})
        # what hands out every secret, or opens the network to the outside: super admins only
        if (path.startswith(("/api/tailscale/", "/api/autobackup/")) or path in ("/api/credentials", "/api/credentials/delete")) \
                and not auth.is_super(request_ctx.user):
            return self.send(403, {"error": "Only a super admin can do this."})
        if path.startswith("/api/users/"):
            return self.users_post(path, body)
        if path == "/api/brand":
            try:
                if "name" in body:
                    brand.set_name(body["name"])
                if "theme" in body:
                    brand.set_theme(body["theme"])
                if "hidden_tabs" in body:
                    brand.set_hidden_tabs(body["hidden_tabs"])
                if body.get("reset_logo"):
                    brand.reset_logo()
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            return self.send(200, brand.get())
        if path.startswith("/api/sites/"):
            return self.sites_post(path, body)
        if path.startswith("/api/links/"):
            return self.links_post(path, body)
        if path.startswith("/api/dns/"):
            return self.dns_post(path, body)
        if path == "/api/rack/save":
            if not self.user():
                return self.send(401, {"error": "sign in"})
            try:
                return self.send(200, rack.save(body, self.user()))
            except ValueError as e:
                return self.send(400, {"error": str(e)})

        names = collect.host_names()
        host = body.get("host")
        if isinstance(host, str):
            host = host.strip().lower()
        try:
            if path == "/api/hosts":
                return self.add_host(body, host, names)
            if path == "/api/settings":
                try:
                    return self.send(200, store.save_settings(body))
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
            if path == "/api/credentials":
                try:
                    cid = store.add_credential(body.get("name"), (body.get("username") or "").strip(),
                                               body.get("password") or "", body.get("sudo_password") or "",
                                               body.get("os") or "linux", body.get("domain") or "")
                    return self.send(201, {"id": cid, "credentials": store.list_credentials()})
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
            if path in ("/api/vsphere/config", "/api/vsphere/test"):
                old = vsphere.load_conf()
                try:
                    conf = dict(old)
                    conf["url"] = vsphere.normalize_url(body.get("url"))
                    conf["username"] = str(body.get("username") or "").strip()
                    if not conf["username"] or len(conf["username"]) > 200:
                        raise ValueError("Enter the vCenter username, like homelabmgr@vsphere.local")
                    if body.get("password"):
                        conf["password"] = str(body["password"])
                    elif conf.get("url") != old.get("url") or conf["username"] != old.get("username") or not old.get("password"):
                        raise ValueError("Enter the password")
                    conf["verify"] = body.get("verify") is not False
                    if "ca_pem" in body:
                        pem = str(body.get("ca_pem") or "").strip()
                        if pem and "-----BEGIN CERTIFICATE-----" not in pem:
                            raise ValueError("The CA certificate should be PEM text starting with -----BEGIN CERTIFICATE-----")
                        conf["ca_pem"] = pem
                    days = int(body.get("snapshot_days") or conf.get("snapshot_days") or 7)
                    if not 1 <= days <= 365:
                        raise ValueError("Snapshot age should be 1 to 365 days")
                    conf["snapshot_days"] = days
                    conf.setdefault("hidden", [])
                except (ValueError, TypeError) as e:
                    return self.send(400, {"error": str(e) or "bad request"})
                try:
                    summary = vsphere.test(conf)
                except vsphere.VCenterError as e:
                    return self.send(400, {"error": str(e)})
                except Exception as e:
                    return self.send(400, {"error": f"{type(e).__name__}: {e}"})
                if path == "/api/vsphere/test":
                    return self.send(200, summary)
                vsphere.save_conf(conf)
                powerplan.forget_checks()
                threading.Thread(target=collect.collect_vsphere, daemon=True).start()
                return self.send(200, dict(summary, config=vsphere.public_conf(conf)))
            if path in ("/api/truenas/save", "/api/truenas/test"):
                try:
                    if path == "/api/truenas/test":
                        old = next((x for x in truenas.load_conf() if x["id"] == str(body.get("id") or "")), {})
                        srv = truenas.clean(body, old)
                        r = truenas.test(srv)
                        if srv.get("shutdown_key"):
                            r["shutdown_ok"], r["shutdown"] = truenas.can_shutdown(srv)
                        return self.send(200, r)
                    srv, r = truenas.save_server(body)
                    return self.send(200, dict(r, server=truenas.public(srv)))
                except (ValueError, truenas.TrueNASError) as e:
                    return self.send(400, {"error": str(e)})
                except Exception as e:
                    return self.send(400, {"error": f"{type(e).__name__}: {e}"})
            if path == "/api/truenas/remove":
                try:
                    truenas.remove(str(body.get("id") or ""))
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                return self.send(200, truenas.public_conf())
            if path.startswith("/api/bmc/"):
                return self.bmc_post(path, body)
            if path.startswith("/api/proxmox/"):
                return self.proxmox_post(path, body)
            if path.startswith("/api/mail/"):
                return self.mail_post(path, body)
            if path.startswith("/api/plex/"):
                return self.plex_post(path, body)
            if path == "/api/truenas/recheck":
                truenas.poll_once()
                return self.send(200, truenas.state())
            if path == "/api/veeam/config":
                try:
                    veeam.save_conf(body)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                collect.prune_status()          # the Servers tab follows the new VM right away
                return self.send(200, veeam.public_conf())
            if path == "/api/veeam/remove":
                veeam.remove()
                collect.prune_status()
                return self.send(200, veeam.public_conf())
            if path in ("/api/autobackup/save", "/api/autobackup/test", "/api/autobackup/run"):
                try:
                    if path == "/api/autobackup/save":
                        autobackup.save_conf(body)
                        monitor.wake()
                    elif path == "/api/autobackup/test":
                        return self.send(200, autobackup.test(body))
                    else:
                        if autobackup.state()["running"]:
                            return self.send(409, {"error": "A backup is already running."})
                        threading.Thread(target=lambda: (autobackup.run("hand"), monitor.wake()), daemon=True).start()
                        time.sleep(0.3)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                except autobackup.ShareError as e:
                    return self.send(502, {"error": str(e)})
                return self.send(200, autobackup.state())
            if path == "/api/releases/settings":
                try:
                    releases.save_conf(body)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                releases.check_now()
                return self.send(200, releases.state(current_version()))
            if path == "/api/releases/check":
                releases.check_now()
                return self.send(200, releases.state(current_version()))
            if path == "/api/schedule":
                try:
                    schedule.save(body)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                truenas.poke()             # its new interval starts now
                return self.send(200, schedule.public())
            if path.startswith("/api/alerts/") or path.startswith("/api/plan/") or path.startswith("/api/tailscale/"):
                return self.monitoring_post(path, body)
            if path in ("/api/ups/config", "/api/ups/test"):
                try:
                    conf = ups.clean_conf(body, ups.load_conf())
                    r = ups.test(conf)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                except ups.NutError as e:
                    return self.send(400, {"error": str(e)})
                except Exception as e:
                    return self.send(400, {"error": f"{type(e).__name__}: {e}"})
                if path == "/api/ups/test":
                    return self.send(200, r)
                conf["name"] = conf["name"] or r["name"]
                ups.save_conf(conf)
                return self.send(200, dict(r, config=ups.public_conf(conf)))
            if path == "/api/ups/outlet":
                try:
                    ups.name_outlet(body.get("n"), body.get("name"))
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                return self.send(200, ups.state())
            if path == "/api/ups/remove":
                ups.remove()
                return self.send(200, ups.public_conf({}))
            if path == "/api/vsphere/remove":
                try:
                    os.remove(vsphere.CONF_FILE)
                except FileNotFoundError:
                    pass
                collect.collect_vsphere()
                return self.send(200, vsphere.public_conf({}))
            if path == "/api/vsphere/hide":
                conf = vsphere.load_conf()
                vid = str(body.get("id") or "")
                if not conf.get("url") or not re.match(r"^vm-\d+$", vid):
                    return self.send(400, {"error": "bad request"})
                hidden = [x for x in conf.get("hidden") or [] if x != vid]
                if body.get("hidden"):
                    hidden.append(vid)
                conf["hidden"] = hidden
                vsphere.save_conf(conf)
                st = collect._read_status().get("vsphere")
                if st:
                    st["hidden"] = hidden
                    collect._write_status([], full=False, vsphere_data=st)
                return self.send(200, {"hidden": hidden})
            if path == "/api/vsphere/power":
                vid, action = str(body.get("id") or ""), str(body.get("action") or "")
                if not re.match(r"^vm-\d+$", vid) or action not in vmpower.ACTIONS:
                    return self.send(400, {"error": "bad request"})
                try:
                    res = vmpower.power(vid, action)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                except vsphere.VCenterError as e:
                    return self.send(502, {"error": str(e)})
                threading.Thread(target=_after_power, args=(vid, action, res["pending"]), daemon=True).start()
                return self.send(200, res)
            if path == "/api/vsphere/snapshot":
                vid, action = str(body.get("id") or ""), str(body.get("action") or "")
                if not re.match(r"^vm-\d+$", vid) or action not in ("take", "delete"):
                    return self.send(400, {"error": "bad request"})
                try:
                    if action == "take":
                        res = vmsnap.take(vid, body.get("name"), body.get("note"))
                    else:
                        sid = str(body.get("snapshot") or "")
                        if not re.match(r"^snapshot-\d+$", sid):
                            return self.send(400, {"error": "bad request"})
                        res = vmsnap.delete(vid, sid)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                except vsphere.VCenterError as e:
                    return self.send(502, {"error": str(e)})
                if not res["pending"]:          # a slow one refreshes when it finishes (vmsnap._follow)
                    threading.Thread(target=lambda: (collect.collect_vsphere(), monitor.wake()), daemon=True).start()
                return self.send(200, res)
            if path == "/api/vsphere/recheck":
                data = collect.collect_vsphere()
                if data is None:
                    return self.send(400, {"error": "vCenter isn't set up"})
                return self.send(200, {"ok": data.get("ok"), "error": data.get("error")})
            if path == "/api/credentials/delete":
                try:
                    store.delete_credential(body.get("id"))
                    return self.send(200, {"credentials": store.list_credentials()})
                except ValueError as e:
                    return self.send(404, {"error": str(e)})
            if path == "/api/hosts/rename":
                if host not in names:
                    return self.send(404, {"error": "not in the list"})
                nm = body.get("name")
                if not isinstance(nm, str) or len(nm.strip()) > 40 or any(ord(ch) < 32 for ch in nm):
                    return self.send(400, {"error": "Names can be up to 40 characters"})
                with hosts_lock:
                    hosts = collect.load_hosts()
                    for x in hosts:
                        if x["host"] == host:
                            x["name"] = nm.strip()
                    collect.save_hosts(hosts)
                collect.rename_in_status(host, nm.strip())
                return self.send(200, {"ok": True})
            if path == "/api/hosts/setup":
                existing = collect.get_host(host)
                if not existing:
                    return self.send(404, {"error": "not in the list"})
                creds = self.resolve_credentials(body)
                if isinstance(creds, str):
                    return self.send(400, {"error": creds})
                job = start_add_host(host, existing.get("port", 22), *creds, False,
                                     existing=existing)
                return self.send(202, {"job": public(job)})
            if path in ("/api/action", "/api/docker", "/api/apply-defaults") and \
                    (collect.get_host(host) or {}).get("os") == "windows":
                return self.send(400, {"error": "Windows VMs are read-only in the dashboard."})
            if path == "/api/apply-defaults":
                if host not in names:
                    return self.send(404, {"error": "not in the list"})
                status = collect._read_status()
                status_h = next((x for x in status.get("hosts", []) if x.get("host") == host), {})
                diffs = store.differs(status_h, names=status.get("names"))
                if not diffs:
                    return self.send(400, {"error": "This VM already matches your default settings."})
                if status_h.get("setup_outdated"):
                    return self.send(409, {"error": "This VM needs its setup re-run first (Re-run setup on its page)."})
                only = body.get("only")            # one setting (Remediate), or every one that differs
                if only is not None:
                    if not isinstance(only, list) or not set(only) <= set(diffs) or not only:
                        return self.send(400, {"error": "That setting already matches your default."})
                    diffs = only
                job = start_remote_job(host, "apply-defaults", None, "apply default settings",
                                       steps=apply_steps(only=diffs), settings_fixed=diffs)
                return self.send(202, {"job": public(job)})
            if path == "/api/hosts/remove":
                if host not in names:
                    return self.send(404, {"error": "not in the list"})
                with lock:
                    if any(j["host"] == host and j.get("phase") in ("running", "waiting") for j in jobs.values()):
                        return self.send(409, {"error": f"A job is running on {host}"})
                with hosts_lock:
                    collect.save_hosts([x for x in collect.load_hosts() if x["host"] != host])
                collect.prune_status()
                return self.send(200, {"ok": True})
            if path == "/api/autoupdate":         # a Linux VM's scheduled updates (a timer on the VM)
                if host not in names or (collect.get_host(host) or {}).get("os") == "windows":
                    return self.send(400, {"error": "unknown host"})
                st_h = next((x for x in collect._read_status().get("hosts", []) if x.get("host") == host), {})
                if int(st_h.get("agent_version") or 0) < 7:
                    return self.send(409, {"error": "Re-run setup on this VM first: it installs what runs the scheduled updates."})
                if body.get("on"):
                    days = body.get("days")
                    days = "daily" if days in (None, "daily") or (isinstance(days, list) and len(days) in (0, 7)) else days
                    if days != "daily":
                        if not isinstance(days, list) or not set(days) <= set(wintasks.DAYS):
                            return self.send(400, {"error": "Pick the days"})
                        days = ",".join(d for d in wintasks.DAYS if d in days)
                    tm = str(body.get("time") or "")
                    if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", tm):
                        return self.send(400, {"error": "Pick a time"})
                    line = f"on {days} {tm} {'security' if body.get('mode') == 'security' else 'all'} {'reboot' if body.get('reboot') else 'noreboot'}"
                else:
                    line = "off"
                job = start_remote_job(host, "autoupdate", ["sudo", "-n", collect.helper("config"), "autoupdate"],
                                       "scheduled updates", input_text=line + "\n", autoupdate_on=bool(body.get("on")))
                return self.send(202, {"job": public(job)})
            if path == "/api/wintask":            # a Windows VM's scheduled task: schedule, on/off, run now
                h = collect.get_host(host)
                if host not in names or not h or h.get("os") != "windows":
                    return self.send(400, {"error": "unknown host"})
                try:
                    wintasks.change(h, body)
                except ValueError as e:
                    return self.send(400, {"error": str(e)})
                except RuntimeError as e:
                    return self.send(502, {"error": str(e)})
                threading.Thread(target=recheck, args=(host,), daemon=True).start()
                return self.send(200, {"ok": True})
            if path == "/api/action":
                action = body.get("action")
                if host not in names or action not in APT_ACTIONS:
                    return self.send(400, {"error": "unknown host or action"})
                job = start_remote_job(host, action, ["sudo", "-n", collect.helper("upgrade"), action], action)
                return self.send(202, {"job": public(job)})
            if path == "/api/docker":
                action, cs = body.get("action"), body.get("containers")
                if host not in names or action not in DOCKER_ACTIONS:
                    return self.send(400, {"error": "unknown host or action"})
                if (not isinstance(cs, list) or not cs or len(cs) > 100
                        or not all(isinstance(c, str) and CONTAINER_RE.match(c) for c in cs)):
                    return self.send(400, {"error": "bad container list"})
                job = start_remote_job(host, "docker-" + action, ["sudo", "-n", collect.helper("docker"), action],
                                       f"docker {action} {' '.join(cs)}", force_registry=True,
                                       input_text="\n".join(cs) + "\n", containers=cs)
                return self.send(202, {"job": public(job)})
            if path == "/api/recheck":
                if host:
                    if host not in names:
                        return self.send(400, {"error": "unknown host"})
                    threading.Thread(target=recheck, args=(host, True), daemon=True).start()
                    return self.send(202, {"ok": True})
                if collect_all_running.is_set():
                    return self.send(409, {"error": "recheck already running"})
                collect_all_running.set()
                threading.Thread(target=run_collect_all, daemon=True).start()
                return self.send(202, {"ok": True})
        except Conflict as e:
            return self.send(409, {"error": str(e)})
        self.send(404, {"error": "not found"})


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["setup-script"]:      # used by install.sh to set up this VM itself
        sys.stdout.write(build_setup_script())
        sys.exit(0)
    srv = ThreadingHTTPServer((BIND, PORT), Handler)
    print(f"homelabmgr API on http://{BIND}:{PORT}", flush=True)
    site_aliases_soon()          # sites made before the DNS tab, or while it couldn't reach a server
    dns.keep_warm()              # so the DNS tab opens straight away
    ups.start()                  # reads the UPS every few seconds (Check intervals), if one is set up
    truenas.start()              # reads each TrueNAS server every 2 minutes
    bmc.start()                  # reads each server's BMC (IPMI, iDRAC) every 2 minutes
    proxmox.start()              # reads each Proxmox connection (nodes, VMs, containers, storage) every minute
    weekly.start()               # records what the weekly summary needs, every 10 minutes
    mailer.start()               # sends the weekly summary at its day and time
    plex.start()                 # what's playing on Plex, every 30 seconds, if it's set up
    webmon.start()               # website monitoring of the Apps tab's links (Check intervals)
    links.warm()                 # a first check of every link, so the Apps tab opens with its status dots
    monitor.start()              # alerts: checks every 30 seconds
    powerplan.start()            # the shutdown plan: watches the UPS
    releases.start()             # new versions on GitHub
    autobackup.start()           # automatic backups to a share
    srv.serve_forever()
