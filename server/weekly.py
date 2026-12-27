"""The weekly summary email: what it records day to day, and what goes in it.

Most of what the email says is read when it's built, from what the dashboard keeps anyway: alerts (90 days of
alert history), power events (a year), Veeam runs, DNS changes, TrueNAS's own traffic history, vCenter's
snapshots, and each website's certificate. What isn't kept anywhere is recorded here, every 10 minutes, in
weekly.json (kept 60 days):
  days     per day: each machine's disk use (VMs, vCenter-only VMs, TrueNAS pools), the rack's energy (from
           the UPS's power readings) and each website's checks and failed checks
  events   things that happened: updates installed (pending updates that went away), restarts (a boot time
           that moved), containers updated (a new image), VMs added or removed, this dashboard updated
  seen     what the last sample saw, to tell what changed
A section with nothing to say is left out, so a first email, before a week of records, is just shorter."""
import datetime, json, os, socket, ssl, tempfile, threading, time
import tlsctx

import collect

STATE_FILE = os.path.join(collect.STATE_DIR, "weekly.json")
KEEP_DAYS = 60
SAMPLE = 600
_lock = threading.Lock()
_started = False


def _read():
    try:
        with open(STATE_FILE) as f:
            d = json.load(f)
        if isinstance(d, dict):
            d.setdefault("days", {}); d.setdefault("events", []); d.setdefault("seen", {})
            return d
    except (OSError, ValueError):
        pass
    return {"days": {}, "events": [], "seen": {}}


