# A fake Proxmox VE API over HTTPS. python3 fakepve.py 8006 cluster   (three nodes, one offline)
#                                    python3 fakepve.py 8007 solo      (a standalone node)
# Token: homelabmgr@pve!dashboard = 11111111-2222-3333-4444-555555555555
# State (guest power, snapshots) lives in /tmp/t/pve-<mode>.json so tests can change it; delete it to start over.
import json, os, re, ssl, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

PORT, MODE = int(sys.argv[1]), sys.argv[2]
BIND = sys.argv[3] if len(sys.argv) > 3 else "127.0.0.1"         # another node of the same cluster: 127.0.0.2, ...
NODE_IP = {"pve-a": "127.0.0.1", "pve-b": "127.0.0.2", "pve-c": "127.0.0.3", "pve-solo": "127.0.0.1"}
AUTH = "PVEAPIToken=homelabmgr@pve!dashboard=11111111-2222-3333-4444-555555555555"
STATE = f"/tmp/t/pve-{MODE}.json"
G = 1 << 30
lock = threading.Lock()


def initial():
    if MODE == "solo":
        return {"cluster": None, "nodes": {"pve-solo": True},
                "guests": [
                    {"vmid": 200, "name": "pihole", "type": "lxc", "node": "pve-solo", "status": "running", "maxcpu": 1, "maxmem": G // 2, "maxdisk": 4 * G, "ip": "192.168.1.53", "onboot": 1, "snaps": []},
                    {"vmid": 201, "name": "test-vm", "type": "qemu", "node": "pve-solo", "status": "stopped", "maxcpu": 2, "maxmem": 2 * G, "maxdisk": 32 * G, "onboot": 0, "snaps": []}],
                "storage": [{"storage": "local-lvm", "node": "pve-solo", "used": 30 * G, "total": 200 * G, "type": "lvmthin", "shared": 0}]}
    return {"cluster": "homelab", "nodes": {"pve-a": True, "pve-b": True, "pve-c": False},
            "guests": [
                {"vmid": 100, "name": "homeassistant", "type": "qemu", "node": "pve-a", "status": "running", "maxcpu": 2, "maxmem": 4 * G, "maxdisk": 32 * G, "ip": "192.168.1.40", "agent": True, "onboot": 1, "tags": "prod;iot",
                 "snaps": [{"name": "before-upgrade", "snaptime": int(time.time()) - 20 * 86400, "description": "before 2026.12"}]},
                {"vmid": 101, "name": "jf.lan", "type": "lxc", "node": "pve-a", "status": "running", "maxcpu": 4, "maxmem": 8 * G, "maxdisk": 64 * G, "ip": "192.168.1.41", "onboot": 1, "snaps": []},
                {"vmid": 102, "name": "nextcloud", "type": "lxc", "node": "pve-b", "status": "running", "maxcpu": 2, "maxmem": 2 * G, "maxdisk": 100 * G, "ip": "192.168.1.42", "onboot": 1, "snaps": []},
                {"vmid": 103, "name": "windows-test", "type": "qemu", "node": "pve-b", "status": "stopped", "maxcpu": 4, "maxmem": 8 * G, "maxdisk": 80 * G, "onboot": 0, "snaps": []},
                {"vmid": 104, "name": "unifi", "type": "lxc", "node": "pve-b", "status": "stopped", "maxcpu": 1, "maxmem": G, "maxdisk": 8 * G, "onboot": 1, "snaps": []},
                {"vmid": 105, "name": "frigate", "type": "qemu", "node": "pve-c", "status": "unknown", "maxcpu": 4, "maxmem": 8 * G, "maxdisk": 64 * G, "onboot": 1, "snaps": []},
                {"vmid": 9000, "name": "debian-template", "type": "qemu", "node": "pve-a", "status": "stopped", "template": 1, "maxcpu": 1, "maxmem": G, "maxdisk": 8 * G, "snaps": []}],
            "storage": [
                {"storage": "local-lvm", "node": "pve-a", "used": 60 * G, "total": 400 * G, "type": "lvmthin", "shared": 0},
                {"storage": "local-lvm", "node": "pve-b", "used": 340 * G, "total": 400 * G, "type": "lvmthin", "shared": 0},
                {"storage": "nas-nfs", "node": "pve-a", "used": 870 * G, "total": 1000 * G, "type": "nfs", "shared": 1},
                {"storage": "nas-nfs", "node": "pve-b", "used": 870 * G, "total": 1000 * G, "type": "nfs", "shared": 1},
                {"storage": "backups", "node": "pve-a", "used": 0, "total": 0, "type": "pbs", "shared": 1, "status": "unknown"}]}


def load():
    if os.path.exists(STATE):
        try:
            return json.load(open(STATE))
        except ValueError:
            pass
    s = initial()
    json.dump(s, open(STATE, "w"))
    return s


def save(s):
    json.dump(s, open(STATE, "w"))


def resources(s):
    out = []
    for n, up in s["nodes"].items():
        out.append({"type": "node", "node": n, "id": f"node/{n}", "status": "online" if up else "offline",
                    **({"cpu": 0.12 if n != "pve-b" else 0.47, "maxcpu": 4, "mem": 9 * G if n != "pve-b" else 14 * G, "maxmem": 16 * G,
                        "disk": 8 * G, "maxdisk": 60 * G, "uptime": 864000} if up else {})})
    for g in s["guests"]:
        run = g["status"] == "running"
        out.append({"type": g["type"], "vmid": g["vmid"], "name": g["name"], "node": g["node"], "status": g["status"],
                    "id": f"{g['type']}/{g['vmid']}", "maxcpu": g["maxcpu"], "maxmem": g["maxmem"], "maxdisk": g["maxdisk"],
                    "cpu": 0.08 if run else 0, "mem": int(g["maxmem"] * 0.45) if run else 0, "disk": int(g["maxdisk"] * 0.3),
                    "uptime": 3600 * 30 if run else 0, "template": g.get("template", 0), "tags": g.get("tags", ""),
                    **({"lock": g["lock"]} if g.get("lock") else {})})
    for st in s["storage"]:
        out.append({"type": "storage", "storage": st["storage"], "node": st["node"], "id": f"storage/{st['node']}/{st['storage']}",
                    "status": st.get("status", "available"), "disk": st["used"], "maxdisk": st["total"], "plugintype": st["type"],
                    "shared": st["shared"], "content": "images,rootdir"})
    return out


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, code, data=None, message=None):
        b = json.dumps({"data": data} if message is None else {"data": None, "message": message}).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def guest(self, s, node, kind, vmid):
        return next((g for g in s["guests"] if g["node"] == node and g["type"] == kind and str(g["vmid"]) == str(vmid)), None)

    def handle_req(self, method):
        if self.headers.get("Authorization") != AUTH:
            return self.out(401, message="authentication failure")
        u = urlparse(self.path)
        p = u.path[len("/api2/json"):] if u.path.startswith("/api2/json") else None
        if p is None:
            return self.out(404, message="not found")
        n = int(self.headers.get("Content-Length") or 0)
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(n).decode()).items()} if n else {}
        with lock:
            s = load()
            if p == "/version":
                return self.out(200, {"version": "8.3.2", "release": "8.3"})
            blind = os.path.exists("/tmp/t/pve-deny") and "ALL" in open("/tmp/t/pve-deny").read().split()
            if p == "/cluster/resources":
                if blind:           # a token with Privilege Separation on and no permissions of its own
                    return self.out(200, [{"type": "node", "node": n, "id": f"node/{n}", "status": "online" if up else "offline"} for n, up in s["nodes"].items()])
                return self.out(200, resources(s))
            if p == "/cluster/status":
                if not s["cluster"]:
                    return self.out(200, [{"type": "node", "name": list(s["nodes"])[0], "online": 1, "local": 1, "ip": "127.0.0.1"}])
                return self.out(200, [{"type": "cluster", "name": s["cluster"], "quorate": 1, "nodes": len(s["nodes"])}]
                                + [{"type": "node", "name": k, "online": int(v), "ip": NODE_IP.get(k, ""), **({"local": 1} if NODE_IP.get(k) == BIND else {})} for k, v in s["nodes"].items()])
            if p == "/access/permissions":
                path = parse_qs(u.query).get("path", ["/"])[0]
                deny = set(os.environ.get("FAKEPVE_DENY", "").split(",")) - {""}     # e.g. VM.PowerMgmt
                privs = {"Sys.Audit": 1, "VM.Audit": 1, "Datastore.Audit": 1, "VM.GuestAgent.Audit": 1, "VM.PowerMgmt": 1,
                         "VM.Snapshot": 1, "VM.Snapshot.Rollback": 1, "Sys.PowerMgmt": 1}
                if os.path.exists("/tmp/t/pve-deny"):
                    deny |= set(open("/tmp/t/pve-deny").read().split())
                return self.out(200, {} if blind else {path: {k: v for k, v in privs.items() if k not in deny}})
            m = re.match(r"^/nodes/([^/]+)/status$", p)
            if m and method == "POST":
                n_ = m.group(1)
                if not s["nodes"].get(n_):
                    return self.out(595, message="no route to host")
                if form.get("command") == "shutdown":
                    s["nodes"][n_] = False
                    for g in s["guests"]:
                        if g["node"] == n_:
                            g["status"] = "unknown"
                    save(s)
                    open("/tmp/t/pve-actions.log", "a").write(f"{MODE} node {n_} shutdown\n")
                    return self.out(200, None)
            if m:
                if not s["nodes"].get(m.group(1)):
                    return self.out(595, message="no route to host")
                return self.out(200, {"cpuinfo": {"model": "Intel(R) N150", "sockets": 1, "cores": 4, "cpus": 4},
                                      "pveversion": "pve-manager/8.3.2/3e76eec21c4a14a7", "current-kernel": {"release": "6.8.12-5-pve"},
                                      "loadavg": ["0.31", "0.42", "0.40"], "swap": {"used": 0, "total": 8 * G}})
            m = re.match(r"^/nodes/([^/]+)(?:/(qemu|lxc)/(\d+))?/rrddata$", p)
            if m:                   # smooth made-up readings: hour = one a minute, day = one per 30 minutes
                import math
                tf = parse_qs(u.query).get("timeframe", ["hour"])[0]
                step = 60 if tf == "hour" else 1800
                seed = sum(map(ord, m.group(1) + str(m.group(3) or "")))
                now_ = int(time.time()) // step * step
                rows = []
                for i in range(70):
                    t = now_ - (69 - i) * step
                    w = math.sin((t / 3600 + seed) / 3.0)
                    c, me, ne = 0.15 + 0.1 * w, 0.5 + 0.15 * math.sin((t / 3600 + seed) / 5.0), 2e5 * (1.5 + w)
                    rows.append({"time": t, "cpu": c, "netin": ne, "netout": ne / 2,
                                 **({"memused": me * 16 * G, "memtotal": 16 * G} if not m.group(2) else {"mem": me * G, "maxmem": 2 * G})})
                return self.out(200, rows)
            # backups: two jobs on nas-nfs, the backups on it, and a failed backup task on pve-b with its log
            if p == "/cluster/backup":
                if MODE != "cluster":
                    return self.out(200, [])
                day = 86400
                return self.out(200, [
                    {"id": "backup-nightly", "comment": "Nightly", "schedule": "02:00", "storage": "nas-nfs", "vmid": "100,101,102", "enabled": 1,
                     "next-run": (int(time.time()) // day + 1) * day + 7200},
                    {"id": "backup-weekly", "comment": "Weekly (all)", "schedule": "sun 03:00", "storage": "nas-nfs", "all": 1, "exclude": "102,105", "enabled": 1}])
            m = re.match(r"^/nodes/([^/]+)/storage/([^/]+)/content$", p)
            if m:
                if MODE != "cluster" or m.group(2) != "nas-nfs":
                    return self.out(200, [])
                now_, day, out = int(time.time()), 86400, []
                base = now_ // day * day + 7200 - (day if now_ % day < 7200 else 0)      # the last 02:00
                for i in range(14):
                    t = base - i * day
                    for vmid in (100, 101, 102):
                        if (vmid == 101 and i == 2) or (vmid == 102 and i < 5):
                            continue                  # 101 missed one night; 102 stopped five days ago
                        out.append({"volid": f"nas-nfs:backup/vzdump-{vmid}-{t}.vma.zst", "vmid": vmid, "ctime": t, "size": 2 * G, "content": "backup"})
                    if i in (0, 7):
                        out.append({"volid": f"nas-nfs:backup/vzdump-qemu-103-{t + 3600}.vma.zst", "vmid": 103, "ctime": t + 3600, "size": 9 * G, "content": "backup"})
                return self.out(200, out)
            m = re.match(r"^/nodes/([^/]+)/tasks$", p)
            if m and "vzdump" in u.query:
                if MODE != "cluster" or m.group(1) != "pve-b":
                    return self.out(200, [])
                t = int(time.time()) - 1800
                return self.out(200, [{"upid": f"UPID:pve-b:00001234:0000ABCD:{t:08X}:vzdump::root@pam:", "node": "pve-b", "type": "vzdump",
                                       "starttime": t, "endtime": t + 300, "status": "job errors", "id": "", "user": "root@pam"}])
            m = re.match(r"^/nodes/([^/]+)/tasks/([^/]+)/log$", p)
            if m and "vzdump" in m.group(2):
                return self.out(200, [{"n": i + 1, "t": x} for i, x in enumerate([
                    "INFO: starting new backup job: vzdump 102 103 104 --storage nas-nfs --mode snapshot",
                    "INFO: Starting Backup of VM 102 (lxc)",
                    "ERROR: Backup of VM 102 failed - unable to create temporary directory '/mnt/pve/nas-nfs/dump/vzdump-lxc-102.tmp' - No space left on device",
                    "INFO: Starting Backup of VM 103 (qemu)", "INFO: Finished Backup of VM 103 (00:04:10)",
                    "INFO: Backup job finished with errors", "TASK ERROR: job errors"])])
            m = re.match(r"^/nodes/([^/]+)/apt/update$", p)
            if m:                   # pve-a has updates (a new Proxmox VE and kernel); pve-solo's token can't list them
                if MODE == "solo":
                    return self.out(403, message="Permission check failed (/nodes/pve-solo, Sys.Modify)")
                if m.group(1) != "pve-a":
                    return self.out(200, [])
                return self.out(200, [
                    {"Package": "pve-manager", "OldVersion": "8.3.2", "Version": "8.3.5", "Origin": "Proxmox", "Title": "Proxmox VE Manager"},
                    {"Package": "proxmox-kernel-6.8", "OldVersion": "6.8.12-4", "Version": "6.8.12-8", "Origin": "Proxmox", "Title": "Latest Proxmox Kernel"},
                    {"Package": "libpve-common-perl", "OldVersion": "8.2.9", "Version": "8.3.1", "Origin": "Proxmox", "Title": ""},
                    {"Package": "openssl", "OldVersion": "3.0.15-1~deb12u1", "Version": "3.0.16-1~deb12u1", "Origin": "Debian", "Title": ""}])
            m = re.match(r"^/nodes/([^/]+)/(dns|services|network)$", p)
            if m:
                if m.group(2) == "dns":
                    return self.out(200, {"dns1": "192.168.1.10", "dns2": "192.168.1.11", "search": "example.lan"})
                if m.group(2) == "services":
                    return self.out(200, [{"name": "sshd", "state": "running", "unit-state": "enabled"},
                                          {"name": "chrony", "state": "running", "unit-state": "enabled"},
                                          {"name": "pveproxy", "state": "running"}])
                return self.out(200, [{"iface": "nic0", "type": "eth", "active": 1}, {"iface": "nic1", "type": "eth", "active": 0},
                                      {"iface": "vmbr0", "type": "bridge", "active": 1, "bridge_ports": "nic0", "cidr": NODE_IP.get(m.group(1), "127.0.0.1") + "/24"}])
            m = re.match(r"^/nodes/([^/]+)/(qemu|lxc)/(\d+)(/.*)?$", p)
            if m:
                g = self.guest(s, m.group(1), m.group(2), m.group(3))
                rest = m.group(4) or ""
                if not g:
                    return self.out(500, message=f"Configuration file 'nodes/{m.group(1)}/{m.group(2)}/{m.group(3)}.conf' does not exist")
                if rest == "/interfaces" and g["type"] == "lxc":
                    return self.out(200, [{"name": "lo", "inet": "127.0.0.1/8"}] + ([{"name": "eth0", "inet": g["ip"] + "/24"}] if g.get("ip") and g["status"] == "running" else []))
                if rest == "/agent/network-get-interfaces":
                    if not g.get("agent") or g["status"] != "running":
                        return self.out(500, message=f"QEMU guest agent is not running")
                    return self.out(200, {"result": [{"name": "lo", "ip-addresses": [{"ip-address": "127.0.0.1", "ip-address-type": "ipv4"}]},
                                                     {"name": "ens18", "ip-addresses": [{"ip-address": g["ip"], "ip-address-type": "ipv4"}]}]})
                if rest == "/config":
                    lxc = g["type"] == "lxc"
                    return self.out(200, {"onboot": g.get("onboot", 0), "name": g["name"], "digest": "abc", "cores": g["maxcpu"],
                                          "ostype": "debian" if lxc else ("win11" if "windows" in g["name"] else "l26"),
                                          **({"hostname": g["name"].split(".")[0]} if lxc else {"agent": "1" if g.get("agent") else "0"})})
                if rest == "/status/current":
                    return self.out(200, {"status": g["status"], "vmid": g["vmid"]})
                m2 = re.match(r"^/status/(start|shutdown|stop|reboot)$", rest)
                if m2 and method == "POST":
                    act = m2.group(1)
                    if not s["nodes"].get(g["node"]):
                        return self.out(595, message="no route to host")
                    if not (act == "shutdown" and os.path.exists(f"/tmp/t/pve-stubborn-{g['vmid']}")):     # a guest that ignores shutdown
                        g["status"] = "running" if act in ("start", "reboot") else "stopped"
                    save(s)
                    open("/tmp/t/pve-actions.log", "a").write(f"{MODE} {g['node']} {g['type']} {g['vmid']} {act} {json.dumps(form)}\n")
                    return self.out(200, f"UPID:{g['node']}:0001:{act}:{g['vmid']}:root@pam:")
                if rest == "/snapshot" and method == "GET":
                    return self.out(200, [{"name": x["name"], "snaptime": x["snaptime"], "description": x.get("description", ""),
                                           "parent": (g["snaps"][i - 1]["name"] if i else None)} for i, x in enumerate(g["snaps"])]
                                    + [{"name": "current", "description": "You are here!", "parent": g["snaps"][-1]["name"] if g["snaps"] else None}])
                if rest == "/snapshot" and method == "POST":
                    if any(x["name"] == form.get("snapname") for x in g["snaps"]):
                        return self.out(500, message=f"snapshot name '{form.get('snapname')}' already used")
                    g["snaps"].append({"name": form["snapname"], "snaptime": int(time.time()), "description": form.get("description", ""),
                                       "vmstate": form.get("vmstate") == "1"})
                    save(s)
                    open("/tmp/t/pve-actions.log", "a").write(f"{MODE} {g['node']} {g['type']} {g['vmid']} snapshot {json.dumps(form)}\n")
                    return self.out(200, f"UPID:{g['node']}:0002:snapshot:{g['vmid']}:root@pam:")
                m2 = re.match(r"^/snapshot/([^/]+)(/rollback)?$", rest)
                if m2:
                    name = m2.group(1)
                    if not any(x["name"] == name for x in g["snaps"]):
                        return self.out(500, message=f"snapshot '{name}' does not exist")
                    if m2.group(2) and method == "POST":
                        open("/tmp/t/pve-actions.log", "a").write(f"{MODE} {g['node']} {g['type']} {g['vmid']} rollback {name}\n")
                        return self.out(200, f"UPID:{g['node']}:0003:rollback:{g['vmid']}:root@pam:")
                    if method == "DELETE":
                        g["snaps"] = [x for x in g["snaps"] if x["name"] != name]
                        save(s)
                        open("/tmp/t/pve-actions.log", "a").write(f"{MODE} {g['node']} {g['type']} {g['vmid']} delsnapshot {name}\n")
                        return self.out(200, f"UPID:{g['node']}:0004:delsnapshot:{g['vmid']}:root@pam:")
            m = re.match(r"^/nodes/([^/]+)/tasks/([^/]+)/status$", p)
            if m:
                return self.out(200, {"status": "stopped", "exitstatus": "OK"})
            m = re.match(r"^/nodes/([^/]+)/status$", p)
        return self.out(501, message=f"Method '{method} {p}' not implemented")

    def do_GET(self):
        self.handle_req("GET")

    def do_POST(self):
        self.handle_req("POST")

    def do_DELETE(self):
        self.handle_req("DELETE")


srv = ThreadingHTTPServer((BIND, PORT), H)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain("/tmp/t/tn.crt", "/tmp/t/tn.key")
srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
srv.serve_forever()
