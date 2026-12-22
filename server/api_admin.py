"""Request handlers for accounts, uploads (logo, icons), backups, the web address, HTTPS and upgrades."""
import base64, json, os, secrets, subprocess, tempfile, threading, time
from urllib.parse import parse_qs, unquote, urlparse

import auth
import backup
import brand
import collect
import dns
import links
import rack
import releases
from api_info import UPGRADE_INBOX, UPGRADE_MAX, VERSION_RE, current_version, https_info, login_limit, queue_upgrade, request_ctx, request_sites_apply, server_names, sessions, upgrade_state, version_tuple, web_upgrade_enabled
from api_jobs import busy_hosts, collect_all_running, hosts_lock, jobs, lock, run_collect_all




SUPER_ONLY = "Only a super admin can do this."


class AdminRoutes:
    """Part of api.Handler."""

    def super_user(self):
        """The signed-in user if they're a super admin, else None (the reply is already sent). Super admins
        alone can touch what hands out every secret or changes the dashboard's own VM: backups, restore,
        upgrades, the web address, HTTPS, remote access, automatic backups and saved credentials."""
        user = self.user()
        if not user:
            self.send(401, {"error": "sign in"})
            return None
        if not auth.is_super(user):
            self.send(403, {"error": SUPER_ONLY})
            return None
        return user

    def users_post(self, path, body):
        """Accounts. Anyone can change their own password (with the current one); super admins
        can also add, delete, reset and promote others."""
        me = request_ctx.user
        name = str(body.get("username") or "").strip()
        is_super = auth.is_super(me)
        try:
            if path == "/api/users/password":
                pw = body.get("password")
                if name in ("", me):
                    ip = self.client_ip()
                    if login_limit.blocked(ip):
                        return self.send(429, {"error": "Too many wrong passwords. Try again in a few minutes."})
                    if not auth.check_password(me, str(body.get("current") or "")):
                        login_limit.fail(ip)
                        return self.send(403, {"error": "Your current password isn't right."})
                    auth.check_new_password(pw)
                    auth.set_user(me, pw)
                    sessions.drop_user(me, keep=self.token())        # signed out everywhere else
                    return self.send(200, {"ok": True})
                if not is_super:
                    return self.send(403, {"error": "Only a super admin can reset someone else's password."})
                if not auth.has_user(name):
                    return self.send(404, {"error": f"{name} doesn't exist"})
                auth.check_new_password(pw)
                auth.set_user(name, pw)
                sessions.drop_user(name)
                return self.send(200, {"ok": True})
            if not is_super:
                return self.send(403, {"error": "Only a super admin can add or change accounts."})
            if path == "/api/users/create":
                auth.create_user(name, body.get("password"), body.get("super") is True)
            elif path == "/api/users/delete":
                if name == me:
                    return self.send(400, {"error": "You can't delete your own account."})
                auth.delete_user(name)
                sessions.drop_user(name)
            elif path == "/api/users/super":
                auth.set_super(name, body.get("super") is True)
            else:
                return self.send(404, {"error": "not found"})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        return self.send(200, {"users": [dict(x, me=x["name"] == me) for x in auth.list_users()]})

    def upload_logo(self):
        """The picture itself is the request body (up to 1 MB)."""
        if not self.user():
            return self.send(401, {"error": "sign in"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > brand.MAX_LOGO:
            return self.send(413, {"error": "Use a picture under 1 MB"})
        try:
            brand.set_logo(self.rfile.read(n))
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        return self.send(200, brand.get())

    def upload_app_icon(self):
        """The page makes the app icons from the logo and sends each one here."""
        if not self.user():
            return self.send(401, {"error": "sign in"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > 512 * 1024:
            return self.send(413, {"error": "too big"})
        q = parse_qs(urlparse(self.path).query)
        try:
            brand.set_app_icon((q.get("s") or [""])[0], self.rfile.read(n), (q.get("from") or [""])[0])
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        return self.send(200, brand.get())

    def upload_link_icon(self):
        if not self.user():
            return self.send(401, {"error": "sign in"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > links.MAX_ICON:
            return self.send(413, {"error": "That picture is too big"})
        try:
            links.set_icon((parse_qs(urlparse(self.path).query).get("id") or [""])[0], self.rfile.read(n))
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        return self.send(200, links.get())

    def upload_rack_photo(self):
        if not self.user():
            return self.send(401, {"error": "sign in"})
        n = int(self.headers.get("Content-Length") or 0)
        if n > rack.MAX_PHOTO:
            return self.send(413, {"error": "That picture is too big"})
        try:
            pid = rack.save_photo(self.rfile.read(n))
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        return self.send(200, {"url": f"/api/rack/photo?id={pid}"})

    def root_request(self, build):
        """Checks shared by changes the root service makes (web address, HTTPS): signed in,
        allowed, password confirmed, nothing else running. `build(body)` returns
        (request dict, reply dict) or an error string."""
        user = self.super_user()
        if not user:
            return
        if not web_upgrade_enabled():
            return self.send(403, {"error": "Changes from the web page are turned off. "
                                            "Run sudo ./install.sh --reconfigure to turn them on."})
        ip = self.client_ip()
        if login_limit.blocked(ip):
            return self.send(429, {"error": "Too many wrong passwords. Try again in a few minutes."})
        if not auth.check_password(user, unquote(self.headers.get("X-Confirm-Password") or "")):
            login_limit.fail(ip)
            return self.send(403, {"error": "That password isn't right."})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096)) or b"{}")
        except ValueError:
            return self.send(400, {"error": "bad request"})
        built = build(body if isinstance(body, dict) else {})
        if isinstance(built, str):
            return self.send(400, {"error": built})
        req, reply = built
        st, _ = upgrade_state()
        if st.get("state") in ("queued", "running"):
            return self.send(409, {"error": "An upgrade or change is already in progress."})
        os.makedirs(UPGRADE_INBOX, mode=0o700, exist_ok=True)
        rid = secrets.token_hex(16)
        tmp = os.path.join(UPGRADE_INBOX, ".request.tmp")
        with open(tmp, "w") as f:
            json.dump(dict(req, id=rid, by=user, at=int(time.time())), f)
        os.replace(tmp, os.path.join(UPGRADE_INBOX, "request.json"))   # wakes the root service
        return self.send(202, dict(reply, id=rid))

    def confirmed_user(self):
        """The signed-in super admin if X-Confirm-Password matches, else None (the reply is already sent)."""
        user = self.super_user()
        if not user:
            return None
        ip = self.client_ip()
        if login_limit.blocked(ip):
            self.send(429, {"error": "Too many wrong passwords. Try again in a few minutes."})
            return None
        if not auth.check_password(user, unquote(self.headers.get("X-Confirm-Password") or "")):
            login_limit.fail(ip)
            self.send(403, {"error": "That password isn't right."})
            return None
        return user

    def make_backup(self):
        if not self.confirmed_user():
            return
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096)) or b"{}")
            data = backup.make(str(body.get("passphrase") or ""), current_version())
        except ValueError as e:
            return self.send(400, {"error": str(e) or "bad request"})
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            return self.send(500, {"error": str(e)})
        name = "homelabmgr-backup-" + time.strftime("%Y-%m-%d") + ".bin"
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def restore_backup(self):
        if not self.confirmed_user():
            return
        n = int(self.headers.get("Content-Length") or 0)
        if not 0 < n <= backup.MAX_BYTES:
            return self.send(400, {"error": "That isn't a dashboard backup file"})
        data = self.rfile.read(n)
        if busy_hosts():
            return self.send(409, {"error": "Wait for the running jobs to finish first."})
        try:
            bundle = backup.read(data, unquote(self.headers.get("X-Backup-Passphrase") or ""))
            with hosts_lock:
                summary = backup.restore(bundle)
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        except OSError as e:
            return self.send(500, {"error": f"Couldn't write the restored files: {e}"})
        collect.prune_status()
        dns.forget()
        if "sites.json" in bundle["files"]:
            request_sites_apply(self.user())   # put the restored sites into nginx
        if not collect_all_running.is_set():
            collect_all_running.set()
            threading.Thread(target=run_collect_all, daemon=True).start()
        return self.send(200, summary)

    def change_server_name(self):
        def build(body):
            names = (body.get("names") or "").replace(",", " ").split() if isinstance(body.get("names"), str) else []
            if not 1 <= len(names) <= 4 or not all(collect.valid_host(n) for n in names):
                return "Enter 1 to 4 web addresses (like app.example.lan), separated by spaces"
            return {"type": "server_name", "names": names}, {"names": names}
        return self.root_request(build)

    def change_https(self):
        def build(body):
            if not isinstance(body.get("on"), bool):
                return "bad request"
            if https_info()["own_cert"]:
                return "HTTPS uses your own certificate (CERT_FILE in /etc/homelabmgr.conf); change it there."
            return {"type": "https", "on": body["on"]}, {"on": body["on"], "names": server_names()}
        return self.root_request(build)

    def upload_upgrade(self):
        user = self.super_user()
        if not user:
            return
        if not web_upgrade_enabled():
            return self.send(403, {"error": "Upgrading from the web page is turned off. "
                                            "Run sudo ./install.sh --reconfigure to turn it on."})
        ip = self.client_ip()
        if login_limit.blocked(ip):
            return self.send(429, {"error": "Too many wrong passwords. Try again in a few minutes."})
        if not auth.check_password(user, unquote(self.headers.get("X-Confirm-Password") or "")):
            login_limit.fail(ip)
            return self.send(403, {"error": "That password isn't right."})
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0 or n > UPGRADE_MAX:
            return self.send(400, {"error": "Choose a homelab-manager .tar.gz file (up to 30 MB)."})
        st, _ = upgrade_state()
        if st.get("state") in ("queued", "running"):
            return self.send(409, {"error": "An upgrade is already in progress."})
        with lock:
            busy = sorted({j["host"] for j in jobs.values() if j.get("phase") in ("running", "waiting")})
        if busy:   # the upgrade restarts the dashboard, which would cut those jobs off
            return self.send(409, {"error": "Wait for the jobs on " + ", ".join(busy) + " to finish first."})

        os.makedirs(UPGRADE_INBOX, mode=0o700, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=UPGRADE_INBOX, prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as f:
                left = n
                while left:
                    chunk = self.rfile.read(min(left, 1 << 20))
                    if not chunk:
                        break
                    f.write(chunk)
                    left -= len(chunk)
            if left:
                raise ValueError("The upload was cut off. Try again.")
            try:
                sig = base64.b64decode(self.headers.get("X-Upgrade-Signature") or "", validate=True)
            except ValueError:
                sig = b""
            return self.send(202, queue_upgrade(tmp, user, sig if 0 < len(sig) <= 512 else b""))
        except ValueError as e:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return self.send(400, {"error": str(e)})

    def install_release(self):
        """About & Updates → Install: download a release from GitHub, check its signature, then
        the same as an uploaded file. No password: only a newer release signed with the release
        key gets in this way, so a borrowed session can't install its own code or roll back."""
        user = self.super_user()
        if not user:
            return
        if not web_upgrade_enabled():
            return self.send(403, {"error": "Upgrading from the web page is turned off. "
                                            "Run sudo ./install.sh --reconfigure to turn it on."})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 4096)) or b"{}")
            version = str(body.get("version") or "")
            if not VERSION_RE.match(version):
                raise ValueError
        except ValueError:
            return self.send(400, {"error": "bad request"})
        if version_tuple(version) <= version_tuple(current_version()):
            return self.send(400, {"error": f"{version} isn't newer than the version you're running ({current_version()})."})
        st, _ = upgrade_state()
        if st.get("state") in ("queued", "running"):
            return self.send(409, {"error": "An upgrade is already in progress."})
        with lock:
            busy = sorted({j["host"] for j in jobs.values() if j.get("phase") in ("running", "waiting")})
        if busy:
            return self.send(409, {"error": "Wait for the jobs on " + ", ".join(busy) + " to finish first."})
        os.makedirs(UPGRADE_INBOX, mode=0o700, exist_ok=True)
        try:
            tmp, sig = releases.download(version, UPGRADE_INBOX)
        except RuntimeError as e:
            return self.send(502, {"error": str(e)})
        try:
            r = queue_upgrade(tmp, user, sig)
            if r["to"] != version:
                raise ValueError(f"The download says it's {r['to']}, not {version}.")
            return self.send(202, r)
        except ValueError as e:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            return self.send(400, {"error": str(e)})


