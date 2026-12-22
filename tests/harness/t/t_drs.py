import sys, subprocess, time, os; sys.path.insert(0,'/tmp/t'); from apic import call
def run(mode):
    subprocess.run("pkill -f 'fakevc.py 8443'", shell=True); time.sleep(0.3)
    env=dict(os.environ); env.pop("FAKEVC_DRS", None)
    if mode: env["FAKEVC_DRS"]=mode
    subprocess.Popen(["python3","/tmp/t/fakevc.py","8443"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(0.8)
    r=call('/api/plan/checks',{})
    print("==", mode, r.get('error'))
    for c in r.get('checks',[]):
        if 'DRS' in c['text'] or 'cluster' in c['text']: print(" ", c['ok'], c['text'], '|', c['hint'])
for m in [None, "partiallyAutomated", "manual", "disabled", "off"]: run(m)
run(None)
