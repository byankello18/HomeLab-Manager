import json, os, time
F = "/tmp/t/fakedc.json"
def _load():
    if not os.path.exists(F):
        d = {"zones": {"example.home": [{"name": "nas", "type": "A", "value": "192.0.2.10"},
                                      {"name": "esx1", "type": "A", "value": "192.0.2.21"},
                                      {"name": "vcenter", "type": "CNAME", "value": "vc.example.home"},
                                      {"name": "vc", "type": "A", "value": "192.0.2.30"},
                                      {"name": "media", "type": "A", "value": "192.0.2.50"},
                                      {"name": "domaindnszones", "type": "A", "value": "192.0.2.2"},
                                      {"name": "dc01", "type": "A", "value": "192.0.2.2", "dynamic": True},
                                      {"name": "laptop", "type": "A", "value": "192.0.2.150", "dynamic": True}],
                       "mgmt.home": [{"name": "esx-a", "type": "A", "value": "198.51.100.11"}]}}
        json.dump(d, open(F, "w"))
    return json.load(open(F))
def run(host, req, timeout=60):
    d = _load()
    if os.path.exists("/tmp/t/fakedc.down"): raise RuntimeError("homelabmgr isn't allowed to change DNS on this server (add it to the DnsAdmins group).")
    if req["action"] == "zones": return {"ok": True, "zones": list(d["zones"])}
    if req["action"] == "list":
        if os.path.exists("/tmp/t/fakedc.slow"): time.sleep(3)
        rows, miss = [], []
        for z in req["zones"]:
            if z not in d["zones"]: miss.append(z); continue
            rows += [dict(r, zone=z, dynamic=r.get("dynamic", False)) for r in d["zones"][z]]
        return {"ok": True, "records": rows, "missing_zones": miss}
    if req["action"] == "apply":
        time.sleep(0.7)
        for op in req["ops"]:
            z = d["zones"][op["zone"]]
            z[:] = [r for r in z if not (r["name"] == op["name"] and r["type"] in ("A", "CNAME"))]
            if op["op"] == "set": z.append({"name": op["name"], "type": op["type"], "value": op["value"]})
        json.dump(d, open(F, "w")); return {"ok": True}
