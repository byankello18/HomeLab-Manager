import json, urllib.request, http.cookiejar, time, sys, os
exec(open("/tmp/t/mailapi.py").read().split("\ndef sess")[0])
src = open("/tmp/t/mailapi.py").read(); i = src.index("def sess"); j = src.index("return api", i) + len("return api")
exec(src[i:j])
pid = int(os.popen("pgrep -f run_api.py").read().split()[0])
rss = lambda: int([l for l in open(f"/proc/{pid}/status") if l.startswith("VmRSS")][0].split()[1]) // 1024
api = sess("admin", "correct horse")
print("start", rss())
for path in sys.argv[1:]:
    for k in range(3):
        t = time.time(); api(path); print(path, round(time.time() - t, 1), "s", rss(), "MB")
