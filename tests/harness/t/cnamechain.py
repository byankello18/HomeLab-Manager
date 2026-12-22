exec(open("/tmp/t/dnsapi.py").read().split("print(req(\"/api/login\"")[0])
req("/api/login",{"username":"admin","password":"correct horse"})
req("/api/dns/zones",{"zones":"example.home mgmt.home"})
req("/api/dns/integrations/unifi",{"url":"http://127.0.0.1:8445","api_key":"testkey","site":"default"})
pol=lambda: sorted((p["domain"],p["type"],p.get("targetDomain") or p.get("ipv4Address")) for p in dump()["pol"])
print(req("/api/dns/records/save",{"record":{"type":"A","zone":"example.home","name":"box","ip":"192.0.2.70"}})[1]["pushed"])
s,r=req("/api/dns/records/save",{"record":{"type":"CNAME","zone":"example.home","name":"web","target":"box"}}); print("web", r["pushed"]); wid=r["record"]["id"]
s,r=req("/api/dns/records/save",{"record":{"type":"CNAME","zone":"example.home","name":"site","target":"web"}}); print("site->web", r["pushed"])
s,r=req("/api/dns/records/save",{"record":{"type":"CNAME","zone":"example.home","name":"deep","target":"site"}}); print("deep->site", r["pushed"])
print([x for x in pol() if x[0] in ("web.example.home","site.example.home","deep.example.home")])
sy=req("/api/dns/sync")[1]["unifi"]; print("differs", [d["fqdn"] for d in sy["differs"]], "missing", [d["fqdn"] for d in sy["missing"]])
req("/api/dns/records/save",{"record":{"type":"A","zone":"example.home","name":"box2","ip":"192.0.2.71"}})
s,r=req("/api/dns/records/save",{"record":{"id":wid,"type":"CNAME","zone":"example.home","name":"web","target":"box2"}}); print("retarget web", r["pushed"])
print([x for x in pol() if x[0] in ("web.example.home","site.example.home","deep.example.home")])
sy=req("/api/dns/sync")[1]["unifi"]; print("differs", [d["fqdn"] for d in sy["differs"]], "missing", [d["fqdn"] for d in sy["missing"]])
# undo the retarget
h=req("/api/dns/history")[1]; e=(h.get("entries") or h)[0]; print("undo", req("/api/dns/undo",{"id":e["id"]})[0])
print([x for x in pol() if x[0] in ("web.example.home","site.example.home","deep.example.home")])
# cycle protection
s,r=req("/api/dns/records/save",{"record":{"type":"CNAME","zone":"example.home","name":"loopa","target":"loopb"}}); 
s,r=req("/api/dns/records/save",{"record":{"type":"CNAME","zone":"example.home","name":"loopb","target":"loopa"}}); print("loop", s, r.get("pushed") or r)
print("push all", req("/api/dns/resolve-all",{"which":"unifi","action":"push"})[0])
