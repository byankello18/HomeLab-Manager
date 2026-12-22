import urllib.request, json, time
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
def req(path, body=None):
    r = urllib.request.Request("http://127.0.0.1:8088" + path, data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET", headers={"Content-Type": "application/json", "X-Homelabmgr": "1", "X-Real-IP": "1.2.3.4"})
    try:
        with op.open(r) as f: return f.status, json.loads(f.read() or b"{}")
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
def settle():
    for _ in range(40):
        time.sleep(0.5); st = req("/api/sites")[1]
        if st["apply"]["state"] not in ("queued", "running"): return st
    return st
req("/api/login", {"username": "admin", "password": "correct horse"})
print("detect http:", req("/api/sites/detect", {"host": "127.0.0.1", "port": 18096})[1])
print("detect https:", req("/api/sites/detect", {"host": "127.0.0.1", "port": 18443})[1])
print("detect none:", req("/api/sites/detect", {"host": "127.0.0.1", "port": 18999})[1])
print("detect bad name:", req("/api/sites/detect", {"host": "nope.invalid", "port": 80})[1])
st = req("/api/sites")[1]; print("empty:", {k: st[k] for k in ("sites", "app", "domains", "vm", "apply", "pending", "can_change")})
for body in [{"name": "jellyfin.example.home", "host": "127.0.0.1", "port": 18096},
             {"name": "unifi.other.lan", "host": "localhost", "port": 18443, "https": True},
             {"name": "evil.example.com", "host": "127.0.0.1", "port": 80},
             {"name": "linuxdash.example.home", "host": "127.0.0.1", "port": 80},
             {"name": "jellyfin.example.home", "host": "127.0.0.1", "port": 1},
             {"name": "x.example.home", "host": "nope.invalid", "port": 80},
             {"name": "y.example.home", "host": "127.0.0.1", "port": 70000}]:
    s, j = req("/api/sites/save", {"site": body}); print("save", body["name"], s, j.get("error"))
st = settle(); print("applied:", st["apply"], "| pending:", st["pending"])
print("list:", [(x["name"], x["port"], x["https"], x["enabled"], x["up"]) for x in st["sites"]])
jid = st["sites"][0]["id"]
print("edit:", req("/api/sites/save", {"site": {"id": jid, "name": "jf.example.home", "host": "127.0.0.1", "port": 18096}})[0])
print("toggle:", req("/api/sites/enable", {"id": st["sites"][1]["id"], "enabled": False})[0])
st = settle(); print("after:", [(x["name"], x["enabled"]) for x in st["sites"]], st["apply"].get("active"))
print("delete:", req("/api/sites/delete", {"id": jid})[0], "| bad id:", req("/api/sites/delete", {"id": "zzz"}))
st = settle(); print("final:", [x["name"] for x in st["sites"]], st["apply"].get("active"), "pending:", st["pending"])
