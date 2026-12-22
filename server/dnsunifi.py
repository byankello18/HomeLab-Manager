"""
The DNS tab's link to a UniFi gateway (UniFi OS: Dream Machine, Cloud Gateway, ...).

Uses an API key made on the console (Settings → Control Plane → Integrations), sent as X-API-KEY:
  records:  /proxy/network/integration/v1/sites/<id>/dns/policies  (Network 9.3+: Policy Engine → DNS,
            the Policy Table's DNS records); older Network versions: /proxy/network/v2/api/site/<site>/static-dns
  networks: /proxy/network/api/s/<site>/rest/networkconf          (subnets, VLANs, DHCP ranges)
  devices:  /proxy/network/api/s/<site>/stat/sta and rest/user    (who has which address)
"""
import ipaddress, json, ssl, urllib.error, urllib.request
import tlsctx
from urllib.parse import quote, urlsplit


def clean_url(url):
    url = str(url or "").strip().rstrip("/")
    if not url:
        raise ValueError("Enter the UniFi console's address")
    if "://" not in url:
        url = "https://" + url
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("Enter the console's address, like https://192.168.1.1")
    return f"{u.scheme}://{u.netloc}"


_found = {}      # (console, site) → (site id, uses the official API): looked up once


class UniFi:
    def __init__(self, url, key, site="default", verify=False):
        self.base, self.key, self.site, self.verify = clean_url(url), key, site or "default", verify
        self._site_id, self._new_api = _found.get((self.base, self.site), (None, None))

    def _req(self, method, path, body=None):
        ctx = tlsctx.for_(self.verify)
        req = urllib.request.Request(self.base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-API-KEY": self.key, "Accept": "application/json",
                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15, context=ctx) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise RuntimeError("UniFi refused the API key")
            if e.code == 404:
                raise RuntimeError(f"UniFi doesn't have {path.split('?')[0]} (is the site name right, and the Network app up to date?)")
            try:
                msg = json.loads(e.read()).get("message") or ""
            except ValueError:
                msg = ""
            raise RuntimeError(f"UniFi answered {e.code} {msg}".strip())
        except ssl.SSLError as e:
            raise RuntimeError(f"UniFi's certificate wasn't accepted ({e.reason}); turn off certificate checking")
        except (urllib.error.URLError, OSError) as e:
            raise RuntimeError(f"couldn't reach UniFi at {self.base}: {getattr(e, 'reason', e)}")
        if not raw:
            return None
        got = json.loads(raw)
        if isinstance(got, dict) and "meta" in got and "data" in got:      # the older API's wrapper
            if (got["meta"] or {}).get("rc") != "ok":
                raise RuntimeError(f"UniFi: {(got['meta'] or {}).get('msg') or 'error'}")
            return got["data"]
        return got

    def _dns_path(self, rid=""):
        return f"/proxy/network/v2/api/site/{quote(self.site)}/static-dns" + (f"/{quote(rid)}" if rid else "")

    def _old(self, what):
        return f"/proxy/network/api/s/{quote(self.site)}/{what}"

    # ---- DNS records: the official API's DNS policies, or the older static-dns list

    def _sid(self):
        """The site's id in the official API (it uses ids; you enter the short name, like default)."""
        if self._site_id is None:
            got = self._req("GET", "/proxy/network/integration/v1/sites?limit=200") or {}
            sites = got.get("data", []) if isinstance(got, dict) else got
            match = next((x for x in sites if x.get("internalReference") == self.site), None) \
                or next((x for x in sites if str(x.get("name", "")).lower() == self.site.lower()), None)
            if not match:
                names = ", ".join(x.get("internalReference") or x.get("name", "?") for x in sites)
                raise RuntimeError(f"UniFi has no site named {self.site} (it has: {names or 'none'})")
            self._site_id = match["id"]
        return self._site_id

    def _policies_path(self, pid=""):
        return f"/proxy/network/integration/v1/sites/{quote(self._sid())}/dns/policies" + (f"/{quote(pid)}" if pid else "")

    def _use_new(self):
        """Network 9.3 and later keep DNS records as DNS policies; older versions in static-dns."""
        if self._new_api is None:
            try:
                self._req("GET", self._policies_path() + "?limit=1")
                self._new_api = True
            except RuntimeError as e:
                if "doesn't have" not in str(e):
                    raise
                self._new_api = False
            _found[(self.base, self.site)] = (self._site_id, self._new_api)
        return self._new_api

    def _raw_records(self):
        """[{"id", "fqdn", "type": A|CNAME|other, "value", "enabled", "raw"}]"""
        out = []
        if self._use_new():
            offset = 0
            while True:
                got = self._req("GET", self._policies_path() + f"?offset={offset}&limit=200") or {}
                page = got.get("data", []) if isinstance(got, dict) else got
                for p in page:
                    t = {"A_RECORD": "A", "CNAME_RECORD": "CNAME"}.get(p.get("type"), p.get("type") or "")
                    v = p.get("ipv4Address") if t == "A" else p.get("targetDomain") if t == "CNAME" else ""
                    out.append({"id": p.get("id"), "fqdn": str(p.get("domain") or "").lower().rstrip("."), "type": t,
                                "value": str(v or "").lower().rstrip("."), "enabled": p.get("enabled") is not False, "raw": p})
                total = got.get("totalCount") if isinstance(got, dict) else None
                offset += len(page)
                if not page or total is None or offset >= total or offset > 20000:
                    break
        else:
            got = self._req("GET", self._dns_path())
            for r in got if isinstance(got, list) else []:
                out.append({"id": r.get("_id"), "fqdn": str(r.get("key") or "").lower().rstrip("."),
                            "type": str(r.get("record_type") or "").upper(), "value": str(r.get("value") or "").lower().rstrip("."),
                            "enabled": r.get("enabled") is not False, "raw": r})
        return out

    def list(self, zones):
        recs = []
        for r in self._raw_records():
            zone = next((z for z in sorted(zones, key=len, reverse=True) if r["fqdn"].endswith("." + z)), None)
            if r["type"] not in ("A", "CNAME") or not zone or not r["enabled"]:
                continue
            recs.append({"zone": zone, "name": r["fqdn"][: -len(zone) - 1], "type": r["type"], "fqdn": r["fqdn"],
                         "value": r["value"], "uid": r["id"]})
        return {"records": recs, "dynamic": []}

    def _body(self, op, old=None):
        if self._use_new():
            b = {"type": "A_RECORD" if op["type"] == "A" else "CNAME_RECORD", "enabled": True, "domain": op["fqdn"],
                 "ttlSeconds": (old or {}).get("ttlSeconds") or 0}
            b["ipv4Address" if op["type"] == "A" else "targetDomain"] = op["value"]
            return b
        return dict(old or {}, key=op["fqdn"], record_type=op["type"], value=op["value"], enabled=True)

    def _path(self, rid=""):
        return self._policies_path(rid) if self._use_new() else self._dns_path(rid)

    def apply(self, ops):
        have = self._raw_records()
        errors = []
        for op in ops:       # one record failing doesn't stop the rest
            try:
                mine = [r for r in have if r["fqdn"] == op["fqdn"] and r["type"] in ("A", "CNAME")]
                if op["op"] == "set":
                    same = next((r for r in mine if r["type"] == op["type"]), None)   # changing A↔CNAME: a new record
                    if same:
                        self._req("PUT", self._path(same["id"]), self._body(op, same["raw"]))
                        mine = [r for r in mine if r is not same]
                    else:
                        self._req("POST", self._path(), self._body(op))
                for r in mine:
                    self._req("DELETE", self._path(r["id"]))
            except Exception as e:
                errors.append(f"{op['fqdn']}: {e}" if len(ops) > 1 else str(e))
        if errors:
            more = f" (and {len(errors) - 3} more)" if len(errors) > 3 else ""
            raise RuntimeError("; ".join(errors[:3]) + more)

    # ---- networks and devices, for the IP map
    def networks(self):
        out = []
        for n in self._req("GET", self._old("rest/networkconf")) or []:
            if not n.get("ip_subnet") or n.get("purpose") not in ("corporate", "guest", None):
                continue
            try:
                iface = ipaddress.IPv4Interface(n["ip_subnet"])
            except ValueError:
                continue
            net = {"cidr": str(iface.network), "name": n.get("name") or "", "gateway": str(iface.ip),
                   "vlan": int(n["vlan"]) if str(n.get("vlan") or "").isdigit() and n.get("vlan_enabled", True) else None,
                   "dhcp_ranges": []}
            if n.get("dhcpd_enabled") and n.get("dhcpd_start") and n.get("dhcpd_stop"):
                net["dhcp_ranges"] = [{"start": n["dhcpd_start"], "end": n["dhcpd_stop"]}]
            out.append(net)
        return out

    def clients(self):
        """Every device UniFi knows an address for: online ones, and offline ones with a fixed IP."""
        by_mac = {}
        for c in self._req("GET", self._old("stat/sta")) or []:
            if not c.get("ip") or not c.get("mac"):
                continue
            by_mac[c["mac"]] = {"mac": c["mac"], "ip": c["ip"], "name": c.get("name") or c.get("hostname") or "",
                                "online": True, "fixed": bool(c.get("use_fixedip")), "wired": bool(c.get("is_wired"))}
        try:
            known = self._req("GET", self._old("rest/user")) or []
        except RuntimeError:
            known = []
        for c in known:
            if c.get("use_fixedip") and c.get("fixed_ip") and c.get("mac") not in by_mac:
                by_mac[c["mac"]] = {"mac": c["mac"], "ip": c["fixed_ip"], "name": c.get("name") or c.get("hostname") or "",
                                    "online": False, "fixed": True, "wired": bool(c.get("is_wired"))}
        return sorted(by_mac.values(), key=lambda c: tuple(int(x) for x in c["ip"].split(".")) if c["ip"].count(".") == 3 else ())

    def test(self):
        n, nets = len(self._raw_records()), len(self.networks())
        where = "DNS policies" if self._use_new() else "DNS records (older API)"
        return f"Connected: {n} {where} and {nets} network{'s' if nets != 1 else ''} on site {self.site}."
