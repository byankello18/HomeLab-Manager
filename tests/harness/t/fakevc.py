import os
"""Fake vCenter: answers the vim25 SOAP calls updash uses, with canned inventory."""
import re, sys, threading, time, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import datetime, timezone, timedelta

def iso(days_ago=0, hours_ago=0):
    return (datetime.now(timezone.utc) - timedelta(days=days_ago, hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

HOSTS = {
 "host-10": dict(name="esx-a.example.home", status="green", conn="connected", maint=False, boot=iso(41), cpu=5200, mem=60000, mhz=2400, cores=12, memsize=128*2**30, model="PowerEdge R730", ver="VMware ESXi 8.0.3 build-24414501", sensors=[], alarms=[], vnics=[("vmk1","vMotion","10.0.0.21"),("vmk0","Management Network","192.0.2.21")], pnics=[("vmnic0",1000,"ntg3"),("vmnic1",1000,"ntg3"),("vmnic2",10000,"ixgben"),("vmnic3",10000,"ixgben"),("vmnic4",0,"ntg3")], vsw=[("vSwitch0",["VM Network","Management Network"],["vmnic0","vmnic1"]),("vSwitch1",["iSCSI-A","vMotion"],["vmnic2"])], dvs=[("DSwitch-Storage","vmnic3")], dns=["192.0.2.10","192.0.2.11"], ntp=["localhost"], svcs=[("ntpd",True,"on"),("TSM-SSH",False,"off"),("TSM",False,"off")]),
 "host-11": dict(name="esx-b.example.home", status="yellow", conn="connected", maint=False, boot=iso(12), cpu=14800, mem=110000, mhz=2600, cores=8, memsize=128*2**30, model="PowerEdge R630", ver="VMware ESXi 8.0.3 build-24414501",
                 sensors=[("Fan Device 3 FAN3", "fan", "yellow"), ("Power Supply 2 PS2 Status", "power", "green")], alarms=[("alarm-7", "yellow")], vnics=[("vmk0","Management Network","192.0.2.22")], dns=["192.0.2.20","198.51.100.254","192.0.2.11"], ntp=["192.0.2.10"], svcs=[("ntpd",True,"on"),("TSM-SSH",True,"on"),("TSM",False,"off")]),
 "host-12": dict(name="esx-c.example.home", status="gray", conn="connected", maint=True, boot=iso(2), cpu=300, mem=9000, mhz=2100, cores=8, memsize=64*2**30, model="Precision 3640", ver="VMware ESXi 8.0.2 build-22380479", sensors=[], alarms=[], vnics=[("vmk0","Management Network","192.0.2.23")], dns=["1.1.1.1"], ntp=[], svcs=[("ntpd",False,"off"),("TSM-SSH",False,"off")]),
}
DS = {
 "datastore-20": dict(name="ESX-A-NVMe", cap=1900*2**30, free=420*2**30, type="VMFS", hosts=["host-10"]),
 "datastore-21": dict(name="ESX-B-SSD", cap=950*2**30, free=70*2**30, type="VMFS", hosts=["host-11"]),
 "datastore-22": dict(name="TrueNAS-NFS", cap=8000*2**30, free=5100*2**30, type="NFS", hosts=["host-10","host-11","host-12"]),
 "datastore-23": dict(name="Cluster-iSCSI", cap=2000*2**30, free=1500*2**30, type="VMFS", hosts=["host-10","host-11"]),
 "datastore-24": dict(name="ESX-C-SSD", cap=480*2**30, free=300*2**30, type="VMFS", hosts=["host-12"]),
}
VMS = {
 "vm-100": dict(name="nginx", host="host-10", power="poweredOn", hn="nginx.example.home", ip="192.0.2.9", tools="guestToolsRunning", tv="guestToolsCurrent", os="Ubuntu Linux (64-bit)", cpus=2, mem=4096, cpu=150, gmem=1300, snaps=[], alarms=[]),
 "vm-101": dict(name="Media Server", host="host-11", power="poweredOn", hn="vm1", ip="192.0.2.31", tools="guestToolsRunning", tv="guestToolsSupportedOld", os="Ubuntu Linux (64-bit)", cpus=4, mem=8192, cpu=2400, gmem=6100, snaps=[("before upgrade", 23, [])], alarms=[]),
 "vm-102": dict(name="jellyfin", host="host-11", power="poweredOn", hn="jf.lan", ip="192.0.2.33", tools="guestToolsRunning", tv="guestToolsCurrent", os="Ubuntu Linux (64-bit)", cpus=4, mem=8192, cpu=900, gmem=3000, snaps=[], alarms=[("alarm-8","red")]),
 "vm-103": dict(name="WIN01", host="host-10", power="poweredOn", hn="WIN01.example.home", ip="192.0.2.10", tools="guestToolsRunning", tv="guestToolsCurrent", os="Microsoft Windows Server 2022 (64-bit)", cpus=4, mem=8192, cpu=700, gmem=5200, snaps=[], alarms=[]),
 "vm-104": dict(name="TrueNAS", host="host-10", power="poweredOn", hn="truenas", ip="192.0.2.5", tools="guestToolsRunning", tv="guestToolsUnmanaged", os="Other 6.x Linux (64-bit)", cpus=4, mem=32768, cpu=1600, gmem=29000, snaps=[("pre-25.10", 19, [("pre-25.10.1", 3, [])])], alarms=[]),
 "vm-105": dict(name="Home Assistant", host="host-11", power="poweredOn", hn="", ip="", tools="guestToolsNotRunning", tv="guestToolsNotInstalled", os="Other 5.x or later Linux (64-bit)", cpus=2, mem=4096, cpu=200, gmem=0, snaps=[], alarms=[]),
 "vm-106": dict(name="old-test", host="host-12", power="poweredOff", hn="failvm.lan", ip="", tools="guestToolsNotRunning", tv="guestToolsCurrent", os="Ubuntu Linux (64-bit)", cpus=1, mem=1024, cpu=0, gmem=0, snaps=[("clean", 120, [])], alarms=[]),
 "vm-107": dict(name="pfSense-lab", host="host-12", power="suspended", hn="", ip="", tools="guestToolsNotRunning", tv="guestToolsNotInstalled", os="FreeBSD 14 (64-bit)", cpus=1, mem=2048, cpu=0, gmem=0, snaps=[], alarms=[]),
 "vm-108": dict(name="ubuntu-template", host="host-10", power="poweredOff", template=True, hn="", ip="", tools="", tv="", os="Ubuntu Linux (64-bit)", cpus=2, mem=2048, cpu=0, gmem=0, snaps=[], alarms=[]),
}
ACTIONS = []
TASK_AT = {}
DENY = os.environ.get("FAKEVC_DENY", "")
ALARMS = {"alarm-7": "Host hardware fan status", "alarm-8": "Virtual machine CPU usage"}
views = {}
S = 'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xmlns:xsd="http://www.w3.org/2001/XMLSchema"'
def env(body):
    return f'<?xml version="1.0" encoding="UTF-8"?><soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" {S}><soapenv:Body>{body}</soapenv:Body></soapenv:Envelope>'
def fault(msg):
    return env(f'<soapenv:Fault><faultcode>ServerFaultCode</faultcode><faultstring>{msg}</faultstring><detail><InvalidLoginFault xmlns="urn:vim25" xsi:type="InvalidLogin"></InvalidLoginFault></detail></soapenv:Fault>')
def ps(name, val): return f"<propSet><name>{name}</name>{val}</propSet>"
def v(t, x): return f'<val xsi:type="xsd:{t}">{x}</val>'
def alarms_xml(lst, ent_type, ent):
    if not lst: return '<val xsi:type="ArrayOfAlarmState"></val>'
    return '<val xsi:type="ArrayOfAlarmState">' + "".join(
        f'<AlarmState xsi:type="AlarmState"><key>{a}.{ent}</key><entity type="{ent_type}">{ent}</entity><alarm type="Alarm">{a}</alarm>'
        f'<overallStatus>{st}</overallStatus><time>{iso(0,5)}</time><acknowledged>false</acknowledged></AlarmState>' for a, st in lst) + '</val>'
def snaps_xml(lst):
    def node(n):
        name, days, kids = n
        return (f'<rootSnapshotList><snapshot type="VirtualMachineSnapshot">snapshot-{abs(hash(name))%999}</snapshot><vm type="VirtualMachine">x</vm>'
                f'<name>{name}</name><description></description><id>1</id><createTime>{iso(days)}</createTime><state>poweredOff</state><quiesced>false</quiesced>'
                + "".join(node(k).replace("rootSnapshotList", "childSnapshotList") for k in kids) + '</rootSnapshotList>')
    return '<val xsi:type="VirtualMachineSnapshotInfo"><currentSnapshot type="VirtualMachineSnapshot">snapshot-1</currentSnapshot>' + "".join(node(n) for n in lst) + '</val>'
def host_obj(ref, h, paths):
    out = []
    for p in paths:
        m = {"name": v("string", h["name"]), "overallStatus": f'<val xsi:type="ManagedEntityStatus">{h["status"]}</val>',
             "runtime.connectionState": f'<val xsi:type="HostSystemConnectionState">{h["conn"]}</val>',
             "runtime.inMaintenanceMode": v("boolean", str(h["maint"]).lower()), "runtime.bootTime": v("dateTime", h["boot"]),
             "summary.quickStats.overallCpuUsage": v("int", h["cpu"]), "summary.quickStats.overallMemoryUsage": v("int", h["mem"]),
             "summary.hardware.cpuMhz": v("int", h["mhz"]), "summary.hardware.numCpuCores": v("short", h["cores"]),
             "summary.hardware.memorySize": v("long", h["memsize"]), "summary.hardware.model": v("string", h["model"]), "summary.hardware.cpuModel": v("string", h.get("cpum", "Intel(R) Xeon(R) CPU E5-2690 v4 @ 2.60GHz")), "summary.hardware.numCpuPkgs": v("short", h.get("pkgs", 1)),
             "parent": f'<val type="{"ClusterComputeResource" if ref in ("host-10", "host-11") else "ComputeResource"}" xsi:type="ManagedObjectReference">{"domain-c8" if ref in ("host-10", "host-11") else "domain-s30"}</val>',
             "datastore": '<val xsi:type="ArrayOfManagedObjectReference">' + "".join(f'<ManagedObjectReference type="Datastore" xsi:type="ManagedObjectReference">{k}</ManagedObjectReference>' for k, d in DS.items() if ref in d["hosts"]) + '</val>',
             "summary.config.product.fullName": v("string", h["ver"]), "triggeredAlarmState": alarms_xml(h["alarms"], "HostSystem", ref),
             "config.network.vnic": '<val xsi:type="ArrayOfHostVirtualNic">' + "".join(f'<HostVirtualNic xsi:type="HostVirtualNic"><device>{d}</device><key>key-vim.host.VirtualNic-{d}</key><portgroup>{pg}</portgroup><spec><ip><dhcp>false</dhcp><ipAddress>{ip}</ipAddress><subnetMask>255.255.255.0</subnetMask></ip><mac>00:50:56:00:00:01</mac><mtu>1500</mtu></spec><port>x</port></HostVirtualNic>' for d, pg, ip in h.get("vnics", [])) + '</val>',
             "config.network.pnic": '<val xsi:type="ArrayOfPhysicalNic">' + "".join(f'<PhysicalNic xsi:type="PhysicalNic"><key>key-vim.host.PhysicalNic-{d}</key><device>{d}</device><pci>0000:01:00.{i}</pci><driver>{drv}</driver>' + (f'<linkSpeed><speedMb>{sp}</speedMb><duplex>true</duplex></linkSpeed>' if sp else '') + f'<mac>00:0a:f7:00:00:0{i}</mac></PhysicalNic>' for i, (d, sp, drv) in enumerate(h.get("pnics", [("vmnic0", 1000, "ntg3"), ("vmnic1", 0, "ntg3")]))) + '</val>',
             "config.network.vswitch": '<val xsi:type="ArrayOfHostVirtualSwitch">' + "".join(f'<HostVirtualSwitch xsi:type="HostVirtualSwitch"><name>{n}</name><key>key-vim.host.VirtualSwitch-{n}</key><numPorts>128</numPorts><numPortsAvailable>100</numPortsAvailable><mtu>1500</mtu>' + "".join(f'<portgroup>key-vim.host.PortGroup-{g}</portgroup>' for g in pgs) + "".join(f'<pnic>key-vim.host.PhysicalNic-{x}</pnic>' for x in nics) + '</HostVirtualSwitch>' for n, pgs, nics in h.get("vsw", [("vSwitch0", ["VM Network", "Management Network"], ["vmnic0"])])) + '</val>',
             "config.network.proxySwitch": '<val xsi:type="ArrayOfHostProxySwitch">' + "".join(f'<HostProxySwitch xsi:type="HostProxySwitch"><dvsUuid>x</dvsUuid><dvsName>{n}</dvsName><key>x</key><numPorts>1</numPorts><pnic>key-vim.host.PhysicalNic-{x}</pnic></HostProxySwitch>' for n, x in h.get("dvs", [])) + '</val>',
             "config.network.dnsConfig": '<val xsi:type="HostDnsConfig"><dhcp>false</dhcp><hostName>' + h["name"].split(".")[0] + '</hostName><domainName>example.home</domainName>' + "".join(f'<address>{a}</address>' for a in h.get("dns", [])) + '<searchDomain>example.home</searchDomain></val>',
             "config.dateTimeInfo.ntpConfig.server": '<val xsi:type="ArrayOfString">' + "".join(f'<string>{x}</string>' for x in h.get("ntp", [])) + '</val>',
             "config.service.service": '<val xsi:type="ArrayOfHostService">' + "".join(f'<HostService xsi:type="HostService"><key>{k}</key><label>{k}</label><required>false</required><uninstallable>false</uninstallable><running>{str(r).lower()}</running><ruleset>x</ruleset><policy>{pol}</policy></HostService>' for k, r, pol in h.get("svcs", [])) + '</val>',
             "runtime.healthSystemRuntime.systemHealthInfo.numericSensorInfo": '<val xsi:type="ArrayOfHostNumericSensorInfo">' + "".join(
                 f'<HostNumericSensorInfo xsi:type="HostNumericSensorInfo"><name>{n}</name><healthState><label>x</label><summary>x</summary><key>{st}</key></healthState><currentReading>0</currentReading><unitModifier>0</unitModifier><baseUnits></baseUnits><sensorType>{t}</sensorType></HostNumericSensorInfo>'
                 for n, t, st in h["sensors"]) + '</val>'}.get(p)
        if m: out.append(ps(p, m))
    return f'<objects><obj type="HostSystem">{ref}</obj>{"".join(out)}</objects>'
def ds_obj(ref, d, paths):
    out = []
    for p in paths:
        m = {"name": v("string", d["name"]), "overallStatus": '<val xsi:type="ManagedEntityStatus">green</val>',
             "summary.capacity": v("long", d["cap"]), "summary.freeSpace": v("long", d["free"]), "summary.accessible": v("boolean", "true"),
             "summary.type": v("string", d["type"]),
             "host": '<val xsi:type="ArrayOfDatastoreHostMount">' + "".join(f'<DatastoreHostMount xsi:type="DatastoreHostMount"><key type="HostSystem">{x}</key><mountInfo><accessMode>readWrite</accessMode></mountInfo></DatastoreHostMount>' for x in d["hosts"]) + '</val>'}.get(p)
        if m: out.append(ps(p, m))
    return f'<objects><obj type="Datastore">{ref}</obj>{"".join(out)}</objects>'
def vm_obj(ref, x, paths):
    out = []
    on = x["power"] == "poweredOn"
    for p in paths:
        m = {"name": v("string", x["name"]), "overallStatus": f'<val xsi:type="ManagedEntityStatus">{"red" if x["alarms"] else "green"}</val>',
             "config.template": v("boolean", "true" if x.get("template") else "false"), "config.guestFullName": v("string", x["os"]),
             "config.instanceUuid": v("string", str(uuid.uuid5(uuid.NAMESPACE_DNS, ref))),
             "runtime.powerState": f'<val xsi:type="VirtualMachinePowerState">{x["power"]}</val>',
             "runtime.host": f'<val type="HostSystem" xsi:type="ManagedObjectReference">{x["host"]}</val>',
             "runtime.bootTime": v("dateTime", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(x["booted"])) if x.get("booted") else iso(9)) if on else None,
             "guest.hostName": v("string", x["hn"]) if x["hn"] else None, "guest.ipAddress": v("string", x["ip"]) if x["ip"] else None,
             "guest.net": ('<val xsi:type="ArrayOfGuestNicInfo"><GuestNicInfo xsi:type="GuestNicInfo"><network>VM Network</network>'
                           f'<ipAddress>{x["ip"]}</ipAddress><ipAddress>fe80::1</ipAddress><macAddress>00:50:56:aa:bb:cc</macAddress><connected>true</connected><deviceConfigId>4000</deviceConfigId></GuestNicInfo></val>') if x["ip"] else None,
             "guest.toolsRunningStatus": v("string", x["tools"]), "guest.toolsVersionStatus2": v("string", x["tv"]),
             "summary.config.numCpu": v("int", x["cpus"]), "summary.config.memorySizeMB": v("int", x["mem"]),
             "summary.runtime.maxCpuUsage": v("int", x["cpus"] * 2400) if on else None,
             "summary.quickStats.overallCpuUsage": v("int", x["cpu"]), "summary.quickStats.guestMemoryUsage": v("int", x["gmem"]),
             "summary.storage.committed": v("long", 40 * 2**30),
             "datastore": '<val xsi:type="ArrayOfManagedObjectReference"><ManagedObjectReference type="Datastore" xsi:type="ManagedObjectReference">' + ("datastore-24" if x["host"] == "host-12" else "datastore-23") + '</ManagedObjectReference></val>', "snapshot": snaps_xml(x["snaps"]) if x["snaps"] else None,
             "triggeredAlarmState": alarms_xml(x["alarms"], "VirtualMachine", ref)}.get(p)
        if m: out.append(ps(p, m))
    return f'<objects><obj type="VirtualMachine">{ref}</obj>{"".join(out)}</objects>'

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        op = re.search(r"<soapenv:Body><(\w+)", body).group(1)
        cookie = self.headers.get("Cookie", "")
        hdrs = {}
        if op == "RetrieveServiceContent":
            r = env('<RetrieveServiceContentResponse xmlns="urn:vim25"><returnval><rootFolder type="Folder">group-d1</rootFolder>'
                    '<propertyCollector type="PropertyCollector">propertyCollector</propertyCollector><viewManager type="ViewManager">ViewManager</viewManager>'
                    '<about><name>VMware vCenter Server</name><fullName>VMware vCenter Server 8.0.3 build-24322831</fullName><version>8.0.3</version><apiType>VirtualCenter</apiType></about>'
                    '<sessionManager type="SessionManager">SessionManager</sessionManager><authorizationManager type="AuthorizationManager">AuthorizationManager</authorizationManager><perfManager type="PerformanceManager">PerfMgr</perfManager></returnval></RetrieveServiceContentResponse>')
            hdrs["Set-Cookie"] = 'vmware_soap_session="abc123"; Path=/; HttpOnly; Secure;'
        elif op == "Login":
            if "<password>readonly-pw</password>" not in body:
                return self.reply(500, fault("Cannot complete login due to an incorrect user name or password."))
            r = env('<LoginResponse xmlns="urn:vim25"><returnval><key>k</key><userName>VSPHERE.LOCAL\\updash</userName></returnval></LoginResponse>')
        elif "abc123" not in cookie:
            return self.reply(500, fault("The session is not authenticated."))
        elif op == "CreateContainerView":
            kind = re.search(r"<type>(\w+)</type>", body).group(1)
            vid = f"session[x]{uuid.uuid4().hex[:8]}"; views[vid] = kind
            r = env(f'<CreateContainerViewResponse xmlns="urn:vim25"><returnval type="ContainerView">{vid}</returnval></CreateContainerViewResponse>')
        elif op == "QueryPerfCounterByLevel":
            ctrs = [(2, "cpu", "usage", "average"), (6, "cpu", "usagemhz", "average"), (24, "mem", "usage", "average"),
                    (98, "mem", "consumed", "average"), (143, "net", "usage", "average"), (125, "disk", "usage", "average")]
            r = env('<QueryPerfCounterByLevelResponse xmlns="urn:vim25">' + "".join(
                f'<returnval><key>{k}</key><nameInfo><label>x</label><summary>x</summary><key>{n}</key></nameInfo>'
                f'<groupInfo><label>x</label><summary>x</summary><key>{g}</key></groupInfo><unitInfo><label>x</label><summary>x</summary><key>percent</key></unitInfo>'
                f'<rollupType>{ru}</rollupType><statsType>rate</statsType><level>1</level><perDeviceLevel>3</perDeviceLevel></returnval>'
                for k, g, n, ru in ctrs) + '</QueryPerfCounterByLevelResponse>')
        elif op == "QueryPerf":
            import math, random
            specs = re.findall(r'<querySpec>(.*?)</querySpec>', body, re.S)
            parts = []
            now = int(time.time()) // 300 * 300
            for sp in specs:
                ref = re.search(r'<entity type="\w+">([^<]+)</entity>', sp).group(1)
                if "<instance>*</instance>" in sp:
                    iv = int(re.search(r"<intervalId>(\d+)</intervalId>", sp).group(1))
                    if iv == 300 and not os.path.exists("/tmp/t/fakevc.level3"):
                        parts.append(f'<returnval xsi:type="PerfEntityMetric"><entity type="HostSystem">{ref}</entity></returnval>'); continue
                    cid = re.search(r"<counterId>(\d+)</counterId>", sp).group(1)
                    n0 = int(time.time())
                    stamps = [n0 // 20 * 20 - 20 * i for i in range(180, 0, -1)] if iv == 20 else [n0 // 300 * 300 - 300 * i for i in range(288, 0, -1)]
                    si = "".join(f"<sampleInfo><timestamp>{datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}</timestamp><interval>{iv}</interval></sampleInfo>" for t in stamps)
                    rnd = random.Random(ref); vals = ""
                    for inst, base in (("", 90000), ("vmnic0", 1200), ("vmnic1", 300), ("vmnic2", 85000), ("vmnic3", 4000), ("vmk1", 500)):
                        if ref != "host-10" and inst not in ("", "vmnic0", "vmnic1"): continue
                        nums = [int(base * rnd.uniform(.4, 1.3)) for _ in stamps]
                        vals += f'<value xsi:type="PerfMetricIntSeries"><id><counterId>{cid}</counterId><instance>{inst}</instance></id>' + "".join(f"<value>{x}</value>" for x in nums) + "</value>"
                    parts.append(f'<returnval xsi:type="PerfEntityMetric"><entity type="HostSystem">{ref}</entity>{si}{vals}</returnval>'); continue
                ids = re.findall(r"<counterId>(\d+)</counterId>", sp)
                stamps = [now - 300 * i for i in range(288, 0, -1)]
                seed = sum(map(ord, ref)); rnd = random.Random(seed)
                si = "".join(f"<sampleInfo><timestamp>{datetime.fromtimestamp(t, timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')}</timestamp><interval>300</interval></sampleInfo>" for t in stamps)
                vals = ""
                for cid in ids:
                    base = {"2": 1500 + seed % 3000, "24": 3000 + seed % 5000, "143": 200 + seed % 4000}[cid]
                    nums = []
                    for i, t in enumerate(stamps):
                        x = base * (1 + 0.5 * math.sin(i / 288 * 2 * math.pi * 2 + seed)) + rnd.uniform(-0.15, 0.15) * base
                        if cid == "143" and 100 < i < 110: x *= 6     # a busy spell
                        nums.append(-1 if i in (40, 41) else int(max(0, x)))
                    vals += f'<value xsi:type="PerfMetricIntSeries"><id><counterId>{cid}</counterId><instance></instance></id>' + "".join(f"<value>{n}</value>" for n in nums) + "</value>"
                parts.append(f'<returnval xsi:type="PerfEntityMetric"><entity type="X">{ref}</entity>{si}{vals}</returnval>')
            r = env('<QueryPerfResponse xmlns="urn:vim25">' + "".join(parts) + '</QueryPerfResponse>')
        elif op == "HasPrivilegeOnEntities":
            privs = re.findall(r"<privId>([^<]+)</privId>", body)
            ents = re.findall(r'<entity type="(\w+)">([^<]+)</entity>', body)
            deny_on = os.environ.get("FAKEVC_DENY_ON", "")
            out = "".join(f'<returnval><entity type="{t}">{e}</entity>' + "".join(
                f'<privAvailability><privId>{p}</privId><isGranted>{"false" if p == DENY or (deny_on and e == deny_on) else "true"}</isGranted></privAvailability>' for p in privs)
                + '</returnval>' for t, e in ents)
            print("PRIVS", ents, privs, flush=True)
            r = env('<HasPrivilegeOnEntitiesResponse xmlns="urn:vim25">' + out + '</HasPrivilegeOnEntitiesResponse>')
        elif op == "HasPrivilegeOnEntity":
            privs = re.findall(r"<privId>([^<]+)</privId>", body)
            r = env('<HasPrivilegeOnEntityResponse xmlns="urn:vim25">' + "".join(f'<returnval>{"false" if p == DENY else "true"}</returnval>' for p in privs) + '</HasPrivilegeOnEntityResponse>')
        elif op in ("ShutdownGuest", "RebootGuest", "PowerOffVM_Task", "PowerOnVM_Task", "ResetVM_Task", "RelocateVM_Task",
                    "EnterMaintenanceMode_Task", "ShutdownHost_Task", "CreateSnapshot_Task", "RemoveSnapshot_Task"):
            ref = re.search(r'<_this type="\w+">([^<]+)</_this>', body).group(1)
            try:     # a test can make vCenter refuse some calls: op names, one per line
                deny_ops = open("/tmp/t/fakevc-deny-ops").read().split()
            except OSError:
                deny_ops = []
            if op in deny_ops:
                return self.reply(500, env('<soapenv:Fault><faultcode>ServerFaultCode</faultcode><faultstring>Permission to perform this operation was denied.</faultstring>'
                                           f'<detail><NoPermissionFault xmlns="urn:vim25" xsi:type="NoPermission"><object type="VirtualMachine">{ref}</object>'
                                           '<privilegeId>System.Read</privilegeId></NoPermissionFault></detail></soapenv:Fault>'))
            ACTIONS.append((op, ref, body)); print("ACTION", op, ref, flush=True)
            if op in ("ShutdownGuest", "RebootGuest"):
                # like a real guest, it can take a while: seconds in /tmp/t/fakevc-guest-delay (default: at once)
                try:
                    delay = float(open("/tmp/t/fakevc-guest-delay").read().strip() or 0)
                except (OSError, ValueError):
                    delay = 0
                def later(ref=ref, op=op, delay=delay):
                    if op == "ShutdownGuest":
                        time.sleep(delay); VMS[ref]["power"] = "poweredOff"
                    else:                   # Tools stops while the OS restarts, then runs again
                        time.sleep(delay / 2); VMS[ref]["tools"] = "guestToolsNotRunning"
                        time.sleep(max(delay / 2, 1)); VMS[ref]["tools"] = "guestToolsRunning"
                if delay or op == "RebootGuest":
                    threading.Thread(target=later, daemon=True).start()
                else:
                    later()
                r = env(f'<{op}Response xmlns="urn:vim25"></{op}Response>')
            else:
                if op == "PowerOffVM_Task": VMS[ref]["power"] = "poweredOff"
                if op in ("PowerOnVM_Task", "ResetVM_Task"): VMS[ref]["power"] = "poweredOn"; VMS[ref]["booted"] = time.time()
                if op == "RelocateVM_Task": VMS[ref]["host"] = re.search(r'<host type="HostSystem">([^<]+)</host>', body).group(1)
                if op == "EnterMaintenanceMode_Task": HOSTS[ref]["maint"] = True
                if op == "ShutdownHost_Task": HOSTS[ref]["conn"] = "notResponding"
                if op == "CreateSnapshot_Task":
                    nm = re.search(r"<name>([^<]*)</name>", body).group(1)
                    VMS[ref]["snaps"] = list(VMS[ref]["snaps"] or []) + [(nm, 0, [])]
                if op == "RemoveSnapshot_Task":      # its children move up to its parent (as vCenter does)
                    sid = lambda n: f"snapshot-{abs(hash(n[0])) % 999}"
                    def drop(lst):
                        out = []
                        for n in lst:
                            out += n[2] if sid(n) == ref else [(n[0], n[1], drop(n[2]))]
                        return out
                    for x in VMS.values():
                        if x.get("snaps"):
                            x["snaps"] = drop(x["snaps"])
                tid = f"task-{len(ACTIONS)}"
                r = env(f'<{op}Response xmlns="urn:vim25"><returnval type="Task">{tid}</returnval></{op}Response>')
        elif op in ("DestroyView", "Logout"):
            r = env(f'<{op}Response xmlns="urn:vim25"></{op}Response>')
        elif op == "RetrievePropertiesEx":
            kind = re.search(r"<propSet><type>(\w+)</type>", body).group(1)
            paths = re.findall(r"<pathSet>([^<]+)</pathSet>", body)
            if kind == "HostSystem": objs = "".join(host_obj(k, h, paths) for k, h in HOSTS.items())
            elif kind == "Datastore": objs = "".join(ds_obj(k, d, paths) for k, d in DS.items())
            elif kind == "VirtualMachine": objs = "".join(vm_obj(k, x, paths) for k, x in VMS.items())
            elif kind == "ClusterComputeResource":
                objs = ('<objects><obj type="ClusterComputeResource">domain-c8</obj>' + ps("name", v("string", "Cluster-1"))
                        + ps("overallStatus", '<val xsi:type="ManagedEntityStatus">yellow</val>')
                        + ("" if os.environ.get("FAKEVC_DRS") == "off" else ps("configuration.drsConfig.enabled", v("boolean", "false" if os.environ.get("FAKEVC_DRS") == "disabled" else "true")))
                        + ps("configuration.drsConfig.defaultVmBehavior", '<val xsi:type="DrsBehavior">' + (os.environ.get("FAKEVC_DRS") or "fullyAutomated") + '</val>')
                        + ps("host", '<val xsi:type="ArrayOfManagedObjectReference"><ManagedObjectReference type="HostSystem" xsi:type="ManagedObjectReference">host-10</ManagedObjectReference><ManagedObjectReference type="HostSystem" xsi:type="ManagedObjectReference">host-11</ManagedObjectReference></val>')
                        + '</objects>')
            elif kind == "Task":
                tid = re.search(r'<obj type="Task">([^<]+)</obj>', body).group(1)
                # a test can make snapshot tasks slow: seconds in /tmp/t/fakevc-task-delay
                try:
                    tdelay = float(open("/tmp/t/fakevc-task-delay").read().strip() or 0)
                except (OSError, ValueError):
                    tdelay = 0
                n = int(tid.split("-")[1]) if tid.startswith("task-") and tid.split("-")[1].isdigit() else 0
                act = ACTIONS[n - 1] if 0 < n <= len(ACTIONS) else None
                started = TASK_AT.setdefault(tid, time.time())
                running = tdelay and act and act[0] in ("CreateSnapshot_Task", "RemoveSnapshot_Task") and time.time() - started < tdelay
                objs = f'<objects><obj type="Task">{tid}</obj>' + ps("info.state", f'<val xsi:type="TaskInfoState">{"running" if running else "success"}</val>') + '</objects>'
            elif kind == "ComputeResource":
                objs = ('<objects><obj type="ClusterComputeResource">domain-c8</obj>' + ps("name", v("string", "Cluster-1")) + ps("resourcePool", '<val type="ResourcePool" xsi:type="ManagedObjectReference">resgroup-9</val>')
                        + '</objects><objects><obj type="ComputeResource">domain-s30</obj>' + ps("name", v("string", "esx-c.example.home")) + ps("resourcePool", '<val type="ResourcePool" xsi:type="ManagedObjectReference">resgroup-31</val>') + '</objects>')
            elif kind == "Alarm":
                refs = re.findall(r'<obj type="Alarm">([^<]+)</obj>', body)
                objs = "".join(f'<objects><obj type="Alarm">{a}</obj>{ps("info.name", v("string", ALARMS.get(a, a)))}</objects>' for a in refs)
            r = env(f'<RetrievePropertiesExResponse xmlns="urn:vim25"><returnval>{objs}</returnval></RetrievePropertiesExResponse>')
        else:
            return self.reply(500, fault(f"unknown op {op}"))
        self.reply(200, r, hdrs)
    def reply(self, code, text, hdrs=None):
        b = text.encode(); self.send_response(code)
        self.send_header("Content-Type", "text/xml; charset=utf-8"); self.send_header("Content-Length", str(len(b)))
        for k, val in (hdrs or {}).items(): self.send_header(k, val)
        self.end_headers(); self.wfile.write(b)

ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8443), H).serve_forever()
