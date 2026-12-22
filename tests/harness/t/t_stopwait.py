import time, sys, os
sys.path.insert(0, "/tmp/t"); from apic import call
t0 = time.time(); open("/tmp/t/fakenut.batt", "w").write("15")
for _ in range(150):
    r = call("/api/plan")["run"]
    if r.get("started", 0) >= t0 - 1 and any("waiting" in e["text"] for e in r.get("log", [])): break
    time.sleep(2)
call("/api/plan/stop", {}); print("stopped at", round(time.time() - t0), "s")
time.sleep(15)
r = call("/api/plan")["run"]
for e in r["log"]: print(f"  +{e['t'] - int(t0):3d}s", e["level"], e["text"])
os.remove("/tmp/t/fakenut.batt")