def _write(d):
    fd, tmp = tempfile.mkstemp(dir=collect.STATE_DIR, prefix=".weekly-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, separators=(",", ":"))
    os.chmod(tmp, 0o640)
    os.replace(tmp, STATE_FILE)


# disk readings that aren't a connected VM's: vCenter-only VMs, Proxmox storage and containers, TrueNAS pools
_NOT_VM = ("vc:", "pvest:", "pve:", "pool:", "tn:")


def _day(t):
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d")


# ---------------------------------------------------------------- recording
def _vm_name(h):
    return h.get("name") or h.get("host", "")


def sample(now=None):
    """One look at everything: today's disk use, energy, website checks, and what changed since last time."""
    now = now or time.time()
    st = collect._read_status() or {}
    with _lock:
        d = _read()
        day = d["days"].setdefault(_day(now), {})
        seen, ev = d["seen"], []
        first = not seen

        # ---- disk use: each OS-connected machine, each vCenter-only VM, each TrueNAS pool
        disk = day.setdefault("disk", {})
        names = d.setdefault("names", {})
        if not seen.get("disk_local"):
            # 1.0.0-rc.4: a VM's disk is its own disks only, not shares mounted from elsewhere. Readings from
            # before counted the shares, so they're dropped and each VM starts fresh (storage readings stay)
            for dd in d["days"].values():
                for m in [m for m in dd.get("disk") or {} if not m.startswith(_NOT_VM)]:
                    del dd["disk"][m]
            seen["disk_local"] = 1
        hosts = [h for h in st.get("hosts") or [] if h.get("ok")]
        known = set()
        for h in hosts:
            ds = [x for x in h.get("disks") or [] if isinstance(x, dict) and x.get("size") and not x.get("net")]
            if ds:
                disk[h["host"]] = [sum(int(x.get("used") or 0) for x in ds), sum(int(x.get("size") or 0) for x in ds)]
                names[h["host"]] = _vm_name(h)
            known |= {str(h.get("host", "")).lower(), str(h.get("hostname", "")).lower(), str(h.get("name", "")).lower()} | set(h.get("ips") or [])
        vs = st.get("vsphere") or {}
        for m in vs.get("vms") or []:
            if m.get("storage") and not ({str(m.get("hostname") or "").lower(), str(m.get("name") or "").lower()} | set(m.get("ips") or [])) & known:
                disk["vc:" + m["id"]] = [int(m["storage"]), 0]
                names["vc:" + m["id"]] = m.get("name") or m["id"]
        # Proxmox: each storage (a shared one once), and each container the dashboard isn't connected to
        # (a container's disk use is real; a VM's isn't known without its OS)
        pve = []
        try:
            import proxmox
            pve = [x for x in proxmox.state()["servers"] if x.get("ok") and not x.get("duplicate")]
        except Exception:
            pass
        for x in pve:
            for r in x.get("storage") or []:
                if not r.get("total") or r.get("status") not in ("available", ""):
                    continue
                k = f"pvest:{x['id']}:{r['name']}" + ("" if r.get("shared") else f":{r['node']}")
                disk[k] = [int(r.get("used") or 0), int(r["total"])]
                names[k] = r["name"] if r.get("shared") else f"{r['name']} on {r['node']}"
            for g in x.get("guests") or []:
                if g.get("type") == "lxc" and g.get("disk_total") and not ({str(g.get("name") or "").lower(), str(g.get("hostname") or "").lower()} | set(g.get("ips") or [])) & known:
                    k = f"pve:{x['id']}:{g['vmid']}"
                    disk[k] = [int(g.get("disk") or 0), int(g["disk_total"])]
                    names[k] = g["name"]
        try:
            import truenas
            for s in truenas.state()["servers"]:
                for p in (s.get("pools") or []) if s.get("ok") else []:
                    k = f"pool:{s['id']}:{p['name']}"           # usable space (0.69.6); "tn:" readings were raw
                    disk[k] = [int(p.get("used") or 0), int(p.get("size") or 0)]
                    names[k] = p["name"]             # shown under its server's name
        except Exception:
            pass

        # ---- energy: the UPS's power readings since the last sample, added up
        try:
            import ups
            u = ups.state()
            cur = seen.get("ups_t") or 0
            pts = sorted(p for p in u.get("history") or [] if isinstance(p, list) and len(p) == 2 and p[0] > cur)
            prev = None
            for t, w in pts:
                if prev and 0 < t - prev[0] <= 1800 and isinstance(w, (int, float)):
                    dd = d["days"].setdefault(_day(t), {})
                    dd["wh"] = round(dd.get("wh", 0) + (w + prev[1]) / 2 * (t - prev[0]) / 3600, 1)
                    dd["wh_s"] = dd.get("wh_s", 0) + (t - prev[0])          # how long the readings cover
                prev = (t, w)
            if pts:
                seen["ups_t"] = pts[-1][0]
        except Exception:
            pass

        # ---- websites: each finished half-hour of checks, once
        try:
            import webmon
            last = seen.setdefault("site_b", {})
            for lid, r in webmon.state().items():
                for b, n, bad in r.get("hist") or []:
                    if b + 1800 <= now and b > last.get(lid, 0):
                        s = d["days"].setdefault(_day(b), {}).setdefault("sites", {}).setdefault(lid, [0, 0])
                        s[0] += int(n); s[1] += int(bad)
                        last[lid] = b
        except Exception:
            pass

        # ---- updates installed: a pending update that went away (not just replaced by a newer one)
        pend = seen.setdefault("pending", {})
        for h in hosts:
            if not isinstance(h.get("packages"), list):
                continue
            now_p = {str(p.get("name")): [str(p.get("new") or ""), bool(p.get("security"))] for p in h["packages"] if isinstance(p, dict)}
            old = pend.get(h["host"])
            if old is not None:
                gone = [(n, v) for n, v in old.items() if n not in now_p]
                if gone:
                    ev.append({"t": int(now), "kind": "updates", "host": h["host"], "name": _vm_name(h), "n": len(gone),
                               "sec": sum(1 for _, v in gone if v[1]), "win": h.get("os_family") == "windows",
                               "list": [n for n, _ in gone][:12]})
            pend[h["host"]] = now_p

        # ---- Proxmox: package updates installed on a node, Proxmox VE upgraded, nodes and guests restarted,
        # guests added or removed
        pver = seen.setdefault("pve_ver", {})
        boots = seen.setdefault("boot", {})
        pvms = seen.get("pve_vms")
        cur_vms = {}
        for x in pve:
            for nd in x.get("nodes") or []:
                if not nd.get("online"):
                    continue
                nk = f"pve:{x['id']}:n:{nd['name']}"
                u = nd.get("updates") or {}
                if isinstance(u.get("pkgs"), list) and u.get("count", 0) <= len(u["pkgs"]):
                    now_p = {p["name"]: [p.get("new") or "", False] for p in u["pkgs"]}
                    old = pend.get(nk)
                    if old is not None:
                        gone = [n_ for n_ in old if n_ not in now_p]
                        if gone:
                            ev.append({"t": int(now), "kind": "updates", "host": nk, "name": nd["name"], "n": len(gone), "sec": 0,
                                       "win": False, "pve": True, "list": gone[:12]})
                    pend[nk] = now_p
                v = str(nd.get("pve_version") or "")
                if v:
                    if pver.get(nk) and pver[nk] != v:
                        ev.append({"t": int(now), "kind": "pve", "name": nd["name"], "from": pver[nk], "to": v})
                    pver[nk] = v
                if nd.get("uptime"):
                    b = int(now - nd["uptime"])
                    if nk in boots and b - boots[nk] > 300:
                        ev.append({"t": b, "kind": "restart", "host": nk, "name": nd["name"]})
                    boots[nk] = b
            for g in x.get("guests") or []:
                gk = f"pve:{x['id']}:{g['vmid']}"
                cur_vms[gk] = [g["name"], g.get("node") or ""]
                if g.get("status") == "running" and g.get("uptime"):
                    b = int(now - g["uptime"])
                    if gk in boots and b - boots[gk] > 300:
                        ev.append({"t": b, "kind": "restart", "host": gk, "name": g["name"]})
                    boots[gk] = b
        if pve and all(x.get("ok") for x in pve):
            if pvms is not None:
                for k, (n_, node) in cur_vms.items():
                    if k not in pvms:
                        ev.append({"t": int(now), "kind": "vm_added", "name": n_, "on": node})
                for k, v in pvms.items():
                    if k not in cur_vms:
                        ev.append({"t": int(now), "kind": "vm_removed", "name": v[0]})
            seen["pve_vms"] = cur_vms

        # ---- restarts: a boot time that moved (OS-connected machines and vCenter VMs)
        for h in hosts:
            if isinstance(h.get("uptime"), (int, float)) and h.get("checked"):
                b = int(h["checked"] - h["uptime"])
                if h["host"] in boots and b - boots[h["host"]] > 300:
                    ev.append({"t": b, "kind": "restart", "host": h["host"], "name": _vm_name(h)})
                boots[h["host"]] = b

        # ---- containers updated: a container running a different image than before
        cons = seen.setdefault("containers", {})
        for h in hosts:
            for c in (h.get("docker") or {}).get("containers") or [] if isinstance(h.get("docker"), dict) else []:
                k, img = f"{h['host']}/{c.get('name')}", c.get("image_id") or ""
                if not img:
                    continue
                if k in cons and cons[k] != img:
                    ev.append({"t": int(now), "kind": "container", "host": h["host"], "name": c.get("name") or "", "vm": _vm_name(h)})
                cons[k] = img

        # ---- VMs added or removed, as vCenter sees them
        if vs.get("ok") and vs.get("vms") is not None:
            cur = {m["id"]: m.get("name") or m["id"] for m in vs["vms"]}
            old = seen.get("vms")
            if old is not None:
                for i, n in cur.items():
                    if i not in old:
                        host = next((m.get("host") for m in vs["vms"] if m["id"] == i), "")
                        ev.append({"t": int(now), "kind": "vm_added", "name": n, "on": host or ""})
                for i, n in old.items():
                    if i not in cur:
                        ev.append({"t": int(now), "kind": "vm_removed", "name": n})
            seen["vms"] = cur

        # ---- this dashboard updated
        try:
            import api_info
            v = api_info.current_version()
            if seen.get("version") and v != seen["version"] and v != "unknown":
                ev.append({"t": int(now), "kind": "dashboard", "from": seen["version"], "to": v})
            seen["version"] = v
        except Exception:
            pass

        if not first:
            d["events"] += ev
        cut = now - KEEP_DAYS * 86400
        d["events"] = [e for e in d["events"] if e.get("t", 0) >= cut][-3000:]
        d["days"] = {k: v for k, v in d["days"].items() if k >= _day(cut)}
        _write(d)


def start():
    global _started
    with _lock:
        if _started:
            return
        _started = True

    def loop():
        time.sleep(90)              # let the first readings come in
        while True:
            try:
                sample()
            except Exception:
                pass
            time.sleep(SAMPLE)
    threading.Thread(target=loop, daemon=True).start()


# ---------------------------------------------------------------- certificates (read when the email is built)
def cert_expiry(url, timeout=6):
    """When the certificate an https:// site shows expires (epoch), or None."""
    from urllib.parse import urlparse
    u = urlparse(url)
    if u.scheme != "https" or not u.hostname:
        return None
    ctx = tlsctx.insecure()           # homelab certificates are often self-signed: only the date matters here
    try:
        with socket.create_connection((u.hostname, u.port or 443), timeout=timeout) as raw:
            with ctx.wrap_socket(raw, server_hostname=u.hostname) as s:
                der = s.getpeercert(binary_form=True)
        from cryptography import x509
        c = x509.load_der_x509_certificate(der)
        na = getattr(c, "not_valid_after_utc", None) or c.not_valid_after.replace(tzinfo=datetime.timezone.utc)
        return int(na.timestamp())
    except Exception:
        return None


# ---------------------------------------------------------------- the summary
def _gb(b):
    return b / 1e9


def summary(now=None, days=7):
    """Everything the email says, as data: {start, end, numbers, disks, nas, plex, happened, changed, coming}."""
    now = now or time.time()
    start = now - days * 86400
    d = _read()
    st = collect._read_status() or {}
    out = {"start": int(start), "end": int(now), "numbers": {}, "disks": [], "nas": [], "pve": [], "plex": None, "happened": [], "changed": [], "coming": []}
    try:
        import plex
        out["plex"] = plex.week(start, now)
    except Exception:
        pass
    ev = [e for e in d["events"] if e.get("t", 0) >= start]

    # ---- the week in numbers
    upd = [e for e in ev if e["kind"] == "updates"]
    n = out["numbers"]
    n["updates"] = sum(e["n"] for e in upd)
    n["updates_vms"] = len({e["host"] for e in upd if not e.get("pve")})
    n["updates_nodes"] = len({e["host"] for e in upd if e.get("pve")})
    n["containers"] = sum(1 for e in ev if e["kind"] == "container")
    runs = []
    for srv in (st.get("veeam") or {}).values():
        for j in srv.get("jobs") or []:
            for r in j.get("runs") or []:
                if r.get("start", 0) >= start and r.get("result") in ("ok", "warn", "bad"):
                    runs.append((j.get("name") or "", r))
    try:                                   # Proxmox's backup jobs, as Veeam's
        import proxmox
        for x in proxmox.state()["servers"]:
            if x.get("ok") and not x.get("duplicate"):
                for j in (x.get("backups") or {}).get("jobs") or []:
                    for r in j.get("runs") or []:
                        if r.get("start", 0) >= start and r.get("result") in ("ok", "warn", "failed"):
                            runs.append((j.get("name") or "", {"start": r["start"], "result": "bad" if r["result"] == "failed" else r["result"],
                                                               "detail": r.get("error") or ""}))
    except Exception:
        pass
    n["backups"] = len(runs)
    n["backups_ok"] = sum(1 for _, r in runs if r["result"] == "ok")
    day_keys = sorted(k for k in d["days"] if _day(start) <= k <= _day(now))
    wh = sum(d["days"][k].get("wh") or 0 for k in day_keys)
    secs = sum(d["days"][k].get("wh_s") or 0 for k in day_keys)
    if wh and secs:
        n["kwh"] = round(wh / 1000, 1)
        n["watts"] = round(wh / (secs / 3600))
    checks = fails = 0
    for k in day_keys:
        for c_, f_ in (d["days"][k].get("sites") or {}).values():
            checks += c_; fails += f_
    if checks:
        n["uptime"] = round(100 * (checks - fails) / checks, 2)
        n["sites"] = len({lid for k in day_keys for lid in (d["days"][k].get("sites") or {})})
    import monitor
    hist = [h for h in monitor.history(3000) if h.get("t", 0) >= start]
    fired = [h for h in hist if h.get("kind") in ("problem", "held")]
    cleared = {h.get("key") for h in hist if h.get("kind") == "resolved"}
    n["alerts"] = len(fired)
    n["alerts_cleared"] = sum(1 for h in fired if h.get("key") in cleared)

    # ---- disk space: the change since the first day of the week each machine was seen
    if day_keys:
        first, last, fday, lday = {}, {}, {}, {}
        for k in day_keys:
            for m, v in (d["days"][k].get("disk") or {}).items():
                first.setdefault(m, v); fday.setdefault(m, k); last[m] = v; lday[m] = k
        # a change needs two days of readings; until then, only how full. (Storage doesn't count: the tile is the VMs')
        week = any(fday[m] != lday[m] for m in last if not m.startswith(("tn:", "pool:", "pvest:")))
        for m, v in last.items():
            if m.startswith("tn:"):
                continue
            ch = v[0] - first[m][0] if fday[m] != lday[m] else None
            row = {"key": m, "name": (d.get("names") or {}).get(m, m), "change": ch, "used": v[0], "size": v[1],
                   "pct": round(100 * v[0] / v[1]) if v[1] else None}
            if m.startswith("pool:") or m.startswith("pvest:"):
                row["server"] = m.split(":")[1]
            if v[1] and ch and ch > 0:
                span = max(1, (datetime.date.fromisoformat(lday[m]) - datetime.date.fromisoformat(fday[m])).days)
                row["full_in_days"] = round((v[1] - v[0]) / (ch / span))
            # storage (TrueNAS pools, Proxmox storage) on its own: VMs' disks live on it, so adding them up would count twice
            (out["nas"] if m.startswith("pool:") else out["pve"] if m.startswith("pvest:") else out["disks"]).append(row)
        if week:
            n["disk_change"] = sum(r["change"] for r in out["disks"] if r["change"] is not None)
            out["disks"] = sorted((r for r in out["disks"] if r["change"] is not None and abs(r["change"]) >= 100e6), key=lambda r: -abs(r["change"]))[:8]
        else:
            out["disks"] = []

    # ---- TrueNAS: each server's pools, and its traffic over the week (from TrueNAS itself)
    try:
        import truenas
        servers = {s["id"]: s for s in truenas.load_conf()}
        tn = {s["id"]: s for s in truenas.state()["servers"]}
        groups = []
        for sid, s in servers.items():
            pools = [r for r in out["nas"] if r.get("server") == sid]
            for r in pools:                    # its last scrub (or a resilver), as TrueNAS reports it
                tp = next((p for p in tn.get(sid, {}).get("pools") or [] if p.get("name") == r["name"]), None)
                sc = (tp or {}).get("scan")
                if sc and sc.get("function"):
                    r["scan"] = {"kind": sc["function"].lower(), "state": sc.get("state") or "", "end": sc.get("end"),
                                 "errors": sc.get("errors") or 0, "pct": sc.get("pct")}
            if not pools and not tn.get(sid, {}).get("ok"):
                continue
            tot = truenas.week_totals(s, days) if tn.get(sid, {}).get("ok") else None
            groups.append({"id": sid, "name": truenas.name_of(s), "pools": pools, "traffic": tot, "off": not tn.get(sid, {}).get("ok")})
        out["nas"] = groups
    except Exception:
        out["nas"] = []

    # ---- Proxmox: each connection's storage, like a TrueNAS server's pools
    try:
        import proxmox
        names_ = {x["id"]: x.get("cluster") or x.get("name") or x["id"] for x in proxmox.state()["servers"] if x.get("ok")}
        groups = {}
        for r in out["pve"]:
            groups.setdefault(r["server"], []).append(r)
        out["pve"] = [{"id": sid, "name": names_.get(sid, sid), "pools": rows} for sid, rows in groups.items()]
    except Exception:
        out["pve"] = []

    # ---- while you weren't looking: things that went wrong and came right
    hap = []
    keyed = {}
    for h in sorted(hist, key=lambda h: h.get("t", 0)):
        if h.get("cat") == "ups":
            continue                    # the UPS's own record of each outage says it better, below
        if h.get("kind") in ("problem", "held"):
            keyed[h.get("key")] = h
        elif h.get("kind") == "resolved" and h.get("key") in keyed:
            p = keyed.pop(h["key"])
            hap.append({"t": p["t"], "title": p.get("title", ""), "text": p.get("text", ""), "for": h["t"] - p["t"]})
    try:
        import ups
        for e in ups.events():
            if e.get("kind") == "battery" and e.get("start", 0) >= start and e.get("end"):
                hap.append({"t": e["start"], "title": f"Power out for {_dur(e['end'] - e['start'])}",
                            "text": f"the UPS got as low as {round(e['min_charge'])}%" if e.get("min_charge") is not None else "the UPS carried the rack", "power": True})
    except Exception:
        pass
    for e in ev:
        if e["kind"] == "restart":
            hap.append({"t": e["t"], "title": f"{e['name']} restarted", "text": ""})
    for name, r in runs:
        if r["result"] == "bad":
            later_ok = any(j == name and x["result"] == "ok" and x["start"] > r["start"] for j, x in runs)
            hap.append({"t": r["start"], "title": f"{name} failed", "text": (r.get("detail") or "")[:80] + (". Ran fine after." if later_ok else "")})
    out["happened"] = sorted(hap, key=lambda h: h["t"])[:10]

    # ---- what changed
    ch = out["changed"]
    pveu = [e for e in upd if e.get("pve")]
    lin = [e for e in upd if not e.get("win") and not e.get("pve")]
    win = [e for e in upd if e.get("win")]
    if lin:
        ch.append({"title": f"{sum(e['n'] for e in lin)} Linux package{'s' if sum(e['n'] for e in lin) != 1 else ''}",
                   "text": f"on {len({e['host'] for e in lin})} VM{'s' if len({e['host'] for e in lin}) != 1 else ''}"
                           + ({0: "", 1: ", 1 of them a security fix"}.get(sum(e['sec'] for e in lin), f", {sum(e['sec'] for e in lin)} of them security fixes")) + "."})
    if pveu:
        nn = sum(e["n"] for e in pveu)
        ch.append({"title": f"{nn} Proxmox package update{'s' if nn != 1 else ''}", "text": "on " + ", ".join(sorted({e['name'] for e in pveu})) + "."})
    for e in ev:
        if e["kind"] == "pve":
            ch.append({"title": f"Proxmox VE {e['from']} → {e['to']}", "text": f"on {e['name']}."})
    if win:
        ch.append({"title": f"{sum(e['n'] for e in win)} Windows update{'s' if sum(e['n'] for e in win) != 1 else ''}",
                   "text": "on " + ", ".join(sorted({e['name'] for e in win})) + "."})
    for e in ev:
        if e["kind"] == "vm_added":
            ch.append({"title": f"New VM: {e['name']}", "text": f"· added{' on ' + e['on'].split('.')[0] if e.get('on') else ''}."})
        elif e["kind"] == "vm_removed":
            ch.append({"title": f"VM removed: {e['name']}", "text": ""})
        elif e["kind"] == "dashboard":
            ch.append({"title": f"HomeLab Manager {e['from']} → {e['to']}", "text": ""})
    if n["containers"]:
        cs = sorted({e["name"] for e in ev if e["kind"] == "container"})
        ch.append({"title": f"{n['containers']} container update{'s' if n['containers'] != 1 else ''}", "text": "· " + ", ".join(cs[:6]) + ("…" if len(cs) > 6 else "") + "."})
    try:
        import dns
        dn = [h for h in dns.history(500) if h.get("at", 0) >= start and not h.get("undoes")]
        if dn:
            ch.append({"title": f"{len(dn)} DNS change{'s' if len(dn) != 1 else ''}", "text": "· " + "; ".join(h.get("summary", "") for h in dn[:3])[:120] + "."})
    except Exception:
        pass

    # ---- coming up
    co = out["coming"]
    for r in out["disks"] + [p for g in out["nas"] + out["pve"] for p in g["pools"]]:
        if r.get("full_in_days") is not None and r["full_in_days"] <= 30:
            co.append({"level": "bad" if r["full_in_days"] <= 10 else "warn", "title": f"{r['name']} fills up in about {r['full_in_days']} days", "text": "at this week's pace."})
    try:
        import links, webmon
        mon = webmon.state()
        for l in links.get().get("links") or []:
            if l.get("id") in mon and str(l.get("url", "")).startswith("https://"):
                exp = cert_expiry(l["url"])
                if exp and exp - now <= 30 * 86400:
                    left = int((exp - now) // 86400)
                    co.append({"level": "bad" if left <= 7 else "warn", "title": f"{l.get('name') or l['url']}'s certificate {'expired' if left < 0 else f'expires in {left} days'}",
                               "text": f"({datetime.datetime.fromtimestamp(exp).strftime('%b %-d')})."})
    except Exception:
        pass
    try:                                   # Proxmox snapshots about to pass the age limit, as vCenter's
        import proxmox
        ps = proxmox.state()
        plim = ps.get("snapshot_days") or 7
        for x in ps["servers"]:
            for g in x.get("guests") or [] if x.get("ok") and not x.get("duplicate") else []:
                for sn in g.get("snapshots") or []:
                    age = (now - (sn.get("time") or now)) / 86400
                    if plim - 7 < age < plim:
                        co.append({"level": "warn", "title": f"{g['name']}'s snapshot turns {plim} days old", "text": f"in {max(1, round(plim - age))} days."})
    except Exception:
        pass
    lim = (st.get("vsphere") or {}).get("snapshot_days") or 7
    for m in (st.get("vsphere") or {}).get("vms") or []:
        for sn in m.get("snapshots") or []:
            age = (now - (sn.get("created") or now)) / 86400
            if lim - 7 < age < lim:
                co.append({"level": "warn", "title": f"{m.get('name')}'s snapshot turns {lim} days old", "text": f"in {max(1, round(lim - age))} days."})
    return out


def _dur(s):
    s = int(s)
    if s < 60:
        return "under a minute"
    return f"{s // 60} minute{'s' if s // 60 != 1 else ''}" if s < 3600 else f"{s // 3600} h {s % 3600 // 60} min"
