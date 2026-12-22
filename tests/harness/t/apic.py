import json, urllib.request, http.cookiejar, sys
cj = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
def call(path, body=None):
    req = urllib.request.Request("http://127.0.0.1:8099" + path, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", "X-Homelabmgr": "1"})
    try:
        with op.open(req, timeout=120) as r: return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e: return {"HTTP": e.code, **json.loads(e.read() or b"{}")}
call("/api/login", {"username": "admin", "password": "correct horse"})
