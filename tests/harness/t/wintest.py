import json, urllib.request, http.cookiejar, time, sys
cj = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
def call(path, body=None):
    req = urllib.request.Request("http://127.0.0.1:8088"+path, data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET", headers={"Content-Type":"application/json","X-Homelabmgr":"1","X-Real-IP":"1.2.3.4"})
    try: r = op.open(req); return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
print(call("/api/login", {"username":"admin","password":"correct horse"})[0])
for h in sys.argv[1:]:
    c, j = call("/api/hosts", {"host": h, "port": 22, "username": "Administrator", "password": "hunter2", "name": h.upper(), "apply_defaults": True})
    print(h, c, j)
    jid = (j.get("job") or j)["id"]
    while True:
        time.sleep(1); c, s = call(f"/api/jobs/{jid}")
        if s["job"].get("state") != "running" and s["job"].get("phase") != "running": break
    print(s["job"]); print(s["text"][-1800:])
_, st = call("/api/status")
for h in st["hosts"]:
    if h["host"].startswith("win"): print(h["host"], h.get("os_family"), h.get("ok"), h.get("total"), h.get("error"))
print("action:", call("/api/action", {"host": "win01.example.home", "action": "upgrade"}))
print("defaults:", call("/api/apply-defaults", {"host": "win01.example.home"}))
print(json.load(open("/tmp/t/state/hosts.json")))
