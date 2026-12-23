"""Request handlers for the DNS, Apps links, Sites and Monitoring tabs, and adding a VM."""
import re

import auth
import collect
import dns
import dnsunifi
import links
import monitor
import nginxsite
import powerplan
import sites
import store
import tailscale
import vsphere
import webmon
import webpush
from api_addvm import start_add_host
from api_info import CONF_FILE, ip_forwarding, request_ctx, request_root, request_sites_apply, site_aliases_soon, tailscale_state, web_upgrade_enabled
from api_jobs import public




class AreaRoutes:
    """Part of api.Handler."""

    def dns_post(self, path, body):
        """DNS tab changes. Changes to records answer with what each linked DNS server said."""
        by = request_ctx.user
        try:
            if path == "/api/dns/records/save":
                rec, pushed = dns.save_record(body.get("record"), by)
                return self.send(200, {"record": rec, "pushed": pushed})
            if path == "/api/dns/records/delete":
                return self.send(200, {"pushed": dns.delete_record(str(body.get("id") or ""), by)})
            if path == "/api/dns/records/clear":
                if body.get("confirm") is not True:
                    raise ValueError("bad request")
                return self.send(200, {"count": dns.clear_records(by)})
            if path == "/api/dns/zones":
                dns.set_zones(body.get("zones"), by)
                site_aliases_soon()
                return self.send(200, {"zones": dns.load()["zones"]})
            if path == "/api/dns/subnets/save":
                old = body.get("old_cidr")
                return self.send(200, {"subnet": dns.save_subnet(body.get("subnet"), str(old) if old else None)})
            if path == "/api/dns/subnets/hide":
                dns.hide_subnet(body.get("cidr"), body.get("hidden") is True)
                return self.send(200, {"ok": True})
            if path == "/api/dns/subnets/delete":
                dns.delete_subnet(str(body.get("cidr") or ""))
                return self.send(200, {"ok": True})
            if path == "/api/dns/resolve":
                dns.resolve(str(body.get("which")), str(body.get("action")), str(body.get("fqdn") or "").lower(), by)
                return self.send(200, {"sync": dns.sync_state()})
            if path == "/api/dns/resolve-all":
                return self.send(202, {"job": dns.start_all(str(body.get("which")), str(body.get("action")), by)})
            if path == "/api/dns/reserve":
                old = body.get("old_ip")
                return self.send(200, {"reservation": dns.reserve(body.get("reservation"), by, str(old) if old else None)})
            if path == "/api/dns/release":
                dns.release(str(body.get("ip") or ""), by)
                return self.send(200, {"ok": True})
            if path == "/api/dns/undo":
                return self.send(200, {"pushed": dns.undo(str(body.get("id") or ""), by)})
            if path == "/api/dns/ping":
                ips = body.get("ips")
                if not isinstance(ips, list) or not 0 < len(ips) <= 1024:
                    raise ValueError("bad request")
                import ipaddress
                ips = [str(ipaddress.IPv4Address(str(i))) for i in ips]
                return self.send(200, {"results": dns.ping(ips)})
            if path == "/api/dns/integrations/dc":
                host = str(body.get("host") or "")
                lk = dns.links()
                if host:
                    h = collect.get_host(host)
                    if not h or h.get("os") != "windows":
                        raise ValueError("Pick a Windows server from the Servers tab")
                    lk["dc"] = {"host": host}
                else:
                    lk.pop("dc", None)
                dns.save_links(lk)
                return self.send(200, dns.public_links())
            if path == "/api/dns/integrations/unifi":
                lk = dns.links()
                if body.get("remove"):
                    lk.pop("unifi", None)
                else:
                    old = lk.get("unifi") or {}
                    key = self.unifi_key(body, old)
                    site = str(body.get("site") or "default").strip()
                    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", site):
                        raise ValueError("The site name is the short one in the console's address, like default")
                    lk["unifi"] = {"url": dnsunifi.clean_url(body.get("url")), "api_key": key, "site": site,
                                   "verify": body.get("verify") is True}
                dns.save_links(lk)
                dns.unifi_seen(fresh=True)
                return self.send(200, dns.public_links())
            if path == "/api/dns/integrations/test":
                return self.send(200, {"message": self.dns_test(body)})
            return self.send(404, {"error": "not found"})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        except RuntimeError as e:
            return self.send(502, {"error": str(e)})

    @staticmethod
    def unifi_key(body, old):
        """The API key typed in, or the saved one if it's for the same console (a saved secret only goes back to the server it was saved for: a changed address needs it typed in again)."""
        key = str(body.get("api_key") or "").strip()
        if key:
            return key
        if old.get("api_key") and dnsunifi.clean_url(body.get("url")) == old.get("url"):
            return old["api_key"]
        raise ValueError("Paste the API key from the UniFi console" + (" again: the address changed" if old.get("api_key") else ""))

    def dns_test(self, body):
        import dnsdc
        if body.get("which") == "dc":
            h = collect.get_host(str(body.get("host") or ""))
            if not h or h.get("os") != "windows":
                raise ValueError("Pick a Windows server from the Servers tab")
            zones = dnsdc.DC(h).zones()
            mine = dns.load()["zones"]
            gone = [z for z in mine if z not in zones]
            return (f"Connected. Zones on {h['host']}: {', '.join(zones) or 'none'}."
                    + (f" Not there: {', '.join(gone)}." if gone else ""))
        key = self.unifi_key(body, dns.links().get("unifi") or {})
        return dnsunifi.UniFi(body.get("url"), key, str(body.get("site") or "default"), body.get("verify") is True).test()

    def links_post(self, path, body):
        """Apps tab changes; each answers with the whole Apps state."""
        extra = {}
        try:
            if path == "/api/links/save":
                extra["saved"] = links.save_link(body.get("link"))
                links.forget_status()
                webmon.wake()                   # check a new or changed site now
            elif path == "/api/links/delete":
                links.delete_link(str(body.get("id") or ""))
                webmon.wake()
            elif path == "/api/links/arrange":
                links.arrange(body.get("order"))
            elif path == "/api/links/options":
                links.set_options(body)
            elif path == "/api/links/group-save":
                extra["group"] = links.save_group(body.get("group"))
            elif path == "/api/links/group-delete":
                links.delete_group(str(body.get("id") or ""))
            elif path == "/api/links/group-order":
                links.order_groups(body.get("ids"))
            else:
                return self.send(404, {"error": "not found"})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        except OSError as e:
            return self.send(500, {"error": f"Couldn't save: {e}"})
        return self.send(200, dict(links.get(), **extra))

    def sites_post(self, path, body):
        """Sites tab: detect a destination, save / switch / delete a site (then apply it)."""
        if path == "/api/sites/detect":
            return self.send(200, sites.probe(str(body.get("host") or "").strip(), body.get("port")))
        if not web_upgrade_enabled():
            return self.send(403, {"error": "Changes from the web page are turned off, so nginx can't be updated. "
                                            "Run sudo ./install.sh --reconfigure to turn them on."})
        try:
            if path == "/api/sites/save":
                sites.save(body.get("site"), nginxsite.read_conf(CONF_FILE))
            elif path == "/api/sites/enable":
                sites.set_enabled(str(body.get("id") or ""), body.get("enabled") is True)
            elif path == "/api/sites/delete":
                sites.delete(str(body.get("id") or ""))
            elif path != "/api/sites/apply":          # apply: just retry applying what's saved
                return self.send(404, {"error": "not found"})
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        err = request_sites_apply(self.user())
        site_aliases_soon()
        return self.send(202 if not err else 409, {"applying": not err, "error": err, "sites": sites.load()})

    def resolve_credentials(self, body):
        """(username, password, sudo_password) from a saved credential or the form; or an error string.
        Saves typed-in credentials when body.save_as is given."""
        cid = body.get("credential_id")
        if (cid or body.get("save_as") is not None) and not auth.is_super(request_ctx.user):
            # a saved password goes to whatever address is typed in: only super admins may send them
            return "Only a super admin can use or save saved credentials. Type the login in instead."
        if cid:
            c = store.get_credential(cid)
            if not c:
                return "Those saved credentials no longer exist"
            return (store.login_name(c["username"], c.get("os") or "linux", c.get("domain") or "", body.get("host") or ""),
                    c["password"], c.get("sudo_password") or "")
        username = (body.get("username") or "").strip()
        password = body.get("password") or ""
        sudo_pw = body.get("sudo_password") or ""
        os_kind = body.get("os") or "linux"
        domain = (body.get("domain") or "").strip()
        try:
            store.check_login(username, password, sudo_pw, os_kind, domain)
        except ValueError as e:
            return str(e)
        if body.get("save_as") is not None:
            try:
                store.add_credential(body.get("save_as"), username, password, sudo_pw, os_kind, domain)
            except ValueError as e:
                return str(e)
        return store.login_name(username, os_kind, domain, body.get("host") or ""), password, sudo_pw

    def monitoring_post(self, path, body):
        """The Monitoring tab (alerts, devices, the shutdown plan) and Settings → Remote access."""
        user = request_ctx.user
        try:
            if path == "/api/alerts/rules":
                monitor.save_conf(body)
                monitor.wake()
                return self.send(200, monitor.state())
            if path == "/api/alerts/devices/add":
                dev = webpush.add_device(body.get("sub"), body.get("name"), body.get("agent"), user)
                return self.send(200, {"id": dev, "devices": webpush.devices()})
            if path == "/api/alerts/devices/rename":
                webpush.rename_device(str(body.get("id") or ""), body.get("name"))
                return self.send(200, {"devices": webpush.devices()})
            if path == "/api/alerts/devices/remove":
                webpush.remove_device(str(body.get("id") or "") or None, body.get("endpoint") if isinstance(body.get("endpoint"), str) else None)
                return self.send(200, {"devices": webpush.devices()})
            if path == "/api/alerts/devices/find":
                return self.send(200, {"id": webpush.find_device(str(body.get("endpoint") or ""))})
            if path == "/api/alerts/devices/test":
                r = monitor.send_test([str(body["id"])] if body.get("id") else None)
                if not r["sent"] and r["failed"]:
                    return self.send(400, {"error": "; ".join(f"{n}: {e}" for n, e in r["failed"])})
                return self.send(200, dict(r, devices=webpush.devices()))
            if path == "/api/plan/save":
                powerplan.save_conf(body.get("plan") or {})
                return self.send(200, dict(powerplan.state(), checks=powerplan.checks(fresh=True)))
            if path == "/api/plan/checks":
                return self.send(200, dict(powerplan.state(), checks=powerplan.checks(fresh=True)))
            if path == "/api/plan/dry":
                powerplan.dry_run(user)
                return self.send(200, powerplan.state())
            if path == "/api/plan/step":
                powerplan.run_now(user, str(body.get("id") or ""), bool(body.get("dry")))
                return self.send(200, powerplan.state())
            if path == "/api/plan/stop":
                powerplan.stop(user)
                return self.send(200, powerplan.state())
            if path == "/api/tailscale/install":
                err = request_root({"type": "tailscale", "action": "install"}, user)
                if err:
                    return self.send(400, {"error": err})
                return self.send(200, tailscale_state())
            if path in ("/api/tailscale/connect", "/api/tailscale/routes"):
                r = tailscale.connect(body) if path.endswith("connect") else tailscale.set_routes(body) and {}
                fwd_on = tailscale.load_conf().get("advertise")
                if bool(fwd_on) != ip_forwarding():
                    request_root({"type": "tailscale", "action": "forwarding", "on": bool(fwd_on)}, user)
                return self.send(200, dict(tailscale_state(), result=r))
            if path == "/api/tailscale/disconnect":
                tailscale.disconnect()
                return self.send(200, tailscale_state())
            if path == "/api/tailscale/logout":
                tailscale.logout()
                return self.send(200, tailscale_state())
        except (ValueError, tailscale.TailscaleError, vsphere.VCenterError) as e:
            return self.send(400, {"error": str(e)})
        return self.send(404, {"error": "not found"})

    def add_host(self, body, host, names):
        if not collect.valid_host(host or ""):
            return self.send(400, {"error": "Enter a hostname, FQDN or IP address"})
        if host in names:
            return self.send(409, {"error": f"{host} is already on the dashboard"})
        try:
            port = int(body.get("port") or 22)
        except (TypeError, ValueError):
            port = 0
        if not collect.valid_port(port):
            return self.send(400, {"error": "Bad SSH port"})
        name = body.get("name") or ""
        if not isinstance(name, str) or len(name.strip()) > 40 or any(ord(ch) < 32 for ch in name):
            return self.send(400, {"error": "Names can be up to 40 characters"})
        skip = bool(body.get("skip_setup"))
        creds = ("", "", "")
        if not skip:
            creds = self.resolve_credentials(body)
            if isinstance(creds, str):
                return self.send(400, {"error": creds})
        os_hint = body.get("os") if body.get("os") in ("linux", "windows") else None
        job = start_add_host(host, port, *creds, skip, name=name.strip(), os_hint=os_hint)
        return self.send(202, {"job": public(job)})
