"""HomeLab Manager watchdog (runs as root every 2 minutes from homelabmgr-watchdog.timer).

Keeps the web page up on its own:
  * nginx not running -> start it (after checking its settings with nginx -t)
  * the API not answering on 127.0.0.1:8088 twice in a row -> restart homelabmgr-api
Every action is written to the journal: journalctl -t homelabmgr-watchdog
"""
import os
import subprocess
import sys
import urllib.error
import urllib.request

STRIKES = "/run/homelabmgr-watchdog.strikes"


def log(msg):
    print(msg, flush=True)
    try:
        subprocess.run(["logger", "-t", "homelabmgr-watchdog", msg], timeout=5)
    except Exception:
        pass


def active(unit):
    return subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0


def api_ok():
    try:
        with urllib.request.urlopen("http://127.0.0.1:8088/api/version", timeout=8) as r:
            return r.status < 500
    except urllib.error.HTTPError as e:
        return e.code < 500           # it answered
    except Exception:
        return False


def main():
    # nginx
    if not active("nginx"):
        t = subprocess.run(["nginx", "-t"], capture_output=True, text=True, timeout=30)
        if t.returncode != 0:
            log("nginx is down and its settings don't pass nginx -t: " + " ".join(t.stderr.split())[-400:])
            # the Sites tab's file is the usual suspect: rewrite it from the saved sites and retry
            subprocess.run([sys.executable, "/opt/homelabmgr/nginxsite.py", "apply"], capture_output=True, timeout=600)
        r = subprocess.run(["systemctl", "restart", "nginx"], capture_output=True, text=True, timeout=60)
        log("nginx was down: started it" if r.returncode == 0 else "nginx was down and wouldn't start: " + r.stderr.strip()[-300:])
    # the API
    if not active("homelabmgr-api"):
        subprocess.run(["systemctl", "restart", "homelabmgr-api"], timeout=60)
        log("homelabmgr-api wasn't running: started it")
        return
    strikes = 0
    try:
        strikes = int(open(STRIKES).read() or 0)
    except (OSError, ValueError):
        pass
    if api_ok():
        if strikes:
            os.remove(STRIKES)
        return
    strikes += 1
    if strikes >= 2:
        log("homelabmgr-api stopped answering: restarted it")
        subprocess.run(["systemctl", "restart", "homelabmgr-api"], timeout=60)
        strikes = 0
    with open(STRIKES, "w") as f:
        f.write(str(strikes))


if __name__ == "__main__":
    main()
