import http.server, urllib.request, os, sys
MODE = sys.argv[1]  # "full" or "empty"
class H(http.server.BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def out(self, code, data, ct):
        self.send_response(code); self.send_header("Content-Type",ct); self.send_header("Content-Length",str(len(data))); self.end_headers(); self.wfile.write(data)
    def api(self):
        n=int(self.headers.get("Content-Length") or 0)
        lim = {"/api/upgrade": 30<<20, "/api/restore": 4<<20, "/api/brand/logo": 2<<20, "/api/links/icon": 1<<20, "/api/brand/icon": 1<<20, "/api/rack/photo": 2<<20, "/api/rack/save": 1<<20}.get(self.path.split("?")[0], 16<<10)
        if n > lim: self.rfile.read(n); return self.out(413, b"<html>413 Request Entity Too Large</html>", "text/html")   # like nginx
        body=self.rfile.read(n) if n else None
        req=urllib.request.Request("http://127.0.0.1:8088"+self.path,data=body,method=self.command,headers={k:v for k,v in self.headers.items() if k.lower() in("content-type","x-homelabmgr","cookie","x-confirm-password","if-none-match")})
        try: r=urllib.request.urlopen(req); code,data,h=r.status,r.read(),r.headers
        except urllib.error.HTTPError as e: code,data,h=e.code,e.read(),e.headers
        self.send_response(code); self.send_header("Content-Type","application/json"); self.send_header("Content-Length",str(len(data)))
        for c in h.get_all("Set-Cookie") or []: self.send_header("Set-Cookie",c)
        for k in ("ETag", "Cache-Control"):
            if h.get(k): self.send_header(k, h.get(k))
        self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if self.path.startswith("/api/"): return self.api()

        import re as _re
        m = _re.match(r"^/(css|js)/([\w.-]+\.(?:css|js))", self.path)
        if m: return self.out(200, open(f"/home/claude/updash2/web/{m.group(1)}/{m.group(2)}","rb").read(), "text/css" if m.group(2).endswith(".css") else "application/javascript")
        if self.path.startswith("/sw.js"): return self.out(200, open("/home/claude/updash2/web/sw.js","rb").read(), "application/javascript")
        if self.path.startswith("/rack.html"): return self.out(200, open("/home/claude/updash2/web/rack.html","rb").read(), "text/html")
        if self.path.startswith("/logo.svg"): return self.out(200, open("/home/claude/updash2/web/logo.svg","rb").read(), "image/svg+xml")
        if self.path.startswith("/logo-small.svg"): return self.out(200, open("/home/claude/updash2/web/logo-small.svg","rb").read(), "image/svg+xml")
        v=open("/home/claude/updash2/VERSION").read().strip()
        self.out(200, open("/home/claude/updash2/web/index.html").read().replace("__VERSION__", v).encode(), "text/html")
    def do_POST(self): self.api()
http.server.ThreadingHTTPServer(("127.0.0.1",int(sys.argv[2])),H).serve_forever()
