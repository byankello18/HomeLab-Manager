# Tailscale subnet route: in use here, on standby behind another machine (named as Tailscale reports it),
# approved with nobody carrying it, or not approved; only the last is an alert. Server logic with made-up
# `tailscale status --json` answers, then the Settings page with each. Prints OK or PROBLEM.
import json, sys
sys.path.insert(0, "/home/claude/updash2/server")
import tailscale
R = "192.168.1.0/24"
me = lambda **k: {"HostName": "dash", "TailscaleIPs": ["100.64.0.5"], "AllowedIPs": ["100.64.0.5/32"], **k}
peer = lambda name, **k: {"HostName": name, "DNSName": name + ".tail1234.ts.net.", "Online": True, **k}
cases = {
    "active":       (me(PrimaryRoutes=[R], AllowedIPs=["100.64.0.5/32", R]), {"p1": peer("other-box")}),
    "standby":      (me(AllowedIPs=["100.64.0.5/32", R]), {"p1": peer("other-box", PrimaryRoutes=[R])}),
    "standby_unk":  (me(), {"p1": peer("other-box", PrimaryRoutes=["192.168.0.0/16"])}),       # a bigger network covers it
    "approved":     (me(AllowedIPs=["100.64.0.5/32", R]), {}),
    "not_approved": (me(), {"p1": peer("other-box", PrimaryRoutes=["10.0.0.0/24"])}),
}
want = {"active": ("active", "", True), "standby": ("standby", "other-box", True), "standby_unk": ("standby", "other-box", None),
        "approved": ("approved", "", True), "not_approved": ("not_approved", "", False)}
bad, results = [], {}
for k, (m, p) in cases.items():
    r = tailscale._route_state(R, m, p)
    results[k] = r
    if (r["route_state"], r["route_carrier"], r["route_approved"]) != want[k]: bad.append(f"{k}: {r}")
# alerts: only not approved
orig = tailscale.status
tailscale.load_conf = lambda: {"set_up": True, "advertise": True, "route": R}
tailscale._bin = lambda: "/usr/bin/tailscale"
for k, r in results.items():
    tailscale.status = lambda r=r: {"state": "connected", "advertise": True, "route": R, **r}
    try:
        al = [a["key"] for a in tailscale.health()] if hasattr(tailscale, "health") else None
    except Exception as e:
        al = str(e)
    if al is not None and (("ts:route" in al) != (k == "not_approved")): bad.append(f"alert for {k}: {al}")
tailscale.status = orig
# the page
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome")
    for k in ("standby", "not_approved"):
        pg = b.new_page(viewport={"width": 1440, "height": 900}); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        st = {"installed": True, "state": "connected", "version": "1.80.0", "tailnet": "example.ts.net", "dns_name": "dash.example.ts.net",
              "ips": ["100.64.0.5"], "name": "dash", "online": True, "advertise": True, "route": R, "forwarding": True, "set_up": True,
              "hostname": "dash", **results[k]}
        body = json.dumps(st)
        pg.route("**/api/tailscale", lambda route: route.fulfill(status=200, content_type="application/json", body=body))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        pg.goto("http://127.0.0.1:8099/#settings/tailscale"); pg.reload(); pg.wait_for_timeout(2500)
        txt = pg.inner_text("body")
        if k == "standby" and ("on standby · other-box is carrying it" not in txt or "not approved" in txt): bad.append(f"page standby: {[l for l in txt.splitlines() if 'route' in l.lower()]}")
        if k == "not_approved" and "not approved yet" not in txt: bad.append("page not approved")
        if k == "standby":
            pg.locator("text=on standby").first.scroll_into_view_if_needed()
            pg.screenshot(path="/tmp/t/ts-standby.png")
        if errs: bad.append(f"{k} errors: {errs}")
        pg.close()
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
