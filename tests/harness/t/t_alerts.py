import json, time, sys
sys.path.insert(0, "/tmp/t"); from apic import call
K = json.load(open("/tmp/t/pushkey.json"))
m = call("/api/monitoring"); print("open:", len(m["open"]), "devices:", len(m["devices"]), "push:", m["push"], [ (a["key"], a["level"]) for a in m["open"]][:6])
print("key:", call("/api/push/key").get("key", "")[:12])
r = call("/api/alerts/devices/add", {"sub": {"endpoint": "https://127.0.0.1:8460/p/abc", "keys": {"p256dh": K["pub"], "auth": K["auth"]}}, "name": "Pixel", "agent": "Chrome on Android"}); print("add:", r.get("id"), r.get("error"))
print("test:", call("/api/alerts/devices/test", {}))
print("bad sub:", call("/api/alerts/devices/add", {"sub": {"endpoint": "http://x", "keys": {}}}))
r = call("/api/alerts/devices/add", {"sub": {"endpoint": "https://127.0.0.1:8460/p/gone", "keys": {"p256dh": K["pub"], "auth": K["auth"]}}, "name": "Old", "agent": "Firefox on Linux"})
print("test all:", call("/api/alerts/devices/test", {}))
print("devices now:", [d["name"] for d in call("/api/monitoring")["devices"]])
print("rules:", call("/api/alerts/rules", {"rules": {"vm": "all"}, "wait_min": 0, "quiet": {"on": False}})["conf"]["rules"]["vm"])
print("bad rule:", call("/api/alerts/rules", {"quiet": {"from": "25:00"}}))
