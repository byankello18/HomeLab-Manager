"""A fake Redfish BMC for the test system. python3 fakebmc.py PORT supermicro|dell
supermicro: like an X10SRi-F (BMC 3.93): one CPU, Chassis/1, fans FAN1-FAN4 (+ an absent FANA), no PSU list.
dell: like an iDRAC 9: two CPUs, System.Embedded.1, inlet/exhaust temps, two PSUs (PS2 failed).
User ADMIN / ADMIN (supermicro) or root / calvin (dell). Reset actions change the power state."""
import base64, json, ssl, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT, KIND = int(sys.argv[1]), sys.argv[2]
USER, PW = ("ADMIN", "ADMIN") if KIND == "supermicro" else ("root", "calvin")
SYS = "/redfish/v1/Systems/1" if KIND == "supermicro" else "/redfish/v1/Systems/System.Embedded.1"
CH = "/redfish/v1/Chassis/1" if KIND == "supermicro" else "/redfish/v1/Chassis/System.Embedded.1"
MG = "/redfish/v1/Managers/1" if KIND == "supermicro" else "/redfish/v1/Managers/iDRAC.Embedded.1"
state = {"power": "On"}
LOG = open(f"/tmp/t/fakebmc-{KIND}.log", "a")


def doc(path):
    on = state["power"] == "On"
    if path in ("/redfish/v1", "/redfish/v1/"):
        return {"RedfishVersion": "1.0.1", "Vendor": "Supermicro" if KIND == "supermicro" else "Dell",
                "Systems": {"@odata.id": "/redfish/v1/Systems"}, "Chassis": {"@odata.id": "/redfish/v1/Chassis"},
                "Managers": {"@odata.id": "/redfish/v1/Managers"}}
    if path == "/redfish/v1/Systems":
        return {"Members": [{"@odata.id": SYS}]}
    if path == "/redfish/v1/Chassis":
        return {"Members": [{"@odata.id": CH}]}
    if path == "/redfish/v1/Managers":
        return {"Members": [{"@odata.id": MG}]}
    if path == SYS:
        return {"Manufacturer": "Supermicro" if KIND == "supermicro" else "Dell Inc.", "Model": "X10SRi-F" if KIND == "supermicro" else "PowerEdge R640",
                "SerialNumber": "ZM1234", "BiosVersion": "3.2" if KIND == "supermicro" else "2.19.1", "PowerState": state["power"],
                "Status": {"State": "Enabled", "Health": "OK" if KIND == "supermicro" else "Critical"},
                "ProcessorSummary": {"Count": 1, "Model": "Intel(R) Xeon(R) CPU E5-2680 v4"}, "MemorySummary": {"TotalSystemMemoryGiB": 128},
                "Actions": {"#ComputerSystem.Reset": {"target": SYS + "/Actions/ComputerSystem.Reset",
                            "ResetType@Redfish.AllowableValues": ["On", "ForceOff", "GracefulShutdown", "ForceRestart", "Nmi", "ForceOn"]}}}
    if path == CH:
        return {"Thermal": {"@odata.id": CH + "/Thermal"}, "Power": {"@odata.id": CH + "/Power"}}
    if path == MG:
        return {"FirmwareVersion": "3.93" if KIND == "supermicro" else "7.00.00.171"}
    if path == CH + "/Thermal":
        t = lambda n, c, w, cr, st="Enabled": {"Name": n, "ReadingCelsius": c if on else None, "UpperThresholdNonCritical": w, "UpperThresholdCritical": cr,
                                                "Status": {"State": st, "Health": "OK"}}
        f = lambda n, r, st="Enabled", h="OK": {"FanName": n, "Reading": r if on else 0, "ReadingUnits": "RPM", "LowerThresholdCritical": 300,
                                                "Status": {"State": st, "Health": h}}
        if KIND == "supermicro":
            return {"Temperatures": [t("CPU Temp", 52, 87, 92), t("PCH Temp", 47, 85, 90), t("System Temp", 33, 77, 80), t("Peripheral Temp", 38, 77, 80),
                                     t("VRM Temp", 41, 95, 100), t("DIMMA1 Temp", 36, 80, 85), t("DIMMB1 Temp", 0, 80, 85, "Absent")],
                    "Fans": [f("FAN1", 1400), f("FAN2", 1500), f("FAN3", 1400), f("FAN4", 0, "Absent"), f("FANA", 2100)]}
        return {"Temperatures": [t("System Board Inlet Temp", 24, 38, 42), t("System Board Exhaust Temp", 39, 70, 75), t("CPU1 Temp", 61, 90, 95), t("CPU2 Temp", 88, 85, 95)],
                "Fans": [f("System Board Fan1A", 7200), f("System Board Fan2A", 7080), f("System Board Fan3A", 200, h="Critical")]}
    if path == CH + "/Power":
        p = {"PowerControl": [{"PowerConsumedWatts": (118 if KIND == "supermicro" else 312) if on else 9}]}
        if KIND == "dell":
            p["PowerSupplies"] = [{"Name": "PS1 Status", "PowerInputWatts": 312, "PowerCapacityWatts": 750, "Status": {"State": "Enabled", "Health": "OK"}},
                                  {"Name": "PS2 Status", "PowerInputWatts": 0, "PowerCapacityWatts": 750, "Status": {"State": "Enabled", "Health": "Critical"}}]
        return p
    return None


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def auth(self):
        want = "Basic " + base64.b64encode(f"{USER}:{PW}".encode()).decode()
        if self.headers.get("Authorization") != want:
            self.send_response(401); self.send_header("Content-Length", "0"); self.end_headers()
            return False
        return True

    def reply(self, code, body):
        raw = json.dumps(body).encode() if body is not None else b""
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(raw))); self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if not self.auth():
            return
        d = doc(self.path.rstrip("/") or "/redfish/v1")
        self.reply(200 if d is not None else 404, d if d is not None else {"error": {"message": "not found"}})

    def do_POST(self):
        if not self.auth():
            return
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        if self.path == SYS + "/Actions/ComputerSystem.Reset":
            rt = body.get("ResetType")
            LOG.write(f"reset {rt}\n"); LOG.flush()
            if rt in ("On", "ForceOn"):
                state["power"] = "On"
            elif rt in ("ForceOff", "GracefulShutdown"):
                state["power"] = "Off"
            return self.reply(204, None)
        self.reply(404, {"error": {"message": "not found"}})


srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain("/tmp/t/tn.crt", "/tmp/t/tn.key")
srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
srv.serve_forever()
