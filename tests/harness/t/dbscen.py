# The Dashboard with different things set up: the page's API answers are trimmed in the browser to match
import sys, json
from playwright.sync_api import sync_playwright
SC = {
    "full": set(),
    "proxmox-only": {"vsphere", "ups", "truenas", "bmc", "plex", "veeam", "links", "dns", "ts", "hosts-some"},
    "nothing": {"vsphere", "ups", "truenas", "bmc", "plex", "veeam", "links", "dns", "ts", "hosts", "proxmox"},
    "vcenter-ups": {"proxmox", "truenas", "plex", "links", "dns", "ts"},
    "ups-only": {"vsphere", "truenas", "bmc", "plex", "veeam", "links", "dns", "ts", "hosts", "proxmox"},
    "vms-only": {"vsphere", "ups", "truenas", "bmc", "plex", "veeam", "links", "dns", "ts", "proxmox"},
    "storage-ups": {"vsphere", "bmc", "plex", "veeam", "links", "dns", "ts", "hosts", "proxmox"},
}
only = sys.argv[1:] or list(SC)
def trim(off):
    def handle(route):
        r = route.fetch()
        path = route.request.url.split("8099")[1].split("?")[0]
        try:
            j = r.json()
        except Exception:
            return route.fulfill(response=r)
        if path == "/api/status":
            if "vsphere" in off: j.pop("vsphere", None)
            if "veeam" in off: j["veeam"] = {}
            if "hosts" in off: j["hosts"] = []
            if "hosts-some" in off: j["hosts"] = [h for h in j.get("hosts", []) if h.get("host") in ("jf.lan", "nginx.example.home")]
        for k, p in (("ups", "/api/ups"), ("truenas", "/api/truenas"), ("bmc", "/api/bmc"), ("proxmox", "/api/proxmox"), ("plex", "/api/plex")):
            if k in off and path == p:
                j = {"configured": False, "servers": [], "snapshot_days": 7}
        if "links" in off and path == "/api/links": j = {"links": [], "groups": []}
        if "links" in off and path == "/api/links/web": j = {"links": {}}
        if "dns" in off and path == "/api/dns": j = {"records": [], "zones": [], "clients": []}
        if "ts" in off and path == "/api/tailscale": j = {"state": "not_installed"}
        route.fulfill(status=r.status, headers={k: v for k, v in r.headers.items() if k.lower() not in ("etag", "content-length")}, body=json.dumps(j))
    return handle
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for name in only:
        for W in (1440, 390):
            pg = b.new_page(viewport={"width": W, "height": 900}); errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.route("**/api/**", trim(SC[name]))
            pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
            pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(3500)
            pg.goto("http://127.0.0.1:8099/#dashboard"); pg.wait_for_timeout(2500)
            pg.add_style_tag(content="*{animation:none!important;transition:none!important}"); pg.wait_for_timeout(300)
            pg.screenshot(path=f"/tmp/t/db-{name}-{W}.png", full_page=True)
            print(name, W, "errs", errs)
            pg.close()
