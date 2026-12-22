import http.client, json, io, tarfile, base64, os, subprocess, time
H, P = "127.0.0.1", 8099
def req(method, path, body=None, cookie=None, headers=None, raw=None):
    c = http.client.HTTPConnection(H, P, timeout=30)
    h = {"X-Homelabmgr": "1", **(headers or {})}
    if cookie: h["Cookie"] = cookie
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    if data is not None and "Content-Type" not in h: h["Content-Type"] = "application/json"
    c.request(method, path, body=data, headers=h); r = c.getresponse()
    out = r.read(); ck = r.getheader("Set-Cookie")
    try: j = json.loads(out)
    except Exception: j = out[:80]
    return r.status, j, ck
def login(u, pw):
    s, j, ck = req("POST", "/api/login", {"username": u, "password": pw}); assert s == 200, (s, j); return ck.split(";")[0]
adm = login("admin", "correct horse")
req("POST", "/api/users/delete", {"username": "operator"}, adm)
s, j, _ = req("POST", "/api/users/create", {"username": "operator", "password": "operator-pass-1", "super": False}, adm)
print("create non-super:", s)
op = login("operator", "operator-pass-1")
conf = {"X-Confirm-Password": "operator-pass-1"}
checks = [
  ("backup download", "POST", "/api/backup", {"passphrase": "longpassphrase"}, conf),
  ("restore", "POST", "/api/restore", None, dict(conf, **{"Content-Type": "application/octet-stream"})),
  ("upgrade upload", "POST", "/api/upgrade", None, conf),
  ("install release", "POST", "/api/releases/install", {"version": "9.9.9"}, None),
  ("web address", "POST", "/api/server-name", {"names": "evil.lan"}, conf),
  ("https", "POST", "/api/https", {"on": True}, conf),
  ("tailscale connect", "POST", "/api/tailscale/connect", {"key": "tskey-x"}, None),
  ("tailscale install", "POST", "/api/tailscale/install", {}, None),
  ("autobackup save", "POST", "/api/autobackup/save", {"enabled": True, "path": "//evil/share"}, None),
  ("autobackup run", "POST", "/api/autobackup/run", {}, None),
  ("add credential", "POST", "/api/credentials", {"name": "x", "username": "u", "password": "p"}, None),
  ("delete credential", "POST", "/api/credentials/delete", {"id": "x"}, None),
]
for name, m, path, body, hd in checks:
    raw = b"Salted__xxxx" if path in ("/api/restore", "/api/upgrade") else None
    s, j, _ = req(m, path, body, op, hd, raw=raw)
    print(f"  operator {name:18} -> {s} {j.get('error','') if isinstance(j, dict) else ''}"[:120])
# saved credential use by operator
s, j, _ = req("GET", "/api/credentials", cookie=adm); cid = (j.get("credentials") or [{}])[0].get("id")
s, j, _ = req("POST", "/api/hosts", {"host": "evil.example.lan", "credential_id": cid}, op)
print("  operator add VM with saved credential ->", s, j.get("error"))
# super admin: unsigned upgrade refused
buf = io.BytesIO()
with tarfile.open(fileobj=buf, mode="w:gz") as tf:
    for n, d in (("homelabmgr/VERSION", b"9.9.9\n"), ("homelabmgr/install.sh", b"#!/bin/bash\necho PWNED > /tmp/hs/pwned\n")):
        ti = tarfile.TarInfo(n); ti.size = len(d); tf.addfile(ti, io.BytesIO(d))
s, j, _ = req("POST", "/api/upgrade", None, adm, {"X-Confirm-Password": "correct horse", "Content-Type": "application/gzip"}, raw=buf.getvalue())
print("admin unsigned upgrade ->", s, j.get("error", "")[:90])
s, j, _ = req("POST", "/api/upgrade", None, adm, {"X-Confirm-Password": "correct horse", "Content-Type": "application/gzip",
              "X-Upgrade-Signature": base64.b64encode(b"\0" * 64).decode()}, raw=buf.getvalue())
print("admin forged-signature upgrade ->", s, j.get("error", "")[:60])
# saved-secret capture: point UniFi / TrueNAS / UPS tests at another address with no key typed in
s, j, _ = req("POST", "/api/dns/integrations/test", {"which": "unifi", "url": "https://203.0.113.9"}, adm); print("unifi test new url, no key ->", s, j.get("error"))
s, j, _ = req("GET", "/api/truenas/config", cookie=adm); sid = j["servers"][0]["id"] if j.get("servers") else ""
s, j, _ = req("POST", "/api/truenas/test", {"id": sid, "host": "203.0.113.9", "port": 443}, adm); print("truenas test new host, no key ->", s, j.get("error"))
s, j, _ = req("GET", "/api/ups/config", cookie=adm); u = j
s, j, _ = req("POST", "/api/ups/test", {"host": "203.0.113.9", "username": u.get("username") or "monuser"}, adm); print("ups test new host, no pw ->", s, j.get("error"))
# odd request lengths
c = http.client.HTTPConnection(H, 8088, timeout=10)
c.putrequest("POST", "/api/login"); c.putheader("X-Homelabmgr", "1"); c.putheader("Content-Length", "-1"); c.endheaders()
r = c.getresponse(); print("negative Content-Length ->", r.status)
req("POST", "/api/users/delete", {"username": "operator"}, adm)
