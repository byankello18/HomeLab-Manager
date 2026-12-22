# A brand-new install: an empty data folder, one account, nothing set up. Every tab, every tab page and
# every Settings page is opened on a computer and a phone; none may throw an error or show undefined, NaN,
# null or [object Object]. Screenshots go to /tmp/t/fresh/. Prints OK or PROBLEM.
import os, re, shutil, signal, subprocess, sys, time, urllib.request
R = "/home/claude/updash2"
F = "/tmp/t/fresh"; shutil.rmtree(F, ignore_errors=True); os.makedirs(f"{F}/state"); os.makedirs(f"{F}/shots")
open(f"{F}/homelabmgr.conf", "w").write("SERVER_NAME='homelab.example.home'\nLAN_CIDR=192.0.2.0/24\nWEB_USER=admin\nALLOW_WEB_UPGRADE=y\nHTTPS=y\n")
env = dict(os.environ, HOMELABMGR_STATE=f"{F}/state", HOMELABMGR_OUT=f"{F}/state/status.json", HOMELABMGR_KEY=f"{F}/key",
           HOMELABMGR_KNOWN_HOSTS=f"{F}/kh", HOMELABMGR_PORT="8091", HOMELABMGR_CONF=f"{F}/homelabmgr.conf", HOMELABMGR_WEB=f"{F}/web",
           HOMELABMGR_UPGRADE_INBOX=f"{F}/inbox", HOMELABMGR_UPGRADE_OUT=f"{F}/out", HOMELABMGR_GITHUB_API="http://127.0.0.1:9")
shutil.copy("/tmp/t/key", f"{F}/key"); shutil.copy("/tmp/t/key.pub", f"{F}/key.pub")      # the test system's throwaway key
subprocess.run([sys.executable, f"{R}/server/auth.py", "set", "admin"], input=b"correct horse", env=env, check=True, capture_output=True)
proxy = open("/tmp/t/proxy.py").read().replace("127.0.0.1:8088", "127.0.0.1:8091")
open(f"{F}/proxy.py", "w").write(proxy)
api = subprocess.Popen([sys.executable, f"{R}/server/api.py"], env=env, stdout=open(f"{F}/api.log", "w"), stderr=subprocess.STDOUT, cwd=f"{R}/server")
px = subprocess.Popen([sys.executable, f"{F}/proxy.py", "full", "8098"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
B = "http://127.0.0.1:8098/"
bad = []
try:
    for _ in range(40):
        try: urllib.request.urlopen(B + "api/me", timeout=1); break
        except Exception: time.sleep(0.25)
    from playwright.sync_api import sync_playwright
    BAD_TXT = re.compile(r"\bundefined\b|\bNaN\b|\bnull\b|\[object Object\]")
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/usr/bin/google-chrome")
        for dev, vp in (("desk", (1440, 900)), ("phone", (390, 844))):
            pg = b.new_context(viewport={"width": vp[0], "height": vp[1]}).new_page(); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("console", lambda m: m.type == "error" and "401" not in m.text and "Failed to load resource" not in m.text and errs.append(m.text))
            pg.goto(B); pg.wait_for_timeout(1200)
            pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
            routes = pg.evaluate("""() => [...App.shown().flatMap(t => [t.id, ...(t.pages || []).map(p => t.id + '/' + p[0])]),
                                          ...App.settingsGroups.flatMap(g => (g.items || []).map(i => 'settings/' + i[0]))]""")
            for r in routes:
                pg.goto(B + "#" + r); pg.wait_for_timeout(900)
                txt = pg.inner_text("body")
                hit = BAD_TXT.search(txt)
                if hit: bad.append(f"{dev} #{r}: shows {hit.group(0)!r} near {txt[max(0, hit.start() - 40):hit.end() + 20]!r}")
                pg.screenshot(path=f"{F}/shots/{dev}-{r.replace('/', '_')}.png")
                if errs: bad.append(f"{dev} #{r}: {errs[:2]}"); errs.clear()
            print(dev, len(routes), "pages")
finally:
    api.send_signal(signal.SIGTERM); px.send_signal(signal.SIGTERM)
print("OK" if not bad else "PROBLEM: " + " | ".join(bad[:30]))
