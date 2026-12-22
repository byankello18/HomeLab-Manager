import json, urllib.request, http.cookiejar
cj = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
def api(path, body=None):
    rq = urllib.request.Request("http://127.0.0.1:8099" + path, data=None if body is None else json.dumps(body).encode(), headers={"X-Homelabmgr": "1", "Content-Type": "application/json"})
    try: return json.loads(op.open(rq, timeout=60).read() or b"{}")
    except urllib.error.HTTPError as e: return {"HTTP": e.code, **json.loads(e.read() or b"{}")}
api("/api/login", {"username": "admin", "password": "correct horse"})
print("moved, no pw ->", api("/api/bmc/test", {"id": "bmc2", "host": "203.0.113.9", "username": "root"}))
print("same, no pw  ->", api("/api/bmc/test", {"id": "bmc2", "host": "127.0.0.1:8462", "username": "root"}).get("via"))
print("bad host     ->", api("/api/bmc/test", {"host": "bad host;rm", "username": "root", "password": "x"}))
print("newline pw   ->", api("/api/bmc/test", {"host": "127.0.0.1:8462", "username": "root", "password": "a\nb"}))
print("bad link     ->", api("/api/bmc/test", {"host": "127.0.0.1:8462", "username": "root", "password": "calvin", "link": "../../x"}))
print("config secret?", "calvin" in json.dumps(api("/api/bmc/config")))
