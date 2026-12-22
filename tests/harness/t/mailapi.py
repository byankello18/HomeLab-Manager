import json, urllib.request, http.cookiejar, glob, email, time
B = "http://127.0.0.1:8099"
def sess(u, p):
    cj = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    def api(path, body=None):
        rq = urllib.request.Request(B + path, data=None if body is None else json.dumps(body).encode(), headers={"X-Homelabmgr": "1", "Content-Type": "application/json"})
        try: return json.loads(op.open(rq, timeout=120).read() or b"{}")
        except urllib.error.HTTPError as e: return {"HTTP": e.code, **json.loads(e.read() or b"{}")}
    api("/api/login", {"username": u, "password": p}); return api
a = sess("admin", "correct horse")
form = {"host": "127.0.0.1", "port": 2525, "security": "none", "username": "mailer", "password": "app-password", "from": "homelab@example.com", "to": "me@example.com, you@example.com"}
print("bad pw test:", a("/api/mail/test", dict(form, password="nope")).get("error"))
print("starttls test:", a("/api/mail/test", dict(form, security="starttls")).get("error"))
print("bad from:", a("/api/mail/save", dict(form, **{"from": "nope"})).get("error"))
print("test:", a("/api/mail/test", form))
print("save:", json.dumps(a("/api/mail/save", form))[:200])
cfg = a("/api/mail/config"); print("config has password?", "app-password" in json.dumps(cfg))
print("moved, no pw:", a("/api/mail/save", dict(form, host="smtp.example.net", password="")).get("error"))
print("weekly on:", a("/api/mail/weekly", {"on": True, "day": "Sun", "time": "08:00", "mode": "auto"}).get("next"))
print("bad time:", a("/api/mail/weekly", {"time": "25:00"}).get("error"))
pv = a("/api/mail/preview?mode=auto"); print("preview:", pv.get("subject"), len(pv.get("html", "")))
print("send now:", a("/api/mail/send-now", {}))
v = sess("viewer", "viewer pass word")
print("viewer send:", v("/api/mail/send-now", {}).get("HTTP"), "| viewer save:", v("/api/mail/save", form).get("HTTP"), "| viewer preview:", bool(v("/api/mail/preview").get("html")))
fs = sorted(glob.glob("/tmp/t/mail/*.eml"))
m = email.message_from_bytes(open(fs[-1], "rb").read())
print("last email:", m["Subject"], "|", m["To"], "|", [p.get_content_type() for p in m.walk()])
print("first email:", email.message_from_bytes(open(fs[-2], "rb").read())["Subject"])