class BMCRoutes:
    """Part of api.Handler: server BMCs (bmc.py). Reading is for everyone signed in; settings (they hold the
    BMC passwords) and the power buttons are for super admins."""

    def bmc_post(self, path, body):
        import bmc, monitor
        if path == "/api/bmc/recheck":
            bmc.poll_once()
            return self.send(200, bmc.state())
        user = self.super_user()
        if not user:
            return None
        try:
            if path == "/api/bmc/test":
                old = next((x for x in bmc.load_conf() if x["id"] == str(body.get("id") or "")), {})
                return self.send(200, bmc.test(bmc.clean(body, old)))
            if path == "/api/bmc/save":
                srv, r = bmc.save_server(body)
                return self.send(200, dict(r, server=bmc.public(srv)))
            if path == "/api/bmc/remove":
                bmc.remove(str(body.get("id") or ""))
                return self.send(200, bmc.public_conf())
            if path == "/api/bmc/power":
                what = str(body.get("action") or "")
                nm = bmc.action(str(body.get("id") or ""), what)
                monitor._hist_add([{"t": int(time.time()), "kind": "action", "key": f"bmc:{body.get('id')}:{what}", "cat": "hw",
                                    "level": "ok", "title": f"{nm}: {bmc.ACTIONS[what]}", "text": f"Pressed by {user}", "sent": 0, "failed": []}])
                return self.send(200, {"ok": True, "text": f"{bmc.ACTIONS[what]}: sent to {nm}"})
        except (ValueError, bmc.BMCError) as e:
            return self.send(400, {"error": str(e)})
        except Exception as e:
            return self.send(400, {"error": f"{type(e).__name__}: {e}"})
        return self.send(404, {"error": "not found"})


