import json, os, random, sys, time, uuid, http.server
KEY = "testkey"
S = {"dns": [{"_id": "u1", "key": "nas.example.home", "record_type": "A", "value": "192.0.2.10", "enabled": True},
             {"_id": "u2", "key": "printer.example.home", "record_type": "A", "value": "192.0.2.40", "enabled": True},
             {"_id": "u3", "key": "media.example.home", "record_type": "A", "value": "192.0.2.99", "enabled": True},
             {"_id": "u4", "key": "other.example.com", "record_type": "A", "value": "1.2.3.4", "enabled": True},
             {"_id": "u5", "key": "mx.example.home", "record_type": "MX", "value": "mail.example.home", "enabled": True}],
     "pol": [{"id": "p%d" % i, "type": "A_RECORD", "enabled": True, "domain": "h%d.example.home" % i, "ipv4Address": "192.0.2.%d" % (150 + i), "ttlSeconds": 0} for i in range(30)]
            + [{"id": "px1", "type": "A_RECORD", "enabled": True, "domain": "r7515.mgmt.home", "ipv4Address": "198.51.100.1", "ttlSeconds": 0},
               {"id": "px2", "type": "CNAME_RECORD", "enabled": True, "domain": "files.example.home", "targetDomain": "nas.example.home", "ttlSeconds": 0},
               {"id": "px3", "type": "FORWARD_DOMAIN", "enabled": True, "domain": "corp.lan", "ipAddress": "10.0.0.1"}],
     "nets": [{"name": "Default", "purpose": "corporate", "ip_subnet": "192.0.2.1/24", "vlan_enabled": False, "dhcpd_enabled": True, "dhcpd_start": "192.0.2.100", "dhcpd_stop": "192.0.2.199"},
              {"name": "IoT", "purpose": "corporate", "ip_subnet": "192.168.30.1/24", "vlan": "30", "vlan_enabled": True, "dhcpd_enabled": True, "dhcpd_start": "192.168.30.50", "dhcpd_stop": "192.168.30.250"},
              {"name": "WAN", "purpose": "wan"}],
     "sta": [{"mac": "aa:bb:cc:00:00:01", "ip": "192.0.2.10", "hostname": "truenas", "is_wired": True, "use_fixedip": True},
             {"mac": "aa:bb:cc:00:00:02", "ip": "192.0.2.123", "hostname": "phone"},
             {"mac": "aa:bb:cc:00:00:03", "ip": "192.168.30.61", "name": "Thermostat"}],
     "user": [{"mac": "aa:bb:cc:00:00:09", "name": "Camera (offline)", "use_fixedip": True, "fixed_ip": "192.168.30.20"}]}
# the Rack tab's devices: a gateway, a switch and an access point, and the ESXi hosts' management ports on the switch
GW, SW, AP = "f4:e2:c6:00:00:01", "f4:e2:c6:00:00:02", "f4:e2:c6:00:00:03"
S["sta"] += [{"mac": "00:0a:f7:aa:00:%02x" % i, "ip": ip, "hostname": n, "is_wired": True, "sw_mac": SW, "sw_port": port}
             for i, (ip, n, port) in enumerate([("192.0.2.21", "esx-a", 17), ("192.0.2.22", "esx-b", 4), ("192.0.2.23", "esx-c", 7)])]
def _r(mbps, k=.25):        # a rate in bytes a second, jittered
    return int(mbps * (1 + (random.random() - .5) * k) * 1e6 / 8)
