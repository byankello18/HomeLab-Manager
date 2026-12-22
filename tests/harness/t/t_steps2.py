import time, sys
sys.path.insert(0, "/tmp/t"); from apic import call
t0 = time.time()
call("/api/plan/step", {"id": "s3", "dry": False})
for _ in range(200):
    p = call("/api/plan")
    if not p["hand"].get("active"): break
    time.sleep(2)
for e in p["hand"]["log"]: print(f"  +{e['t'] - int(t0):3d}s", e["level"], e["text"])
