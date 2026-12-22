import os, socketserver, sys
def vars_():
    batt = os.path.exists("/tmp/t/fakenut.batt")
    chg = (open("/tmp/t/fakenut.batt").read().strip() or "71") if batt else "98"
    return {"device.mfr": "Ubiquiti", "device.model": "UPS 2U Pro", "ups.status": "OB DISCHRG" if batt else "OL CHRG",
            "battery.charge": chg, "battery.runtime": "640" if batt else "2280", "ups.load": "22",
            "ups.realpower": "418", "ups.realpower.nominal": "1920", "input.voltage": "0" if batt else "121.4",
            "outlet.1.desc": "ESX-A", "outlet.1.realpower": "190", "outlet.2.desc": "ESX-B", "outlet.2.realpower": "160",
            "outlet.desc": "Main Outlet", "outlet.realpower": "418", "outlet.count": "8", "outlet.3.desc": "Switch", "outlet.3.realpower": "68", "outlet.4.realpower": "40", "outlet.5.realpower": "114", "outlet.6.realpower": "0", "outlet.7.realpower": "11", "outlet.8.realpower": "0"}
class H(socketserver.StreamRequestHandler):
    def handle(self):
        authed = False
        for raw in self.rfile:
            t = raw.decode().strip(); w = lambda x: self.wfile.write((x + "\n").encode())
            if t.startswith("USERNAME"): w("OK")
            elif t.startswith("PASSWORD"): authed = t.split(" ",1)[1] == "secret"; w("OK" if authed else "ERR INVALID-PASSWORD")
            elif t == "LIST UPS": w("BEGIN LIST UPS"); w('UPS ups_2u_pro "UniFi UPS"'); w("END LIST UPS")
            elif t.startswith("LIST VAR"):
                n = t.split()[2]
                if n != "ups_2u_pro": w("ERR UNKNOWN-UPS"); continue
                if os.path.exists("/tmp/t/fakenut.auth") and not authed: w("ERR ACCESS-DENIED"); continue
                w(f"BEGIN LIST VAR {n}")
                for k, v in vars_().items(): w(f'VAR {n} {k} "{v}"')
                w(f"END LIST VAR {n}")
            elif t == "LOGOUT": w("OK Goodbye"); return
            else: w("ERR UNKNOWN-COMMAND")
socketserver.ThreadingTCPServer.allow_reuse_address = True
socketserver.ThreadingTCPServer(("127.0.0.1", int(sys.argv[1])), H).serve_forever()
