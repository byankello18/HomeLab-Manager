import json, ssl, sys, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def j(self, code, d):
        b = json.dumps(d).encode(); self.send_response(code); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(b)
    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); f = urllib.parse.parse_qs(self.rfile.read(n).decode())
        if self.headers.get("x-api-version") != "1.3-rev0": return self.j(400, {"message": "unsupported version"})
        if f.get("password") != ["pw"]: return self.j(401, {"error": "invalid_grant", "error_description": "Wrong username or password"})
        self.j(200, {"access_token": "tok"})
    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer tok": return self.j(401, {"message": "no"})
        if self.path.startswith("/api/v1/serverInfo"): return self.j(200, {"name": "utility", "buildVersion": "13.2.0.193"})
        if self.path.startswith("/api/v1/backups"):
            return self.j(200, {"data": [{"name": "Daily Backup", "jobId": "a", "jobType": "Backup", "platformName": "VMware"},
                                         {"name": "Weekly Backup (Plex)", "jobId": "b", "jobType": "Backup", "platformName": "VMware"},
                                         {"name": "Monthly Archive", "jobId": "c", "jobType": "Backup", "platformName": "VMware"}]})
        self.j(404, {})
s = ThreadingHTTPServer(("127.0.0.1", 9419), H)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain("/tmp/t/tn.crt", "/tmp/t/tn.key")
s.socket = ctx.wrap_socket(s.socket, server_side=True); s.serve_forever()
