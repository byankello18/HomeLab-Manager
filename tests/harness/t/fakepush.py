# fake push service: accepts Web Push POSTs, decrypts them with the test browser key, logs them
import json, os, struct, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, "/home/claude/updash2/server")
import webpush
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
K = json.load(open("/tmp/t/pushkey.json"))
ua = serialization.load_pem_private_key(K["priv"].encode(), None)
ua_pub = webpush._unb64(K["pub"]); auth = webpush._unb64(K["auth"])
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        b = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path.endswith("/gone"):
            self.send_response(410); self.end_headers(); return
        salt, idlen = b[:16], b[20]; as_pub = b[21:21+idlen]; body = b[21+idlen:]
        shared = ua.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
        ikm = webpush._hkdf(auth, shared, b"WebPush: info\x00"+ua_pub+as_pub, 32)
        cek = webpush._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16); nonce = webpush._hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
        msg = AESGCM(cek).decrypt(nonce, body, None)[:-1].decode()
        with open("/tmp/t/pushes.log", "a") as f: f.write(json.dumps({"urgency": self.headers.get("Urgency"), "auth": self.headers.get("Authorization", "")[:12], "msg": json.loads(msg)}) + "\n")
        self.send_response(201); self.end_headers()
import ssl
srv = ThreadingHTTPServer(("127.0.0.1", 8460), H)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain("/tmp/t/push.crt", "/tmp/t/push.key")
srv.socket = ctx.wrap_socket(srv.socket, server_side=True); srv.serve_forever()
