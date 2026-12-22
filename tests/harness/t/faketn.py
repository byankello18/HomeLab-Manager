import base64, hashlib, json, os, socketserver, ssl, struct, sys, time
PORT = int(sys.argv[1]); NAME = sys.argv[2] if len(sys.argv) > 2 else "nas"
GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC11B65"
now = int(time.time())
D = lambda t: {"$date": t * 1000}
def disk(n, st="ONLINE", err=0): return {"type": "DISK", "disk": n, "status": st, "stats": {"read_errors": 0, "write_errors": 0, "checksum_errors": err}, "children": []}
POOLS = [
 {"name": "tank", "status": "ONLINE", "healthy": True, "size": 32e12, "allocated": 19.6e12, "free": 12.4e12,
  "topology": {"data": [{"type": "RAIDZ2", "status": "ONLINE", "children": [disk(f"sd{c}") for c in "abcdef"]}], "log": [], "cache": [], "spare": [], "special": [], "dedup": []},
  "scan": {"function": "SCRUB", "state": "FINISHED", "start_time": D(now - 9*86400 - 30000), "end_time": D(now - 9*86400), "errors": 0, "percentage": 100}},
 {"name": "fast", "status": "ONLINE", "healthy": True, "size": 1.98e12, "allocated": 0.76e12, "free": 1.22e12,
  "topology": {"data": [{"type": "MIRROR", "status": "ONLINE", "children": [disk("nvme0n1"), disk("nvme1n1")]}]},
  "scan": {"function": "SCRUB", "state": "FINISHED", "end_time": D(now - 2*86400), "errors": 0}},
]
if NAME == "nas2":
    POOLS = [{"name": "backup", "status": "DEGRADED", "healthy": False, "size": 16e12, "allocated": 13.9e12, "free": 2.1e12,
              "topology": {"data": [{"type": "MIRROR", "status": "DEGRADED", "children": [disk("sda"), disk("sdb", "FAULTED", 12)]}]},
              "scan": {"function": "RESILVER", "state": "SCANNING", "start_time": D(now - 3600), "end_time": None, "errors": 0, "percentage": 42.5}}]
DISKS = [{"name": n, "model": "WDC WD80EFZZ" if n.startswith("sd") else "Samsung 990 PRO 2TB", "serial": "S" + n, "size": 8e12 if n.startswith("sd") else 2e12, "type": "HDD" if n.startswith("sd") else "SSD"} for n in (["sda","sdb","sdc","sdd","sde","sdf","nvme0n1","nvme1n1","sdg","mmcblk0","mmcblk0boot0","mmcblk0boot1","averyveryverylongdiskname0"] if NAME in ("nas", "main-nas") else ["sda", "sdb"])]
TEMPS = {"sda": 36, "sdb": 37, "sdc": 38, "sdd": 41, "sde": 39, "sdf": 37, "nvme0n1": 44, "nvme1n1": 46, "sdg": 33}
ALERTS = [{"level": "WARNING", "formatted": "Device: /dev/sdc [SAT], 8 Currently unreadable (pending) sectors.", "dismissed": False, "datetime": D(now - 3*86400)},
          {"level": "INFO", "formatted": "An update is available", "dismissed": False},
          {"level": "ERROR", "formatted": "Cloud Sync Task <i>photos to B2</i> failed.", "dismissed": False, "datetime": D(now - 86400)}] if NAME == "nas" else \
         [{"level": "CRITICAL", "formatted": "Pool backup state is DEGRADED: One or more devices are faulted.", "dismissed": False}]
