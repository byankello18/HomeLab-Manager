# A fake Plex Media Server on port 32400 (http). Token: plex-test-token.
# What's playing comes from /tmp/t/plex-sessions.json if it exists (a list of Metadata items), else three streams.
import json, os, struct, sys, time, zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 32400
TOKEN = "plex-test-token"
FILE = "/tmp/t/plex-sessions.json"
T0 = time.time()
PINS = {}      # also plays plex.tv: id -> {code, client, claimed}


def default():
    el = int(time.time() - T0)
    return [
        {"type": "movie", "title": "The Long Voyage", "year": 2021, "ratingKey": "101", "sessionKey": "1",
         "thumb": "/library/metadata/101/thumb/1700000000", "duration": 7_380_000, "viewOffset": (2_400_000 + el * 1000) % 7_380_000,
         "User": {"title": "Alex"}, "Player": {"title": "Living Room TV", "product": "Plex for Android (TV)", "state": "playing", "local": True},
         "Session": {"id": "s1", "bandwidth": 21000, "location": "lan"},
         "Media": [{"selected": True, "videoResolution": "4k", "videoCodec": "hevc", "bitrate": 20000}]},
        {"type": "episode", "title": "The Crossing", "grandparentTitle": "Harbor Lights", "parentIndex": 2, "index": 5,
         "ratingKey": "202", "sessionKey": "2", "grandparentThumb": "/library/metadata/200/thumb/1700000001",
         "duration": 2_640_000, "viewOffset": 900_000, "User": {"title": "Sam"},
         "Player": {"title": "Sam's iPhone", "product": "Plex for iOS", "state": "playing", "local": False},
         "Session": {"id": "s2", "bandwidth": 4200, "location": "wan"},
         "Media": [{"selected": True, "videoResolution": "1080", "videoCodec": "hevc"}],
         "TranscodeSession": {"videoDecision": "transcode", "audioDecision": "copy", "sourceVideoCodec": "hevc", "videoCodec": "h264",
                              "transcodeHwEncoding": "vaapi", "throttled": False, "speed": 2.1}},
        {"type": "track", "title": "Northern Road", "grandparentTitle": "The Quiet Hours", "parentTitle": "Long Way Home",
         "ratingKey": "303", "sessionKey": "3", "parentThumb": "/library/metadata/300/thumb/1700000002",
         "duration": 245_000, "viewOffset": 61_000, "User": {"title": "Alex"},
         "Player": {"title": "Kitchen Speaker", "product": "Plexamp", "state": "paused", "local": True},
         "Session": {"id": "s3", "bandwidth": 1411, "location": "lan"}, "Media": [{"selected": True, "audioCodec": "flac"}]},
    ]


def png(color, w=60, h=90):
    raw = b"".join(b"\x00" + bytes(color) * w for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def out(self, code, body, ctype="application/json"):
        b = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        u = urlparse(self.path)
        if u.path == "/api/v2/pins":
            cid = self.headers.get("X-Plex-Client-Identifier")
            if not cid or not self.headers.get("X-Plex-Product"):
                return self.out(400, {"error": "client id and product needed"})
            pid = len(PINS) + 1000
            PINS[pid] = {"code": f"code{pid}x", "client": cid, "claimed": False}
            return self.out(201, {"id": pid, "code": PINS[pid]["code"], "authToken": None})
        return self.out(404, {"error": "not found"})

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path.startswith("/api/v2/pins/"):
            p = PINS.get(int(u.path.rsplit("/", 1)[1]))
            if not p or (q.get("code") or [""])[0] != p["code"] or self.headers.get("X-Plex-Client-Identifier") != p["client"]:
                return self.out(404, {"error": "no such pin"})
            return self.out(200, {"id": int(u.path.rsplit("/", 1)[1]), "code": p["code"], "authToken": TOKEN if p["claimed"] else None})
        if u.path == "/auth":            # the plex.tv sign-in page: the test "approves" by opening /auth?code=...
            for p in PINS.values():
                if p["code"] == (q.get("code") or [""])[0]:
                    p["claimed"] = True
                    return self.out(200, b"<html>Approved</html>", "text/html")
            return self.out(404, b"<html>No such code</html>", "text/html")
        if u.path == "/identity":
            return self.out(200, {"MediaContainer": {"machineIdentifier": "abc123", "version": "1.41.3.9314-a0bfb8370"}})
        tok = self.headers.get("X-Plex-Token") or (q.get("X-Plex-Token") or [""])[0]
        if tok != TOKEN:
            return self.out(401, b"<html>Unauthorized</html>", "text/html")
        if u.path == "/":
            return self.out(200, {"MediaContainer": {"friendlyName": "Media Server", "machineIdentifier": "abc123",
                                                     "version": "1.41.3.9314-a0bfb8370", "platform": "Linux"}})
        if u.path == "/status/sessions":
            items = default()
            if os.path.exists(FILE):
                try:
                    items = json.load(open(FILE))
                except ValueError:
                    pass
            return self.out(200, {"MediaContainer": {"size": len(items), "Metadata": items}})
        if u.path == "/photo/:/transcode":
            url = (q.get("url") or [""])[0]
            n = sum(map(ord, url))
            return self.out(200, png(((n * 37) % 200 + 40, (n * 91) % 200 + 40, (n * 53) % 200 + 40)), "image/png")
        return self.out(404, {"error": "not found"})


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
