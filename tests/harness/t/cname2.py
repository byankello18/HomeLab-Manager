exec(open("/tmp/t/dnsapi.py").read().split("print(req(\"/api/login\"")[0])
req("/api/login",{"username":"admin","password":"correct horse"})
req("/api/dns/zones",{"zones":"example.home mgmt.home"})
req("/api/dns/integrations/unifi",{"url":"http://127.0.0.1:8445","api_key":"testkey","site":"default"})
pol=lambda: sorted((p["domain"],p["type"],p.get("targetDomain") or p.get("ipv4Address")) for p in dump()["pol"])
# undo the retarget
h=req("/api/dns/history")[1]; e=h["history"][0]; print("undo", req("/api/dns/undo",{"id":e["id"]})[0])
print([x for x in pol() if x[0] in ("web.example.home","site.example.home","deep.example.home")])
# cycle protection
s,r=req("/api/dns/records/save",{"record":{"type":"CNAME","zone":"example.home","name":"loopa","target":"loopb"}}); 
s,r=req("/api/dns/records/save",{"record":{"type":"CNAME","zone":"example.home","name":"loopb","target":"loopa"}}); print("loop", s, r.get("pushed") or r)
print("push all", req("/api/dns/resolve-all",{"which":"unifi","action":"push"})[0])
