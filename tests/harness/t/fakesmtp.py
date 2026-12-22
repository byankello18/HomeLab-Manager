"""A fake SMTP server for the test system: python3 fakesmtp.py PORT
No encryption. AUTH PLAIN/LOGIN with user "mailer" / "app-password" (no sign-in also accepted). Each message
it gets is saved to /tmp/t/mail/<n>.eml."""
import base64, os, socketserver, sys, time

PORT = int(sys.argv[1])
OUT = "/tmp/t/mail"
os.makedirs(OUT, exist_ok=True)


class H(socketserver.StreamRequestHandler):
    def say(self, s):
        self.wfile.write((s + "\r\n").encode())

    def handle(self):
        self.say("220 fake.example.com ESMTP")
        authed, data, rcpt = False, None, []
        while True:
            line = self.rfile.readline()
            if not line:
                return
            cmd = line.decode(errors="replace").strip()
            up = cmd.upper()
            if up.startswith(("EHLO", "HELO")):
                self.wfile.write(b"250-fake.example.com\r\n250-AUTH PLAIN LOGIN\r\n250 SIZE 10000000\r\n")
            elif up.startswith("AUTH PLAIN"):
                raw = cmd.split(" ", 2)[2] if len(cmd.split(" ")) > 2 else self.rfile.readline().decode().strip()
                parts = base64.b64decode(raw).split(b"\0")
                if parts[1:] == [b"mailer", b"app-password"]:
                    authed = True; self.say("235 ok")
                else:
                    self.say("535 5.7.8 Authentication credentials invalid")
            elif up.startswith("AUTH LOGIN"):
                self.say("334 VXNlcm5hbWU6"); u = base64.b64decode(self.rfile.readline().strip())
                self.say("334 UGFzc3dvcmQ6"); p = base64.b64decode(self.rfile.readline().strip())
                if (u, p) == (b"mailer", b"app-password"):
                    authed = True; self.say("235 ok")
                else:
                    self.say("535 5.7.8 Authentication credentials invalid")
            elif up.startswith("MAIL FROM"):
                rcpt = []; self.say("250 ok")
            elif up.startswith("RCPT TO"):
                rcpt.append(cmd); self.say("250 ok")
            elif up == "DATA":
                self.say("354 go ahead")
                buf = []
                while True:
                    l = self.rfile.readline()
                    if l in (b".\r\n", b".\n", b""):
                        break
                    buf.append(l[1:] if l.startswith(b"..") else l)
                n = len(os.listdir(OUT)) + 1
                with open(os.path.join(OUT, f"{n:03d}.eml"), "wb") as f:
                    f.write(b"".join(buf))
                self.say(f"250 queued as {n} (authed={authed})")
            elif up == "QUIT":
                self.say("221 bye"); return
            elif up in ("RSET", "NOOP"):
                self.say("250 ok")
            elif up.startswith("STARTTLS"):
                self.say("454 TLS not available")
            else:
                self.say("502 not implemented")


class S(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


S(("127.0.0.1", PORT), H).serve_forever()