class MailRoutes:
    """Part of api.Handler: email (mailer.py). Settings hold the mail server's password, so changing them,
    sending a test and sending the summary now are for super admins."""

    def mail_post(self, path, body):
        import mailer
        user = self.super_user()
        if not user:
            return None
        try:
            if path == "/api/mail/save":
                return self.send(200, mailer.save_smtp(body))
            if path == "/api/mail/remove":
                return self.send(200, mailer.remove_smtp())
            if path == "/api/mail/test":
                mailer.send_test(body if body.get("host") else None)
                return self.send(200, {"ok": True})
            if path == "/api/mail/weekly":
                return self.send(200, mailer.save_weekly(body))
            if path == "/api/mail/send-now":
                return self.send(200, {"ok": True, "subject": mailer.send_weekly()})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        except Exception as e:
            return self.send(400, {"error": f"{type(e).__name__}: {e}"})
        return self.send(404, {"error": "not found"})


class PlexRoutes:
    """Part of api.Handler: Plex (plex.py). The settings hold the Plex token, so changing them is for super admins."""

    def plex_post(self, path, body):
        import plex
        if not self.super_user():
            return None
        try:
            if path == "/api/plex/save":
                return self.send(200, plex.save(body))
            if path == "/api/plex/remove":
                return self.send(200, plex.remove())
            if path == "/api/plex/test":
                return self.send(200, plex.test(body))
            if path == "/api/plex/signin":
                return self.send(200, plex.signin(body))
            if path == "/api/plex/signin-check":
                return self.send(200, plex.signin_check())
        except (ValueError, plex.PlexError) as e:
            return self.send(400, {"error": str(e)})
        return self.send(404, {"error": "not found"})


