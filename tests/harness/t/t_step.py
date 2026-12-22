import json, time, sys
sys.path.insert(0, "/tmp/t"); from apic import call
print("unsaved:", call("/api/plan/step", {"id": "nope", "dry": True}).get("error"))
r = call("/api/plan/step", {"id": "s2", "dry": True}); print("dry s2:", r.get("error"), r.get("dry", {}).get("step"))
print("busy:", call("/api/plan/step", {"id": "s1", "dry": True}).get("error"))
print("busy plan dry:", call("/api/plan/dry", {}).get("error"))
for _ in range(30):
    p = call("/api/plan")
    if not p["dry"].get("active"): break
    time.sleep(1)
print("dry done:", p["dry"].get("reason"), p["dry"]["stages"])
for e in p["dry"]["log"]: print("   ", e["level"], e["text"])
r = call("/api/plan/step", {"id": "s1", "dry": False}); print("real s1:", r.get("error"), r.get("hand", {}).get("by"))
for _ in range(120):
    p = call("/api/plan")
    if not p["hand"].get("active"): break
    time.sleep(1)
print("hand done:", p["hand"].get("reason"), p["hand"]["stages"], "run active:", p["run"].get("active"))
for e in p["hand"]["log"]: print("   ", e["level"], e["text"])
print("runs:", [(x.get("dry"), x.get("hand"), x.get("by"), x.get("reason")) for x in p["runs"][-3:]])
r = call("/api/plan/step", {"id": "move", "dry": True}); print("move dry:", r.get("error"))
for _ in range(30):
    p = call("/api/plan")
    if not p["dry"].get("active"): break
    time.sleep(1)
for e in p["dry"]["log"]: print("   ", e["level"], e["text"])
