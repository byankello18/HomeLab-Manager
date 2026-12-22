exec(open("/tmp/t/mailapi.py").read().split("\ndef sess")[0])
src = open("/tmp/t/mailapi.py").read(); i = src.index("def sess"); j = src.index("return api", i) + len("return api"); exec(src[i:j])
a = sess("admin", "correct horse")
import time; time.sleep(35); m = a("/api/monitoring")
print(len(m["open"]), "open;", "checked", m.get("checked"))
for x in (m.get("open") or m.get("issues") or []):
    if str(x.get("key", "")).startswith("pve:"):
        print(x.get("level"), "|", x.get("title"), "·", x.get("text"), "→", x.get("url"))
