import urllib.request, json, time
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
def req(path, body=None):
    r = urllib.request.Request("http://127.0.0.1:8088" + path, data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET", headers={"Content-Type": "application/json", "X-Homelabmgr": "1", "X-Real-IP": "1.2.3.4"})
    try:
        with op.open(r) as f: return f.status, json.loads(f.read() or b"{}")
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
def wait(j):
    jid = j["job"]["id"]
    while True:
        time.sleep(1); s, d = req(f"/api/jobs/{jid}")
        if d["job"]["phase"] == "done": return d["job"]["status"], d["job"].get("summary"), d["text"][-300:]
print("no header:", urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8088/api/me")).read())
print("login:", req("/api/login", {"username": "admin", "password": "correct horse"})[0])
req("/api/recheck", {}); time.sleep(10)
st = req("/api/status")[1]
print("outdated:", [(h["host"], h.get("setup_outdated"), h.get("agent_version")) for h in st["hosts"]])
for path, body in [("/api/action", {"host": "jf.lan", "action": "refresh"}),
                   ("/api/hosts/setup", {"host": "vm1.lan", "credential_id": "606071950e680624"}),
                   ("/api/hosts/setup", {"host": "win01.example.home", "credential_id": "ebdebd5c7ebeaeae"}),
                   ("/api/apply-defaults", {"host": "failvm.lan"}),
                   ("/api/docker", {"host": "vm1.lan", "action": "restart", "containers": ["web"]})]:
    s, j = req(path, body)
    print(path, body.get("host"), s, wait(j)[:2] if s == 202 else j)
print("collect alias gone:", req("/api/collect", {})[0], "| migrate gone:", req("/api/hosts/migrate")[0])
print("old header:", urllib.request.urlopen.__name__ and req.__name__)
