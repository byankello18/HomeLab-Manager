import sys, os, json, urllib.request; sys.path.insert(0,'/tmp/t'); from apic import call, op
def show(r): print({k: (v if k not in ("newer",) else [n["version"] for n in v]) for k, v in r.items() if k in ("conf","checked","error","available","newer","HTTP")} if "HTTP" not in r else r)
print("1 no repo"); show(call('/api/releases'))
print("2 bad repo"); print(call('/api/releases/settings', {"repo": "not a repo"}))
print("3 private, no token"); show(call('/api/releases/settings', {"repo": "https://github.com/o/r.git"}))
print("4 token"); r = call('/api/releases/settings', {"repo": "o/r", "token": "github_pat_TEST123"}); show(r)
print("5 keep token on resave"); r = call('/api/releases/settings', {"repo": "o/r", "token": "", "check": False}); print(r["conf"], r.get("error"))
print("6 file mode", oct(os.stat('/tmp/t/state/releases.json').st_mode & 0o777), "token in GET?", "TEST123" in json.dumps(call('/api/releases')))
def inst(v, pw="correct horse"):
    req = urllib.request.Request("http://127.0.0.1:8099/api/releases/install", data=json.dumps({"version": v}).encode(),
        headers={"Content-Type": "application/json", "X-Homelabmgr": "1", "X-Confirm-Password": pw})
    try:
        with op.open(req, timeout=120) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, json.loads(e.read() or b"{}")
print("7 wrong pw", inst("0.55.0", "nope"))
print("8 bad signature 0.56.0", inst("0.56.0"))
print("   inbox:", os.listdir('/tmp/hs/inbox'))
print("9 good 0.55.0", inst("0.55.0"))
print("   inbox:", sorted(os.listdir('/tmp/hs/inbox')), open('/tmp/hs/inbox/request.json').read())
print(open('/tmp/t/fakegh.log').read())