class ProxmoxRoutes:
    """Part of api.Handler: Proxmox VE (proxmox.py). Reading and Recheck are for everyone signed in; the
    connections (they hold the API token secrets) are for super admins."""

    def proxmox_post(self, path, body):
        import proxmox, monitor
        if path == "/api/proxmox/recheck":
            proxmox.poll_once()
            return self.send(200, proxmox.state())
        # power and snapshots are for everyone signed in, as with vCenter's VMs
        if path in ("/api/proxmox/power", "/api/proxmox/snapshot"):
            sid, vmid, action = str(body.get("id") or ""), body.get("vmid"), str(body.get("action") or "")
            try:
                if path == "/api/proxmox/power":
                    r = proxmox.power(sid, vmid, action)
                    title = f"{r['name']}: {proxmox.ACTIONS[action]}"
                else:
                    r = proxmox.snapshot(sid, vmid, action, body.get("name"), body.get("note"), body.get("ram") is True)
                    title = f"{r['name']}: " + {"take": "snapshot taken", "delete": "snapshot deleted", "rollback": "rolled back"}[action] + f" ({body.get('name')})"
            except ValueError as e:
                return self.send(400, {"error": str(e)})
            except proxmox.PVEError as e:
                return self.send(502, {"error": str(e)})
            monitor._hist_add([{"t": int(time.time()), "kind": "action", "key": f"pve:{sid}:{vmid}:{action}", "cat": "vm",
                                "level": "ok", "title": title, "text": f"By {self.user()}", "sent": 0, "failed": []}])
            return self.send(200, r)
        if not self.super_user():
            return None
        try:
            if path == "/api/proxmox/test":
                old = next((x for x in proxmox.load_conf() if x["id"] == str(body.get("id") or "")), {})
                return self.send(200, proxmox.test(proxmox.clean(body, old)))
            if path == "/api/proxmox/discover":
                return self.send(200, proxmox.discover(body))
            if path == "/api/proxmox/save":
                srv, r = proxmox.save_server(body)
                return self.send(200, dict(r, server=proxmox.public(srv)))
            if path == "/api/proxmox/remove":
                proxmox.remove(str(body.get("id") or ""))
                return self.send(200, proxmox.public_conf())
            if path == "/api/proxmox/options":
                return self.send(200, proxmox.save_options(body))
        except (ValueError, proxmox.PVEError) as e:
            return self.send(400, {"error": str(e)})
        except Exception as e:
            return self.send(400, {"error": f"{type(e).__name__}: {e}"})
        return self.send(404, {"error": "not found"})
