import sys; sys.path.insert(0,'/tmp/t'); from apic import call
r=call('/api/plan/checks',{})
for c in r.get('checks',[]):
    if 'ermission' in c['text'] or 'vCenter' in c['text']: print(c['ok'], c['text'], '|', c['hint'])
print(r.get('error'))
