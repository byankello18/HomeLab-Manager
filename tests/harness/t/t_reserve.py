# Network → DNS → IP map: reserving an address. One dialog: a free address offers Reserve IP Only (bookkeeping,
# kept here only) or Reserve with DNS (an A record); its Name works for both. A reserved address counts as
# used, leaves the Free list, opens as "Reserved" with Release, Save and Reserve with DNS (the record takes
# its place). No hover button. Refuses an address with an A record or one already reserved. Prints OK or PROBLEM.
import re
from playwright.sync_api import sync_playwright
B = "http://127.0.0.1:8099/"
bad = []
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1440, "height": 900}); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(B); pg.wait_for_timeout(1000)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(3000)
    post = lambda p, body: pg.evaluate("([p, b]) => fetch(p, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Homelabmgr': '1'}, body: JSON.stringify(b)}).then(async r => [r.status, await r.json()])", [p, body])
    get = lambda p: pg.evaluate("p => fetch(p).then(r => r.json())", p)
    st = get("/api/dns")
    for x in st.get("reserved") or []: post("/api/dns/release", {"ip": x["ip"]})
    sub = st["subnets"][0]["cidr"]; base = sub.split("/")[0].rsplit(".", 1)[0]
    taken = {r["ip"] for r in st["records"] if r["type"] == "A"} | {c["ip"] for c in st["clients"]}
    ip = next(f"{base}.{n}" for n in range(60, 250) if f"{base}.{n}" not in taken)
    rec_ip = next(r["ip"] for r in st["records"] if r["type"] == "A" and r["ip"].startswith(base + "."))
    used = lambda: int(re.search(r"(\d+)\s*used", pg.inner_text("#dn-main")).group(1))
    txt = lambda sel: pg.inner_text(sel).strip()
    shown = lambda sel: pg.locator(sel).is_visible()
    pg.goto(B + "#network/dns"); pg.wait_for_timeout(2500)
    if pg.locator("[data-dn-reserve], .dn-resbtn").count(): bad.append("the hover Reserve button is still there")
    before = used()
    pg.locator(f"tr[data-dn-row='{ip}'] td.ip").click(); pg.wait_for_timeout(400)
    if (txt("#dr-reserve"), txt("#dr-save")) != ("Reserve IP Only", "Reserve with DNS") or shown("#dr-delete"):
        bad.append(f"new address buttons: {txt('#dr-reserve')!r} {txt('#dr-save')!r} delete shown={shown('#dr-delete')}")
    pg.fill("#dr-name", "Office printer"); pg.wait_for_timeout(200)
    if "Reserve IP Only" not in txt("#dr-name-hint") or "office-printer" not in txt("#dr-name-hint"): bad.append(f"name hint {txt('#dr-name-hint')!r}")
    pg.fill("#dr-note", "upstairs"); pg.click("#dr-reserve"); pg.wait_for_timeout(1500)
    rv = get("/api/dns")["reserved"]
    if [(x["ip"], x["name"], x.get("note")) for x in rv] != [(ip, "Office printer", "upstairs")]: bad.append(f"not saved: {rv}")
    if any(r.get("ip") == ip for r in get("/api/dns")["records"]): bad.append("Reserve IP Only made a DNS record")
    if used() != before + 1: bad.append(f"used {before} → {used()}")
    if "Reserved" not in pg.locator(f"tr[data-dn-row='{ip}']").inner_text(): bad.append("no Reserved badge")
    pg.screenshot(path="/tmp/t/reserve-map.png")
    pg.click("[data-dn-filter=free]"); pg.wait_for_timeout(400)
    if pg.locator(f"tr[data-dn-row='{ip}']").count(): bad.append("still under Free")
    pg.click("[data-dn-filter=all]"); pg.wait_for_timeout(300)
    s, r = post("/api/dns/reserve", {"reservation": {"ip": rec_ip, "name": "x"}})
    if s != 400 or "DNS record" not in r.get("error", ""): bad.append(f"reserved an address with a record: {s} {r}")
    s, r = post("/api/dns/reserve", {"reservation": {"ip": ip, "name": "again"}})
    if s != 400: bad.append(f"reserved twice: {s}")
    # a reserved address opens as a reservation
    pg.locator(f"tr[data-dn-row='{ip}']").click(); pg.wait_for_timeout(400)
    if not txt("#dr-title").startswith("Reserved") or pg.input_value("#dr-name") != "Office printer" or shown("#dr-types"):
        bad.append(f"reservation dialog: {txt('#dr-title')!r} {pg.input_value('#dr-name')!r} types shown={shown('#dr-types')}")
    if (txt("#dr-delete"), txt("#dr-reserve"), txt("#dr-save")) != ("Release", "Save", "Reserve with DNS"): bad.append(f"reservation buttons {txt('#dr-delete')} {txt('#dr-reserve')} {txt('#dr-save')}")
    pg.screenshot(path="/tmp/t/reserve-dialog.png")
    pg.fill("#dr-name", "Label printer"); pg.click("#dr-reserve"); pg.wait_for_timeout(1200)
    if get("/api/dns")["reserved"][0]["name"] != "Label printer": bad.append("change not saved")
    pg.locator(f"tr[data-dn-row='{ip}']").click(); pg.wait_for_timeout(400)
    pg.fill("#dr-name", "label-printer"); pg.click("#dr-save"); pg.wait_for_timeout(2500)
    st = get("/api/dns")
    if st["reserved"]: bad.append(f"reservation stayed after Reserve with DNS: {st['reserved']}")
    rid = next((r["id"] for r in st["records"] if r.get("ip") == ip and r["name"] == "label-printer"), None)
    if not rid: bad.append("Reserve with DNS made no record")
    else: post("/api/dns/records/delete", {"id": rid})
    post("/api/dns/reserve", {"reservation": {"ip": ip, "name": "Temp"}})
    pg.reload(); pg.wait_for_timeout(2500)
    pg.locator(f"tr[data-dn-row='{ip}']").click(); pg.wait_for_timeout(400)
    pg.click("#dr-delete"); pg.wait_for_timeout(400); pg.click("#c-ok"); pg.wait_for_timeout(1200)
    if get("/api/dns")["reserved"]: bad.append("not released")
    hist = [e["summary"] for e in get("/api/dns/history")["history"][:8]]
    if not any(h.startswith("Released") for h in hist) or not any(h.startswith("Reserved") for h in hist): bad.append(f"history {hist}")
    pg.click("#dn-add"); pg.wait_for_timeout(400)
    pg.locator("input[name=dr-type][value=CNAME]").check(force=True); pg.wait_for_timeout(200)
    if shown("#dr-reserve") or txt("#dr-save") != "Add alias": bad.append(f"alias buttons {shown('#dr-reserve')} {txt('#dr-save')!r}")
    pg.keyboard.press("Escape")
    if errs: bad.append(f"errors {errs[:2]}")
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
