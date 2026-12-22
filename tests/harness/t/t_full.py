import time, sys, os
sys.path.insert(0, "/tmp/t"); from apic import call
def batt(v): open("/tmp/t/fakenut.batt","w").write(str(v))
t0=time.time(); batt(75)
def run():
    r=call("/api/plan")["run"]
    return r if r.get("started",0)>=t0-1 else {}
end=time.time()+60
while time.time()<end and not run().get("active"): time.sleep(2)
print("started:", bool(run()), round(time.time()-t0))
end=time.time()+90
while time.time()<end and run().get("stages",{}).get("s1",{}).get("state") not in ("done","failed"): time.sleep(3)
print("stages so far:", {k: v.get("state") for k, v in run().get("stages",{}).items()})
print("s1:", run().get("stages",{}).get("s1",{}).get("state"), round(time.time()-t0)); batt(15)
end=time.time()+300
while time.time()<end and run().get("active"): time.sleep(3)
r=run()
print("active", r.get("active"), "reason", r.get("reason"), round(time.time()-t0))
for k,v in r.get("stages",{}).items(): print("  ", k, v.get("state"), v.get("members"))
print("  move", r.get("move",{}).get("result"))
os.remove("/tmp/t/fakenut.batt"); time.sleep(30)
r=call("/api/plan")["run"]; print("after power back: active", r.get("active"), "rearm", r.get("rearm"))