def devices():
    if os.path.exists("/tmp/t/fakeunifi.nodev"):
        return []
    sw_ports = []
    for i in range(1, 27):
        busy = {17: (640, 210, 2500), 4: (780, 240, 1000), 7: (.2, .05, 1000) if os.path.exists("/tmp/t/fakeunifi.idle") else (90, 25, 1000), 9: (95, 22, 2500)}.get(i)
        p = {"port_idx": i, "name": "SFP+ %d" % (i - 24) if i > 24 else "Port %d" % i, "up": bool(busy) or i in (1, 2, 25),
             "speed": busy[2] if busy else 10000 if i == 25 else 1000 if i in (1, 2) else 0,
             "tx_bytes-r": _r(busy[0]) if busy else _r(5) if i in (1, 2, 25) else 0, "rx_bytes-r": _r(busy[1]) if busy else 0,
             "poe_enable": i == 9, "port_poe": i <= 16, "is_uplink": i == 25}
        if i == 9:
            p["poe_power"] = "%.2f" % (12.4 + random.random())
        sw_ports.append(p)
    return [
        {"_id": "d1", "mac": GW, "name": "UDM Pro", "model": "UDMPRO", "type": "udm", "state": 1, "uptime": 1209600, "ip": "192.0.2.1",
         "num_sta": 31, "wan1": {"up": True, "speed": 2500, "rx_bytes-r": _r(410), "tx_bytes-r": _r(38)},
         "system-stats": {"cpu": "12.5", "mem": "61.0"},
         "port_table": [{"port_idx": i, "name": "Port %d" % i, "up": i == 11, "speed": 10000 if i == 11 else 0,
                         "tx_bytes-r": _r(1500) if i == 11 else 0, "rx_bytes-r": _r(500) if i == 11 else 0} for i in range(1, 12)]},
        {"_id": "d2", "mac": SW, "name": "USW Pro Max 24", "model": "USPM24P", "type": "usw", "state": 1, "uptime": 1209000, "ip": "192.0.2.2",
         "num_sta": 9, "uplink": {"uplink_mac": GW, "uplink_remote_port": 11, "speed": 10000, "rx_bytes-r": _r(1600), "tx_bytes-r": _r(500)},
         "system-stats": {"cpu": "8", "mem": "40"}, "port_table": sw_ports},
        {"_id": "d4", "mac": "f4:e2:c6:00:00:04", "name": "UniFi Cable Internet", "model": "UCI", "type": "uci", "state": 1,
         "uptime": 900000, "ip": "192.168.100.1"},
        {"_id": "d3", "mac": AP, "name": "U7 Pro", "model": "U7PRO", "type": "uap", "state": 0 if os.path.exists("/tmp/t/fakeunifi.apdown") else 1,
         "uptime": 604800, "ip": "192.0.2.3", "num_sta": 12,
         "uplink": {"uplink_mac": SW, "uplink_remote_port": 9, "speed": 2500, "rx_bytes-r": _r(95), "tx_bytes-r": _r(22)}},
    ]
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, code, obj):
        b = json.dumps(obj).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def go(self):
        p = self.path.split("?")[0]
        if p == "/dump": return self.out(200, S)
        if self.headers.get("X-API-KEY") != KEY: return self.out(401, {"message": "unauthorized"})
        n = int(self.headers.get("Content-Length") or 0); body = json.loads(self.rfile.read(n)) if n else None
        base = "/proxy/network/v2/api/site/default/static-dns"
        if p == base and self.command == "GET": return self.out(200, S["dns"])
        if p == base and self.command == "POST":
            r = dict(body, _id=uuid.uuid4().hex[:8]); S["dns"].append(r); return self.out(200, r)
        if p.startswith(base + "/"):
            rid = p.rsplit("/", 1)[1]; r = next((x for x in S["dns"] if x["_id"] == rid), None)
            if not r: return self.out(404, {"message": "not found"})
            if self.command == "PUT": r.update(body); return self.out(200, r)
            if self.command == "DELETE": S["dns"].remove(r); return self.out(200, {})
        if os.path.exists("/tmp/t/fakeunifi.old") and p.startswith("/proxy/network/integration/"): return self.out(404, {"message": "no"})
        if p.startswith("/proxy/network/integration/v1/sites") and p.count("/") == 5:
            return self.out(200, {"offset": 0, "limit": 200, "count": 1, "totalCount": 1, "data": [{"id": "88f7af54-98f8-306a-a1c7-c9349722b1f6", "internalReference": "default", "name": "Default"}]})
        pol = "/proxy/network/integration/v1/sites/88f7af54-98f8-306a-a1c7-c9349722b1f6/dns/policies"
        if p == pol and self.command == "GET":
            q = dict(x.split("=") for x in (self.path.split("?")[1].split("&") if "?" in self.path else []))
            off, lim = int(q.get("offset", 0)), int(q.get("limit", 25))
            return self.out(200, {"offset": off, "limit": lim, "count": len(S["pol"][off:off+lim]), "totalCount": len(S["pol"]), "data": S["pol"][off:off+lim]})
        if p.startswith(pol) and self.command in ("POST", "PUT") and body.get("type") == "CNAME_RECORD" and any(x.get("type") == "CNAME_RECORD" and x["domain"] == body.get("targetDomain") for x in S["pol"]):
            return self.out(400, {"statusCode": 400, "message": "CNAME record cannot point to another CNAME record"})
        if p == pol and self.command == "POST":
            r = dict(body, id=uuid.uuid4().hex); S["pol"].append(r); return self.out(201, r)
        if p.startswith(pol + "/"):
            rid = p.rsplit("/", 1)[1]; r = next((x for x in S["pol"] if x["id"] == rid), None)
            if not r: return self.out(404, {"message": "not found"})
            if self.command == "PUT": r.clear(); r.update(body, id=rid); return self.out(200, r)
            if self.command == "DELETE": S["pol"].remove(r); self.send_response(204); self.end_headers(); return
        old = "/proxy/network/api/s/default/"
        if p == old + "stat/device": return self.out(200, {"meta": {"rc": "ok"}, "data": devices()})
        if p == old + "stat/sta" and os.path.exists("/tmp/t/fakeunifi.flaky") and random.random() < .5:
            return self.out(200, {"meta": {"rc": "ok"}, "data": [c for c in S["sta"] if not c.get("sw_mac")]})   # quiet clients dropped
        m = {"rest/networkconf": "nets", "stat/sta": "sta", "rest/user": "user"}
        if p.startswith(old) and p[len(old):] in m: return self.out(200, {"meta": {"rc": "ok"}, "data": S[m[p[len(old):]]]})
        if p == "/dump": return self.out(200, S)
        self.out(404, {"message": "no"})
    do_GET = do_POST = do_PUT = do_DELETE = go
http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
