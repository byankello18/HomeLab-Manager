import urllib.request, json, time
CK = {}
def req(path, body=None):
    h = {"Content-Type": "application/json", "X-Homelabmgr": "1", "X-Real-IP": "1.2.3.4"}
    if CK: h["Cookie"] = CK["c"]
    r = urllib.request.Request("http://127.0.0.1:8088" + path, data=json.dumps(body).encode() if body is not None else None,
                               method="POST" if body is not None else "GET", headers=h)
    try:
        with urllib.request.urlopen(r) as f:
            if "Set-Cookie" in f.headers: CK["c"] = f.headers["Set-Cookie"].split(";")[0]
            return f.status, json.loads(f.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read())
req("/api/login", {"username": "admin", "password": "correct horse"})
print("recheck:", req("/api/recheck", {})); time.sleep(12)
st = req("/api/status")[1]
print("before:", [(h["host"], h.get("account"), h.get("old_account"), h.get("ok")) for h in st["hosts"]])
print("migrate state:", req("/api/hosts/migrate")[1])
print("bad cred:", req("/api/hosts/migrate", {"linux_credential_id": "ebdebd5c7ebeaeae"}))
print("start:", req("/api/hosts/migrate", {"linux_credential_id": "606071950e680624", "windows_credential_id": "ebdebd5c7ebeaeae"}))
print("again:", req("/api/hosts/migrate", {"linux_credential_id": "606071950e680624"}))
for _ in range(90):
    time.sleep(2); m = req("/api/hosts/migrate")[1]
    if not m["running"]: break
print("after:", json.dumps(m))
print("hosts.json:", [(h["host"], h.get("user")) for h in json.load(open("/tmp/t/state/hosts.json"))])
st = req("/api/status")[1]
print("status:", [(h["host"], h.get("account"), h.get("old_account"), h.get("ok"), h.get("agent_version"), h.get("error")) for h in st["hosts"]])
s, j = req("/api/action", {"host": "jf.lan", "action": "refresh"}); print("refresh jf:", s)
time.sleep(4)
jobs = req("/api/jobs")[1]
for jb in (jobs.get("jobs") or jobs)[:9]:
    print(" job", jb["host"], jb["action"], jb["status"], jb.get("summary"))
