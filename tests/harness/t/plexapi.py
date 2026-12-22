exec(open("/tmp/t/mailapi.py").read().split("\ndef sess")[0])
src = open("/tmp/t/mailapi.py").read(); i = src.index("def sess"); j = src.index("return api", i) + len("return api"); exec(src[i:j])
import json
a = sess("admin", "correct horse")
print("before:", a("/api/plex"))

import urllib.parse as _up, urllib.request as _ur
def plex_signin(a, url="127.0.0.1", vm="jf.lan"):
    r = a("/api/plex/signin", {"url": url, "vm": vm})
    _ur.urlopen("http://127.0.0.1:32400/auth?" + _up.urlencode({"code": _up.parse_qs(r["link"].split("#?", 1)[1])["code"][0]})).read()
    return a("/api/plex/signin-check", {})
print("bad addr:", a("/api/plex/signin", {"url": "not a url/x"}))
print("unreachable server:", plex_signin(a, url="http://127.0.0.1:1"))
print("sign in:", plex_signin(a)["state"])
print("config:", a("/api/plex/config"))
st = a("/api/plex?fresh=1")
print("state:", st.get("ok"), st.get("server"), [(s["user"], s["name"], s["sub"], s["device"], s["state"], s["decision"], s["reason"], s["res"], s["thumb"]) for s in st.get("sessions", [])])
print("thumb bad path:", a("/api/plex/thumb?p=/etc/passwd"))
v = sess("viewer", "viewer pass word")
print("viewer state ok:", v("/api/plex").get("ok"), "viewer save:", v("/api/plex/save", {"url": "127.0.0.1"}))
print("token in any reply?", "plex-test-token" in json.dumps([a("/api/plex"), a("/api/plex/config"), v("/api/plex")]))
