import time, sys
sys.path.insert(0, "/tmp/t"); from apic import call
for c in call("/api/plan/checks", {}).get("checks", []):
    if "take" in c["text"] or "maintenance" in c["text"]: print("  check:", c["ok"], c["text"])
r = call("/api/plan/step", {"id": "s1", "dry": False}); print("run s1:", r.get("error"))
for _ in range(90):
    p = call("/api/plan")
    if not p["hand"].get("active"): break
    time.sleep(1)
print(p["hand"]["stages"])
for e in p["hand"]["log"]: print("   ", e["level"], e["text"])