METHODS = {
 "system.info": {"hostname": NAME, "version": "25.10.1", "uptime_seconds": 18*86400 + 3600, "system_product": "Super Server", "physmem": 68719476736},
 "disk.temperatures": TEMPS, "disk.query": DISKS, "pool.query": POOLS, "pool.dataset.query": [
   {"id": "tank", "name": "tank", "pool": "tank", "used": {"parsed": 13.07e12, "rawvalue": "13070000000000"}, "available": {"parsed": 7.95e12, "rawvalue": "7950000000000"}},
   {"id": "fast", "name": "fast", "pool": "fast", "used": {"parsed": 0.76e12, "rawvalue": "760000000000"}, "available": {"parsed": 1.16e12, "rawvalue": "1160000000000"}}], "alert.list": ALERTS,
 "pool.snapshottask.query": [{"dataset": "tank", "enabled": True, "lifetime_value": 2, "lifetime_unit": "WEEK", "state": {"state": "FINISHED", "datetime": D(now - 720)}}],
 "replication.query": [{"name": "tank/media → backup", "target_dataset": "backup/media", "enabled": True, "state": {"state": "FINISHED", "datetime": D(now - 7200)}}],
 "cloudsync.query": [{"description": "photos to B2", "direction": "PUSH", "enabled": True, "job": {"state": "FAILED", "time_finished": D(now - 86400), "error": "Authorization failed: bad application key"}}],
 "sharing.smb.query": [{"name": "media", "path": "/mnt/tank/media", "enabled": True}, {"name": "backups", "path": "/mnt/tank/backups", "enabled": True}],
 "interface.query": [{"name": "enp3s0", "type": "PHYSICAL", "aliases": [{"type": "INET", "address": "192.168.1.50"}]}, {"name": "enp4s0", "type": "PHYSICAL", "aliases": []}],
 "sharing.nfs.query": [{"path": "/mnt/tank/vmstore", "enabled": True}],
}
class H(socketserver.StreamRequestHandler):
    def send(self, obj):
        p = json.dumps(obj).encode(); n = len(p)
        h = bytes([0x81]) + (bytes([n]) if n < 126 else bytes([126]) + struct.pack(">H", n) if n < 65536 else bytes([127]) + struct.pack(">Q", n))
        self.wfile.write(h + p); self.wfile.flush()
    def frame(self):
        b1, b2 = self.rfile.read(2); n = b2 & 0x7f
        if n == 126: n = struct.unpack(">H", self.rfile.read(2))[0]
        elif n == 127: n = struct.unpack(">Q", self.rfile.read(8))[0]
        m = self.rfile.read(4); d = self.rfile.read(n)
        return b1 & 0x0f, bytes(c ^ m[i % 4] for i, c in enumerate(d))
    def handle(self):
        req = b""
        while not req.endswith(b"\r\n\r\n"): req += self.rfile.read(1)
        lines = req.decode().split("\r\n")
        if not lines[0].startswith("GET /api/current"):
            self.wfile.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n"); return
        key = next(l.split(":", 1)[1].strip() for l in lines if l.lower().startswith("sec-websocket-key"))
        acc = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        self.wfile.write(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n".encode())
        authed = False
        while True:
            op, d = self.frame()
            if op == 8: return
            m = json.loads(d); meth = m["method"]; mid = m["id"]
            self.send({"jsonrpc": "2.0", "method": "collection_update", "params": {"msg": "noise"}})   # an event to skip
            if meth == "auth.login_ex":
                p0 = m["params"][0]
                full = p0["api_key"] == "1-fullkey" and p0["username"] == "shut"
                ok = full or (p0["api_key"] == "1-goodkey" and p0["username"] == "admin")
                authed = ok; self.role = "FULL_ADMIN" if full else "READONLY_ADMIN"; self.user = p0["username"]; self.send({"jsonrpc": "2.0", "id": mid, "result": {"response_type": "SUCCESS" if ok else "AUTH_ERR"}}); continue
            if meth == "auth.login_with_api_key":
                authed = m["params"][0] == "1-goodkey"; self.send({"jsonrpc": "2.0", "id": mid, "result": authed}); continue
            if not authed: self.send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32001, "message": "Not authenticated"}}); continue
            if meth == "auth.me":
                self.send({"jsonrpc": "2.0", "id": mid, "result": {"pw_name": getattr(self, "user", "admin"), "privilege": {"roles": {"$set": [getattr(self, "role", "READONLY_ADMIN")]}}}}); continue
            if meth == "system.shutdown":
                if getattr(self, "role", "") != "FULL_ADMIN":
                    self.send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32001, "message": "Not authorized", "data": {"reason": "[EPERM] Not authorized"}}}); continue
                open("/tmp/t/tn-shutdown.log", "a").write(f"{PORT} {m['params']}\n")
                self.send({"jsonrpc": "2.0", "id": mid, "result": 41}); time.sleep(0.5); os._exit(0)
            if meth == "reporting.netdata_get_data":
                import math, random
                res = []; n0 = int(time.time()) // 60 * 60
                q = m["params"][1] if len(m["params"]) > 1 and isinstance(m["params"][1], dict) else {}
                e0 = min(n0, int(q.get("end") or n0)) // 60 * 60; s0 = int(q.get("start") or e0 - 86400)
                for g in m["params"][0]:
                    rnd = random.Random(str(g)); rows = []
                    for i in range((e0 - s0) // 60, 0, -1):
                        t = e0 - i * 60; w = math.sin(t / 7200)
                        if g["name"] == "cpu": rows.append([t, round(8 + 5 * w + rnd.uniform(0, 4) + (40 if 600 < i < 640 else 0), 2)])
                        elif g["name"] == "disk": rows.append([t, round(max(0, 9000 + 6000 * w + rnd.uniform(0, 3000) + (90000 if 300 < i < 330 else 0)), 1), round(3000 + rnd.uniform(0, 2000), 1)])
                        elif g["name"] == "interface": rows.append([t, round(40000 + 30000 * w + rnd.uniform(0, 9000)), -round(12000 + rnd.uniform(0, 5000))])
                    leg = {"cpu": ["time", "cpu"], "disk": ["time", "reads", "writes"], "interface": ["time", "received", "sent"]}[g["name"]]
                    res.append({"name": g["name"], "identifier": g.get("identifier"), "data": rows, "legend": leg, "start": n0 - 86400, "end": n0, "aggregations": {}})
                self.send({"jsonrpc": "2.0", "id": mid, "result": res}); continue
            if meth not in METHODS: self.send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "Method does not exist", "data": {"reason": f"[ENOMETHOD] Method {meth!r} not found"}}}); continue
            self.send({"jsonrpc": "2.0", "id": mid, "result": METHODS[meth]})
class S(socketserver.ThreadingTCPServer):
    allow_reuse_address = True; daemon_threads = True
    def get_request(self):
        s, a = super().get_request()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain("/tmp/t/tn.crt", "/tmp/t/tn.key")
        return ctx.wrap_socket(s, server_side=True), a
S(("127.0.0.1", PORT), H).serve_forever()
