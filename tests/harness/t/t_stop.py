import time, sys
sys.path.insert(0, "/tmp/t"); from apic import call
open("/tmp/t/fakenut.batt","w").write("45")
for _ in range(90):
    p = call("/api/plan"); st = p["run"].get("stages", {})
    if st.get("s1", {}).get("state") == "running": break
    time.sleep(1)
print("s1 running:", st.get("s1", {}).get("state"))
call("/api/plan/stop", {})
time.sleep(60)
p = call("/api/plan")
print("active:", p["run"].get("active"), "reason:", p["run"].get("reason"), "stages:", {k: v.get("state") for k, v in p["run"].get("stages", {}).items()})
import os; os.remove("/tmp/t/fakenut.batt")
