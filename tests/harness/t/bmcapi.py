import json, urllib.request, http.cookiejar, time
B = "http://127.0.0.1:8099"
def sess(u, p):
    cj = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    def api(path, body=None):
        rq = urllib.request.Request(B + path, data=None if body is None else json.dumps(body).encode(), headers={"X-Homelabmgr": "1", "Content-Type": "application/json"})
        try: return json.loads(op.open(rq, timeout=90).read() or b"{}")
        except urllib.error.HTTPError as e: return {"HTTP": e.code, **json.loads(e.read() or b"{}")}
    api("/api/login", {"username": u, "password": p}); return api
a = sess("admin", "correct horse")
hosts = [h["name"] for h in (json.load(open("/tmp/t/www/status.json")).get("vsphere") or {}).get("hosts", [])]
print("esx hosts:", hosts)
for c in a("/api/bmc/config")["servers"]: a("/api/bmc/remove", {"id": c["id"]})
print("test:", a("/api/bmc/test", {"host": "127.0.0.1:8461", "username": "ADMIN", "password": "ADMIN"}))
print("bad pw:", a("/api/bmc/save", {"host": "127.0.0.1:8461", "username": "ADMIN", "password": "x"}))
r1 = a("/api/bmc/save", {"host": "127.0.0.1:8461", "username": "ADMIN", "password": "ADMIN", "link": hosts[1] if len(hosts) > 1 else hosts[0]})
r2 = a("/api/bmc/save", {"label": "Spare Dell", "host": "127.0.0.1:8462", "username": "root", "password": "calvin"})
print("saved:", r1.get("server"), "| password leaked?", "ADMIN\"" in json.dumps(r1) or "calvin" in json.dumps(r2))
print("dup link:", a("/api/bmc/save", {"host": "127.0.0.1:8462", "username": "root", "password": "calvin", "link": r1["server"]["link"]}).get("error"))
time.sleep(1); a("/api/bmc/recheck", {})
st = a("/api/bmc"); print("state:", st["can_power"], [(s["name"], s["power"], s.get("watts")) for s in st["servers"]], "| secrets in state?", "calvin" in json.dumps(st))
mon = a("/api/monitoring"); print("hw alerts:", [(x["title"], x["text"], x["level"]) for x in mon.get("alerts", mon.get("open", [])) if x.get("cat") == "hw"][:6])
# a plain (non-super) user
print("make user:", a("/api/users/create", {"username": "viewer", "password": "viewer pass word"}).get("error", "ok"))
v = sess("viewer", "viewer pass word")
print("viewer state can_power:", v("/api/bmc").get("can_power"), "| viewer power:", v("/api/bmc/power", {"id": r2["server"]["id"], "action": "off"}).get("HTTP"),
      "| viewer save:", v("/api/bmc/save", {"host": "127.0.0.1:8462", "username": "root", "password": "calvin"}).get("HTTP"))
print("power off:", a("/api/bmc/power", {"id": r2["server"]["id"], "action": "shutdown"}))
time.sleep(1); a("/api/bmc/recheck", {}); print("now:", [(s["name"], s["power"]) for s in a("/api/bmc")["servers"]])
print("power on:", a("/api/bmc/power", {"id": r2["server"]["id"], "action": "on"}).get("text"))
print("bad action:", a("/api/bmc/power", {"id": r2["server"]["id"], "action": "explode"}))
print("history:", [h["title"] for h in a("/api/monitoring/history").get("list", [])[:3]] if "list" in a("/api/monitoring/history") else "?")
print(open("/tmp/t/fakebmc-dell.log").read().split()[-4:])
