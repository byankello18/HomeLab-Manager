import json, os, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
D = "/tmp/gh"; TOKEN = os.environ.get("FAKEGH_TOKEN", "")   # set: a private repo
VERS = os.environ.get("FAKEGH_VERS", "0.55.0").split(",")
LOG = open("/tmp/t/fakegh.log", "a")
def rel(v, i):
    n = f"homelab-manager-{v}.tar.gz"
    return {"tag_name": "v" + v, "draft": False, "prerelease": False, "published_at": "2026-12-07T17:00:00Z",
            "html_url": f"https://github.com/o/r/releases/tag/v{v}", "body": f"- Thing one in {v}\n- Thing two",
            "assets": [{"name": n, "size": os.path.getsize(f"{D}/{n}"), "url": f"http://127.0.0.1:8449/repos/o/r/releases/assets/{i}1"},
                       {"name": n + ".sig", "size": 64, "url": f"http://127.0.0.1:8449/repos/o/r/releases/assets/{i}2"}]}
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        auth = self.headers.get("Authorization") or ""
        LOG.write(f"{self.headers.get('Host')} {self.path} auth={'yes' if auth else 'no'}\n"); LOG.flush()
        if self.path.startswith("/dl/"):
            if auth: return self.send_error(400, "auth sent to the download host")
            f = self.path[4:]; data = open(f"{D}/{f}", "rb").read()
            self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); return self.wfile.write(data)
        if TOKEN and auth != f"Bearer {TOKEN}":
            return self.send_error(404)
        if self.path.startswith("/repos/o/r/releases/assets/"):
            k = self.path.rsplit("/", 1)[1]; v = VERS[int(k[:-1])]; n = f"homelab-manager-{v}.tar.gz" + (".sig" if k[-1] == "2" else "")
            if "octet-stream" not in (self.headers.get("Accept") or ""): return self.send_error(415)
            self.send_response(302); self.send_header("Location", f"http://localhost:8449/dl/{n}"); self.end_headers(); return
        if self.path.startswith("/repos/o/r/releases"):
            data = json.dumps([rel(v, i) for i, v in enumerate(VERS)]).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); return self.wfile.write(data)
        self.send_error(404)
ThreadingHTTPServer(("0.0.0.0", 8449), H).serve_forever()
