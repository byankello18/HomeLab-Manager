"""
The DNS tab: your subnets, IP addresses, host records (A, with PTR on the DC) and aliases (CNAME).

The dashboard keeps its own list (dns.json) and copies every change to the DNS servers linked in
Settings → Integrations: a Windows DNS server (the DC, over SSH and PowerShell; dnsdc.py) and a
UniFi gateway (its API; dnsunifi.py). Records changed on either one directly show up as
differences, each with a button to settle it one way or the other. UniFi's networks, DHCP
ranges and devices also fill in the IP map. Every change to the list goes into a history that
can undo it.

Reservations hold an address on the IP map without a DNS record (a printer, a spare for later): they
count as used and are skipped when the map suggests a free address. Bookkeeping only: they aren't sent
to the DNS servers or to UniFi. Giving the address an A record turns its reservation into the record.
"""
import ipaddress, json, os, random, re, secrets, socket, struct, subprocess, tempfile, threading, time
from concurrent.futures import ThreadPoolExecutor

import collect, dnsdc, dnsunifi

DNS_FILE = os.path.join(collect.STATE_DIR, "dns.json")
LINKS_FILE = os.path.join(collect.STATE_DIR, "dns-integrations.json")      # holds the UniFi API key: mode 600
HISTORY_FILE = os.path.join(collect.STATE_DIR, "dns-history.jsonl")
HOST_RE = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))*$")
ID_RE = re.compile(r"^[0-9a-f]{12}$")
MAX_RECORDS, MAX_SUBNETS, MAX_NOTE, MAX_RESERVED = 5000, 64, 80, 2000
PROVIDERS = ("dc", "unifi")
NAMES = {"dc": "the DC", "unifi": "UniFi"}
lock = threading.RLock()          # one change at a time, list and DNS servers together


# ---------- files ----------

def _write(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".dns-")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=1)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def load():
    try:
        with open(DNS_FILE) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    return {"zones": [z for z in d.get("zones") or [] if isinstance(z, str)],
            "subnets": [s for s in d.get("subnets") or [] if isinstance(s, dict) and s.get("cidr")],
            "records": [r for r in d.get("records") or [] if isinstance(r, dict) and ID_RE.match(str(r.get("id", "")))],
            "hidden": [c for c in d.get("hidden") or [] if isinstance(c, str)][:MAX_SUBNETS * 4],
            "reserved": [x for x in d.get("reserved") or [] if isinstance(x, dict) and isinstance(x.get("ip"), str)][:MAX_RESERVED]}


def save(d):
    _write(DNS_FILE, d)


def links():
    try:
        with open(LINKS_FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_links(d):
    _write(LINKS_FILE, d, 0o600)
    forget()
    _last.clear()                         # a different server now: don't show the old one's answers
    _seen.update(at=0, data=None)


def linked():
    """{"dc": provider, "unifi": provider} for the ones that are set up."""
    lk, out = links(), {}
    if (lk.get("dc") or {}).get("host"):
        h = collect.get_host(lk["dc"]["host"])
        if h:
            out["dc"] = dnsdc.DC(h)
    if (lk.get("unifi") or {}).get("url") and lk["unifi"].get("api_key"):
        u = lk["unifi"]
        out["unifi"] = dnsunifi.UniFi(u["url"], u["api_key"], u.get("site") or "default", u.get("verify") is True)
    return out


def public_links():
    """Integration settings for the page (never the API key itself)."""
    lk = links()
    dc, u = lk.get("dc") or {}, lk.get("unifi") or {}
    wins = [{"host": h["host"], "name": h.get("name") or ""} for h in collect.load_hosts() if h.get("os") == "windows"]
    return {"dc": {"host": dc.get("host") or "", "windows_servers": wins},
            "unifi": {"url": u.get("url") or "", "site": u.get("site") or "default", "verify": u.get("verify") is True,
                      "has_key": bool(u.get("api_key"))}}


# ---------- checking what's typed ----------

def fqdn(r):
    return f"{r['name']}.{r['zone']}"


def value(r):
    return r.get("ip") if r["type"] == "A" else r.get("target")


def clean_zones(text):
    zones = []
    for z in re.split(r"[\s,]+", str(text or "").strip().lower().rstrip(".")):
        z = z.strip(".")
        if not z:
            continue
        if not HOST_RE.match(z) or "." not in z and len(z) < 2:
            raise ValueError(f"{z} isn't a valid domain")
        if z not in zones:
            zones.append(z)
    if len(zones) > 12:
        raise ValueError("Up to 12 zones")
    return zones


def clean_record(entry, d):
    if not isinstance(entry, dict):
        raise ValueError("bad request")
    rtype = "CNAME" if entry.get("type") == "CNAME" else "A"
    zone = str(entry.get("zone") or "").lower()
    if zone not in d["zones"]:
        raise ValueError("Choose one of your zones")
    name = str(entry.get("name") or "").strip().lower().rstrip(".")
    if name.endswith("." + zone):
        name = name[: -len(zone) - 1]
    if not name or name == "@" or not HOST_RE.match(name):
        raise ValueError("Names use letters, numbers and hyphens (and dots between parts)")
    rec = {"id": str(entry.get("id") or "") or secrets.token_hex(6), "type": rtype, "zone": zone, "name": name}
    if rtype == "A":
        try:
            rec["ip"] = str(ipaddress.IPv4Address(str(entry.get("ip") or "").strip()))
        except ValueError:
            raise ValueError("Enter an IPv4 address, like 192.168.1.50")
        rec["ptr"] = entry.get("ptr") is not False
    else:
        t = str(entry.get("target") or "").strip().lower().rstrip(".")
        if t and "." not in t:
            t = f"{t}.{zone}"                    # "nas" → nas.<this zone>
        if not t or not HOST_RE.match(t):
            raise ValueError("Enter the name the alias points to, like server.example.lan")
        if t == fqdn(rec):
            raise ValueError("An alias can't point to itself")
        rec["target"] = t
    note = re.sub(r"\s+", " ", str(entry.get("note") or "")).strip()
    if len(note) > MAX_NOTE:
        raise ValueError(f"Keep the note to {MAX_NOTE} characters")
    if note:
        rec["note"] = note
    return rec


def clean_subnet(entry):
    if not isinstance(entry, dict):
        raise ValueError("bad request")
    try:
        net = ipaddress.IPv4Network(str(entry.get("cidr") or "").strip(), strict=False)
    except ValueError:
        raise ValueError("Enter a subnet like 192.168.1.0/24")
    if not 16 <= net.prefixlen <= 30:
        raise ValueError("Use a subnet from /16 to /30")
    out = {"cidr": str(net)}
    name = re.sub(r"\s+", " ", str(entry.get("name") or "")).strip()
    if len(name) > 40:
        raise ValueError("Keep the name to 40 characters")
    if name:
        out["name"] = name
    vlan = str(entry.get("vlan") or "").strip()
    if vlan:
        if not vlan.isdigit() or not 1 <= int(vlan) <= 4094:
            raise ValueError("A VLAN is a number from 1 to 4094")
        out["vlan"] = int(vlan)
    gw = str(entry.get("gateway") or "").strip()
    if gw:
        try:
            g = ipaddress.IPv4Address(gw)
        except ValueError:
            raise ValueError("The gateway isn't an IPv4 address")
        if g not in net:
            raise ValueError("The gateway has to be inside the subnet")
        out["gateway"] = str(g)
    ranges = []
    for r in entry.get("dhcp_ranges") or []:
        try:
            a, b = ipaddress.IPv4Address(str(r.get("start")).strip()), ipaddress.IPv4Address(str(r.get("end")).strip())
        except (ValueError, AttributeError):
            raise ValueError("Each DHCP range needs a first and last address")
        if a not in net or b not in net or a > b:
            raise ValueError(f"The DHCP range {a}–{b} isn't inside {net} (or is backwards)")
        ranges.append({"start": str(a), "end": str(b)})
    out["dhcp_ranges"] = ranges
    return out


# ---------- history (undo) ----------

def _log(action, summary, by, before=None, after=None, undoes=None, pushed=None):
    e = {"id": secrets.token_hex(6), "at": int(time.time()), "by": by or "", "action": action, "summary": summary,
         "before": before, "after": after}
    if undoes:
        e["undoes"] = undoes
    if pushed:
        e["pushed"] = pushed
    try:
        if os.path.getsize(HISTORY_FILE) > 1_000_000:
            os.replace(HISTORY_FILE, HISTORY_FILE + ".1")
    except OSError:
        pass
    with open(HISTORY_FILE, "a") as f:
        f.write(json.dumps(e) + "\n")
    return e


def history(limit=200):
    rows = []
    for path in (HISTORY_FILE + ".1", HISTORY_FILE):
        try:
            with open(path) as f:
                for line in f:
                    try:
                        rows.append(json.loads(line))
                    except ValueError:
                        pass
        except OSError:
            pass
    undone = {e.get("undoes") for e in rows if e.get("undoes")}
    for e in rows:
        e["undone"] = e["id"] in undone
    return rows[::-1][:limit]


def label(r):
    return f"{fqdn(r)} → {value(r)}"


# ---------- what each DNS server has (cached briefly) ----------

_cache, _cache_lock = {}, threading.Lock()
_last = {}          # the last answer from each server, kept by forget(): the IP map can show it while a new one loads
_busy = set()       # background refreshes running


def forget(which=None):
    with _cache_lock:
        for k in ([which] if which else list(_cache)):
            _cache.pop(k, None)


def fetch(which, prov, zones, fresh=False):
    """{"ok", "records": [...static...], "dynamic": [...], "error", "at"} from one DNS server."""
    with _cache_lock:
        c = _cache.get(which)
        if c and not fresh and time.time() - c["at"] < 60 and c["zones"] == zones:
            return c
    try:
        got = prov.list(zones)
        c = {"ok": True, "records": got["records"], "dynamic": got.get("dynamic", []),
             "missing_zones": got.get("missing_zones", []), "at": time.time(), "zones": zones}
    except Exception as e:      # any failure talking to it shows on the page, it never breaks the tab
        c = {"ok": False, "error": str(e), "records": [], "dynamic": [], "at": time.time(), "zones": zones}
    with _cache_lock:
        _cache[which] = c
        _last[which] = c
    return c


def _soon(key, fn):
    """Run fn in the background unless it's already running."""
    with _cache_lock:
        if key in _busy:
            return
        _busy.add(key)

    def run():
        try:
            fn()
        except Exception:
            pass
        finally:
            with _cache_lock:
                _busy.discard(key)
    threading.Thread(target=run, daemon=True).start()


def peek(which, prov, zones):
    """What the server had last, straight away (refreshed in the background when it's over a minute
    old). Only waits when there's nothing at all yet, or what there is is over 15 minutes old."""
    with _cache_lock:
        c = _last.get(which)
    if not c or c["zones"] != zones or time.time() - c["at"] > 900:
        return fetch(which, prov, zones)
    if time.time() - c["at"] > 60:
        _soon(which, lambda: fetch(which, prov, zones, fresh=True))
    return c


# UniFi won't let an alias point to another alias. For UniFi, an alias whose target is itself an
# alias in the list points straight to the end of the chain instead (same answer, one step shorter).
def chain_end(target, cnames):
    """Follow aliases in the list from `target` to the first name that isn't one."""
    seen = set()
    while target in cnames and target not in seen and len(seen) < 16:
        seen.add(target)
        target = cnames[target]
    return target


def _cnames(records):
    return {fqdn(r): r["target"] for r in records if r["type"] == "CNAME"}


def value_for(which, r, cnames):
    """What a record should look like on that server."""
    if which == "unifi" and r["type"] == "CNAME":
        return chain_end(r["target"], cnames)
    return value(r)


def compare(mine, theirs, which=None):
    """Differences between the list and one DNS server, by name."""
    cn = _cnames(mine)
    mine = [dict(r, target=value_for(which, r, cn)) if r["type"] == "CNAME" else r for r in mine]
    a = {fqdn(r): r for r in mine}
    b = {}
    for r in theirs:
        b.setdefault(r["fqdn"], r)
    missing = [{"fqdn": k, "type": r["type"], "value": value(r), "id": r["id"]} for k, r in a.items() if k not in b]
    extra = [{"fqdn": k, "type": r["type"], "value": r["value"]} for k, r in b.items() if k not in a]
    differs = [{"fqdn": k, "type": a[k]["type"], "value": value(a[k]), "id": a[k]["id"],
                "their_type": b[k]["type"], "their_value": b[k]["value"]}
               for k in a if k in b and (a[k]["type"] != b[k]["type"] or value(a[k]) != b[k]["value"])]
    return {"missing": missing, "extra": extra, "differs": differs,
            "count": len(missing) + len(extra) + len(differs)}


def sync_state(fresh=False):
    d, provs = load(), linked()
    out = {}
    with ThreadPoolExecutor(max_workers=2) as ex:
        got = dict(zip(provs, ex.map(lambda k: fetch(k, provs[k], d["zones"], fresh), provs)))
    for k, c in got.items():
        out[k] = {"name": NAMES[k], "ok": c["ok"], "error": c.get("error"), "checked": int(c["at"]),
                  "missing_zones": c.get("missing_zones", [])}
        if c["ok"]:
            out[k].update(compare(d["records"], c["records"], k))
    return out


# ---------- changing the list (and every linked DNS server with it) ----------

def _push(provs, ops, changed=()):
    """Send the same changes to every linked server. {which: None (ok) or error text}.
    `changed`: names whose record changed; aliases leading through them are refreshed on UniFi,
    where aliases point to the end of their chain."""
    if not (ops or changed) or not provs:
        return {}
    recs = load()["records"]
    cn = _cnames(recs)

    def for_server(k):
        if k != "unifi":
            return ops
        out = [dict(o, value=chain_end(o["value"], cn)) if o["op"] == "set" and o["type"] == "CNAME" else o for o in ops]
        done = {o["fqdn"] for o in out}
        for r in recs:      # aliases whose chain runs through a changed name
            if r["type"] == "CNAME" and fqdn(r) not in done and changed and _through(r["target"], set(changed), cn):
                out.append(dict(_op("set", r), value=chain_end(r["target"], cn)))
        return out

    def one(k):
        todo = for_server(k)
        if not todo:
            return None
        try:
            provs[k].apply(todo)
            return None
        except Exception as e:
            return str(e)
        finally:
            forget(k)
    with ThreadPoolExecutor(max_workers=2) as ex:
        return dict(zip(provs, ex.map(one, provs)))


def _through(target, names, cn):
    seen = set()
    while target not in seen and len(seen) < 16:
        if target in names:
            return True
        seen.add(target)
        if target not in cn:
            return False
        target = cn[target]
    return False


def _aliases_in(ops):
    return {o["fqdn"] for o in ops if o["type"] == "CNAME"}


def _op(kind, r):
    o = {"op": kind, "fqdn": fqdn(r), "zone": r["zone"], "name": r["name"], "type": r["type"], "value": value(r)}
    if r["type"] == "A":
        o["ptr"] = r.get("ptr", True)
    return o


def _taken(d, rec, ignore_id=None):
    k = fqdn(rec)
    return next((r for r in d["records"] if r["id"] != ignore_id and fqdn(r) == k), None)


def save_record(entry, by, only=None):
    """Add (no id) or change a record. Returns (record, {server: error or None})."""
    with lock:
        d = load()
        rid = str((entry or {}).get("id") or "")
        old = next((r for r in d["records"] if r["id"] == rid), None) if rid else None
        if rid and not old:
            raise ValueError("That record no longer exists")
        rec = clean_record(dict(entry, id=rid or None), d)
        site = entry.get("site") if entry.get("site") else (old or {}).get("site")
        if site and rec["type"] == "CNAME":
            rec["site"] = str(site)               # made for a site on the Sites tab
        if _taken(d, rec, rid):
            raise ValueError(f"{fqdn(rec)} already exists")
        if rec["type"] == "CNAME":
            cn = _cnames([r for r in d["records"] if r["id"] != rid] + [rec])
            seen, t = {fqdn(rec)}, rec["target"]
            while t in cn and t not in seen:
                seen.add(t); t = cn[t]
            if t in seen:
                raise ValueError("That would make aliases point at each other in a loop")
        if not old and len(d["records"]) >= MAX_RECORDS:
            raise ValueError("That's as many records as the list holds")
        if old and old == rec:
            return rec, {}
        d["records"] = [rec if r["id"] == rid else r for r in d["records"]] if old else d["records"] + [rec]
        was = next((x for x in d["reserved"] if rec["type"] == "A" and x["ip"] == rec.get("ip")), None)
        if was:                                   # the address had a reservation: the record takes its place
            d["reserved"] = [x for x in d["reserved"] if x is not was]
        save(d)
        if was:
            _log("release", f"Released {was['ip']} ({was['name']}): it's {fqdn(rec)} now", by, before=was)
        provs = {k: v for k, v in linked().items() if only is None or k in only}
        dns_changed = not old or {**old, "note": None} != {**rec, "note": None}
        ops = ([_op("delete", old)] if old and fqdn(old) != fqdn(rec) else []) + [_op("set", rec)] if dns_changed else []
        res = _push(provs, ops, _aliases_in(ops))
        _log("edit" if old else "add", (f"Changed {label(old)} to {label(rec)}" if old else f"Added {label(rec)}"),
             by, before=old, after=rec, pushed=res or None)
        return rec, res


def delete_record(rid, by, keep_on=()):
    """Remove a record from the list and from the linked servers (except those in keep_on)."""
    with lock:
        d = load()
        old = next((r for r in d["records"] if r["id"] == rid), None)
        if not old:
            raise ValueError("That record no longer exists")
        d["records"] = [r for r in d["records"] if r["id"] != rid]
        save(d)
        ops = [_op("delete", old)]
        res = _push({k: v for k, v in linked().items() if k not in keep_on}, ops, _aliases_in(ops))
        _log("delete", f"Deleted {label(old)}", by, before=old, pushed=res or None)
        return res


def clear_records(by):
    """Empty the list, to start over. Nothing on the linked DNS servers is touched."""
    with lock:
        d = load()
        n = len(d["records"])
        d["records"] = []
        save(d)
        _log("clear", f"Emptied the list ({n} record{'s' if n != 1 else ''}); the DNS servers weren't changed", by)
        forget()
        return n


def undo(eid, by):
    with lock:
        e = next((x for x in history(1000) if x["id"] == eid), None)
        if not e or e["action"] not in ("add", "edit", "delete"):
            raise ValueError("That change can't be undone")
        if e.get("undone"):
            raise ValueError("That change was already undone")
        d = load()
        cur = {r["id"]: r for r in d["records"]}
        before, after = e.get("before"), e.get("after")
        if after and cur.get(after["id"]) != after:
            raise ValueError("That record has changed since, so this can't be undone")
        if not after and before and before["id"] in cur:
            raise ValueError("That record is back already")
        if before and _taken(d, before, before["id"] if after else None):
            raise ValueError(f"{fqdn(before)} is in use by another record now")
        provs = linked()
        if before and after:
            d["records"] = [before if r["id"] == after["id"] else r for r in d["records"]]
            ops = ([_op("delete", after)] if fqdn(after) != fqdn(before) else []) + [_op("set", before)]
        elif after:
            d["records"] = [r for r in d["records"] if r["id"] != after["id"]]
            ops = [_op("delete", after)]
        else:
            d["records"].append(before)
            ops = [_op("set", before)]
        save(d)
        res = _push(provs, ops, _aliases_in(ops))
        _log("edit" if before and after else "delete" if after else "add", f"Undid: {e['summary']}", by,
             before=after, after=before, undoes=eid, pushed=res or None)
        return res


def resolve(which, action, fq, by):
    """Settle one difference with a linked server.
    push:   make the server match the list    adopt: make the list match the server
    remove: delete it from that server        drop:  delete it from the list (and the other server)"""
    with lock:
        provs = linked()
        if which not in provs:
            raise ValueError("That DNS server isn't linked")
        d = load()
        mine = next((r for r in d["records"] if fqdn(r) == fq), None)
        c = fetch(which, provs[which], d["zones"], fresh=True)
        if not c["ok"]:
            raise ValueError(f"Couldn't reach {NAMES[which]}: {c['error']}")
        theirs = next((r for r in c["records"] if r["fqdn"] == fq), None)
        if action == "push":
            if not mine:
                raise ValueError("That name isn't in the list")
            err = _push({which: provs[which]}, [_op("set", mine)]).get(which)
            _log("sync", f"Copied {label(mine)} to {NAMES[which]}", by, pushed={which: err})
        elif action == "remove":
            if not theirs:
                raise ValueError(f"{fq} isn't on {NAMES[which]} any more")
            err = _push({which: provs[which]}, [{"op": "delete", "fqdn": fq, "zone": theirs["zone"],
                                                 "name": theirs["name"], "type": theirs["type"], "value": theirs["value"]}]).get(which)
            _log("sync", f"Deleted {fq} → {theirs['value']} from {NAMES[which]}", by, pushed={which: err})
        elif action == "adopt":
            if not theirs:
                raise ValueError(f"{fq} isn't on {NAMES[which]} any more")
            entry = {"type": theirs["type"], "zone": theirs["zone"], "name": theirs["name"],
                     "ip" if theirs["type"] == "A" else "target": theirs["value"]}
            if mine:
                entry = dict(mine, **entry)
                entry.pop("ip" if theirs["type"] == "CNAME" else "target", None)
            _, res = save_record(entry, by)
            err = next((v for v in res.values() if v), None)
        elif action == "drop":
            if not mine:
                raise ValueError("That name isn't in the list")
            res = delete_record(mine["id"], by)
            err = next((v for v in res.values() if v), None)
        else:
            raise ValueError("bad request")
        if err:
            raise ValueError(f"Couldn't update {NAMES[which]}: {err}")


# ---- bringing in or copying everything at once: runs in the background, the page shows progress

job = {"running": False}
CHUNK = 20          # records per call to a DNS server (one SSH login to the DC each)


def _progress(**kw):
    job.update(kw)


def start_all(which, action, by):
    """Every difference with one server at once, in the background:
    push:  make it match the list (adds and changes; nothing there is deleted)
    adopt: take what only it has into the list (and copy each on to the other server where that
           has nothing by the name; where it has its own record, that's left as a difference)"""
    if action not in ("push", "adopt"):
        raise ValueError("bad request")
    with lock:
        if job.get("running"):
            raise ValueError("Something is already being copied; wait for it to finish")
        if which not in linked():
            raise ValueError("That DNS server isn't linked")
        job.clear()
        job.update(running=True, which=which, action=action, done=0, total=0, error=None, count=0,
                   started=time.time(), text=("Bringing in records from " if action == "adopt" else "Copying the list to ") + NAMES[which])
    threading.Thread(target=_run_all, args=(which, action, by), daemon=True).start()
    return dict(job)


def _chunks(lst):
    return [lst[i:i + CHUNK] for i in range(0, len(lst), CHUNK)]


def _run_all(which, action, by):
    try:
        with lock:
            n = (_push_all if action == "push" else _adopt_all)(which, by)
        _progress(count=n)
    except Exception as e:
        _progress(error=str(e))
    finally:
        forget()
        _progress(running=False, finished=time.time())


def _push_all(which, by):
    provs = linked()
    d = load()
    c = fetch(which, provs[which], d["zones"], fresh=True)
    if not c["ok"]:
        raise RuntimeError(f"Couldn't reach {NAMES[which]}: {c['error']}")
    diff = compare(d["records"], c["records"], which)
    byid = {r["id"]: r for r in d["records"]}
    recs = [byid[x["id"]] for x in diff["missing"] + diff["differs"]]
    _progress(total=len(recs))
    for part in _chunks(recs):
        err = _push({which: provs[which]}, [_op("set", r) for r in part]).get(which)
        if err:
            raise RuntimeError(f"Couldn't update {NAMES[which]}: {err}")
        _progress(done=job["done"] + len(part))
    if recs:
        _log("sync", f"Copied {len(recs)} record{'s' if len(recs) != 1 else ''} to {NAMES[which]}", by)
    return len(recs)


def _adopt_all(which, by):
    provs = linked()
    d = load()
    c = fetch(which, provs[which], d["zones"], fresh=True)
    if not c["ok"]:
        raise RuntimeError(f"Couldn't reach {NAMES[which]}: {c['error']}")
    others = {}
    for k, p in provs.items():
        if k != which:
            oc = fetch(k, p, d["zones"], fresh=True)
            others[k] = {r["fqdn"] for r in oc["records"]} if oc["ok"] else None
    new = []
    for x in compare(d["records"], c["records"], which)["extra"]:
        theirs = next(r for r in c["records"] if r["fqdn"] == x["fqdn"])
        try:
            rec = clean_record({"type": theirs["type"], "zone": theirs["zone"], "name": theirs["name"],
                                "ip" if theirs["type"] == "A" else "target": theirs["value"]}, d)
        except ValueError:
            continue
        if _taken(d, rec) or any(fqdn(r) == fqdn(rec) for r in new):
            continue
        new.append(rec)
    if not new:
        return 0
    d["records"] += new
    save(d)
    # copy on to the other server(s): only names they don't have yet
    pushed = {}
    for k, names in others.items():
        todo = [r for r in new if names is None or fqdn(r) not in names]
        _progress(total=len(todo), done=0, text=f"Copying {len(new)} record{'s' if len(new) != 1 else ''} from {NAMES[which]} to {NAMES[k]}")
        for part in _chunks(todo):
            err = _push({k: provs[k]}, [_op("set", r) for r in part]).get(k)
            for r in part:
                pushed[r["id"]] = {k: err}
            _progress(done=job["done"] + len(part))
    for r in new:
        _log("add", f"Added {label(r)} (from {NAMES[which]})", by, after=r, pushed=pushed.get(r["id"]))
    return len(new)


# ---------- aliases for the Sites tab ----------

def sync_site_aliases(site_list, app_name, by="Sites tab"):
    """Each turned-on site on the Sites tab whose address is in one of your zones gets an alias
    (CNAME) to the app's own address, so it leads to this VM. Aliases made this way follow the
    site: changed with it, removed with it. A name that already has a record of yours is left alone.
    Returns the names that couldn't get one because of that."""
    app_name = (app_name or "").lower()
    with lock:
        d = load()
        zones = sorted(d["zones"], key=len, reverse=True)
        want = {}
        for s in site_list:
            n = str(s.get("name") or "").lower()
            z = next((z for z in zones if n.endswith("." + z)), None)
            if s.get("enabled") and z and app_name and n != app_name:
                want[str(s.get("id"))] = (n[: -len(z) - 1], z)
        blocked = []
        for r in [r for r in d["records"] if r.get("site")]:
            w = want.get(r["site"])
            if not w or (r["name"], r["zone"]) != w:
                delete_record(r["id"], by)
            elif r.get("target") != app_name:
                save_record(dict(r, target=app_name), by)
        d = load()
        mine = {r.get("site") for r in d["records"] if r.get("site")}
        for sid, (name, zone) in want.items():
            if sid in mine:
                continue
            if any(r["name"] == name and r["zone"] == zone for r in d["records"]):
                blocked.append(f"{name}.{zone}")
                continue
            try:
                save_record({"type": "CNAME", "zone": zone, "name": name, "target": app_name,
                             "note": "for the Sites tab", "site": sid}, by)
            except ValueError:
                blocked.append(f"{name}.{zone}")
        return blocked


def site_aliases():
    """{site id: fqdn} of the aliases made for sites."""
    return {r["site"]: fqdn(r) for r in load()["records"] if r.get("site")}


# ---------- the tab's data ----------

def subnets(d, unifi_nets):
    """Your subnets merged with UniFi's networks (UniFi's gateway, VLAN and DHCP range win)."""
    out = {s["cidr"]: dict(s, source="manual") for s in d["subnets"]}
    for n in unifi_nets:
        mine = out.get(n["cidr"])
        merged = dict(mine or {}, **{k: v for k, v in n.items() if k != "name" and v not in (None, "", [])})
        merged.update(name=(mine or {}).get("name") or n.get("name") or "", source="both" if mine else "unifi")
        out[n["cidr"]] = merged
    hid = set(d.get("hidden") or [])
    for c, x in out.items():
        x["hidden"] = c in hid
    return sorted(out.values(), key=lambda s: ipaddress.IPv4Network(s["cidr"]))


_seen = {"at": 0, "data": None}


def _load_seen(p):
    try:
        data = {"ok": True, "networks": p.networks(), "clients": p.clients()}
    except Exception as e:
        data = {"ok": False, "error": str(e), "networks": [], "clients": []}
    _seen.update(at=time.time(), data=data)
    return data


def unifi_seen(fresh=False):
    """UniFi's networks and devices. Answers straight away with what it had (refreshing it in the
    background when it's over a minute old); waits only when there's nothing yet or it's very old."""
    p = linked().get("unifi")
    if not p:
        return {"ok": True, "networks": [], "clients": []}
    age = time.time() - _seen["at"]
    if fresh or _seen["data"] is None or age > 900:
        return _load_seen(p)
    if age > 60:
        _soon("seen", lambda: _load_seen(p))
    return _seen["data"]


_viewed = {"at": 0}


def keep_warm():
    """Keeps what the DC and UniFi have loaded, so the DNS tab opens straight away: every minute
    while someone has looked at it in the last 15 minutes, every 5 minutes otherwise."""
    def loop():
        time.sleep(0.5)
        while True:
            try:
                provs, zones = linked(), load()["zones"]
                if provs and zones:
                    with ThreadPoolExecutor(max_workers=3) as ex:
                        for k in provs:
                            ex.submit(fetch, k, provs[k], zones, True)
                        if "unifi" in provs:
                            ex.submit(_load_seen, provs["unifi"])
            except Exception:
                pass
            busy = time.time() - _viewed["at"] < 900
            slept = 0
            while slept < (55 if busy else 300):
                time.sleep(5); slept += 5
                if not busy and time.time() - _viewed["at"] < 10:
                    break       # someone just opened the tab
    threading.Thread(target=loop, daemon=True).start()


def _clean_reservation(entry):
    if not isinstance(entry, dict):
        raise ValueError("bad request")
    try:
        ip = str(ipaddress.IPv4Address(str(entry.get("ip") or "").strip()))
    except ValueError:
        raise ValueError("Enter an IPv4 address, like 192.168.1.50")
    name = re.sub(r"\s+", " ", str(entry.get("name") or "")).strip()
    if not name:
        raise ValueError("Give it a name, like Printer or Spare for the new NAS")
    if len(name) > 63:
        raise ValueError("Keep the name to 63 characters")
    note = re.sub(r"\s+", " ", str(entry.get("note") or "")).strip()
    if len(note) > MAX_NOTE:
        raise ValueError(f"Keep the note to {MAX_NOTE} characters")
    return {"ip": ip, "name": name, **({"note": note} if note else {})}


def reserve(entry, by, old_ip=None):
    """Reserve an address (or change a reservation: old_ip is the one being changed). Bookkeeping only."""
    with lock:
        d = load()
        r = _clean_reservation(entry)
        rec = next((x for x in d["records"] if x["type"] == "A" and x.get("ip") == r["ip"]), None)
        if rec:
            raise ValueError(f"{r['ip']} already has a DNS record: {fqdn(rec)}")
        if any(x["ip"] == r["ip"] for x in d["reserved"] if x["ip"] != old_ip):
            raise ValueError(f"{r['ip']} is already reserved")
        old = next((x for x in d["reserved"] if x["ip"] == old_ip), None) if old_ip else None
        if old_ip and not old:
            raise ValueError("That reservation no longer exists")
        if not old and len(d["reserved"]) >= MAX_RESERVED:
            raise ValueError("That's as many reservations as the list holds")
        r.update(by=by or "", at=int(time.time()) if not old else old.get("at") or int(time.time()))
        d["reserved"] = [r if x is old else x for x in d["reserved"]] if old else d["reserved"] + [r]
        save(d)
        _log("reserve", f"Changed the reservation for {r['ip']} ({r['name']})" if old else f"Reserved {r['ip']} ({r['name']})",
             by, before=old, after=r)
        return r


def release(ip, by):
    with lock:
        d = load()
        r = next((x for x in d["reserved"] if x["ip"] == str(ip or "").strip()), None)
        if not r:
            raise ValueError("That address isn't reserved")
        d["reserved"] = [x for x in d["reserved"] if x is not r]
        save(d)
        _log("release", f"Released {r['ip']} ({r['name']})", by, before=r)


def state():
    _viewed["at"] = time.time()
    d = load()
    lk = links()
    provs = linked()
    with ThreadPoolExecutor(max_workers=2) as ex:      # the DC and UniFi at the same time
        f_seen = ex.submit(unifi_seen)
        f_dc = ex.submit(peek, "dc", provs["dc"], d["zones"]) if "dc" in provs else None
        seen = f_seen.result()
        dyn = f_dc.result().get("dynamic", []) if f_dc else []
    return {"zones": d["zones"], "records": d["records"], "reserved": d["reserved"], "subnets": subnets(d, seen["networks"]),
            "clients": seen["clients"], "unifi_ok": seen["ok"], "unifi_error": seen.get("error"),
            "dynamic": dyn, "job": dict(job), "linked": {"dc": bool((lk.get("dc") or {}).get("host")) and "dc" in provs,
                                       "unifi": "unifi" in provs}}


def set_zones(text, by):
    with lock:
        d = load()
        zones = clean_zones(text)
        gone = [z for z in d["zones"] if z not in zones and any(r["zone"] == z for r in d["records"])]
        if gone:
            raise ValueError(f"{gone[0]} still has records in the list; delete them first")
        d["zones"] = zones
        save(d)
        forget()


def save_subnet(entry, old_cidr=None):
    with lock:
        d = load()
        s = clean_subnet(entry)
        others = [x for x in d["subnets"] if x["cidr"] != (old_cidr or s["cidr"])]
        if any(x["cidr"] == s["cidr"] for x in others):
            raise ValueError(f"{s['cidr']} is already on the list")
        if old_cidr is None and len(d["subnets"]) >= MAX_SUBNETS:
            raise ValueError("That's as many subnets as the list holds")
        idx = next((i for i, x in enumerate(d["subnets"]) if x["cidr"] == (old_cidr or s["cidr"])), None)
        if idx is None:
            d["subnets"].append(s)
        else:
            d["subnets"][idx] = s
        if old_cidr and old_cidr != s["cidr"] and old_cidr in d["hidden"]:
            d["hidden"] = [s["cidr"] if c == old_cidr else c for c in d["hidden"]]
        save(d)
        return s


def hide_subnet(cidr, hide):
    """Hide a network from the tabs on the DNS tab (or show it again). Kept by address, so it
    works for UniFi's networks too and survives UniFi renaming one."""
    try:
        cidr = str(ipaddress.IPv4Network(str(cidr or "").strip(), strict=False))
    except ValueError:
        raise ValueError("bad request")
    with lock:
        d = load()
        h = [c for c in d["hidden"] if c != cidr]
        if hide:
            if len(h) >= MAX_SUBNETS * 4:
                raise ValueError("That's as many hidden networks as the list holds")
            h.append(cidr)
        d["hidden"] = h
        save(d)


def delete_subnet(cidr):
    with lock:
        d = load()
        d["subnets"] = [x for x in d["subnets"] if x["cidr"] != cidr]
        save(d)


# ---------- ping (from this VM) ----------

def _checksum(b):
    if len(b) % 2:
        b += b"\0"
    s = sum(struct.unpack(f"!{len(b) // 2}H", b))
    s = (s >> 16) + (s & 0xFFFF)
    s += s >> 16
    return ~s & 0xFFFF


def _icmp(ip, kind, timeout=1.0):
    """One echo request. True/False, with the time; None if this kind of socket isn't allowed."""
    try:
        s = socket.socket(socket.AF_INET, kind, socket.IPPROTO_ICMP)
    except OSError:
        return None
    with s:
        ident, seq = random.randrange(1, 0xFFFF), random.randrange(1, 0xFFFF)
        payload = b"homelabmgr-ping!"
        pkt = struct.pack("!BBHHH", 8, 0, 0, ident, seq) + payload
        pkt = struct.pack("!BBHHH", 8, 0, _checksum(pkt), ident, seq) + payload
        t0 = time.monotonic()
        try:
            s.sendto(pkt, (ip, 0))
        except OSError:
            return False, None
        while True:
            left = timeout - (time.monotonic() - t0)
            if left <= 0:
                return False, None
            s.settimeout(left)
            try:
                data, addr = s.recvfrom(2048)
            except (socket.timeout, OSError):
                return False, None
            if addr[0] != ip:
                continue
            if kind == socket.SOCK_RAW:
                data = data[(data[0] & 0x0F) * 4:]          # skip the IP header
            if len(data) >= 8 and data[0] == 0 and (kind == socket.SOCK_DGRAM or struct.unpack("!HH", data[4:8]) == (ident, seq)):
                return True, round((time.monotonic() - t0) * 1000)


def _ping_cmd(ip):
    try:
        p = subprocess.run(["ping", "-c", "1", "-W", "1", "-n", ip], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if p.returncode not in (0, 1):
        return None                                        # ping itself failed (not allowed, ...)
    m = re.search(r"time[=<]([\d.]+)\s*ms", p.stdout)
    return p.returncode == 0, round(float(m.group(1))) if m and p.returncode == 0 else None


def ping(ips):
    """{ip: {"up", "ms"}}. ICMP straight from Python (an unprivileged ICMP socket, or a raw one
    with the service's CAP_NET_RAW); the ping command as a last resort."""
    def one(ip):
        got = _icmp(ip, socket.SOCK_DGRAM)
        if got is None:
            got = _icmp(ip, socket.SOCK_RAW)
        if got is None:
            got = _ping_cmd(ip)
        if got is None:
            raise RuntimeError("This VM doesn't let the dashboard ping. Run the installer again "
                               "(sudo ./install.sh) so its service may send pings.")
        return {"up": got[0], "ms": got[1]}
    with ThreadPoolExecutor(max_workers=32) as ex:
        return dict(zip(ips, ex.map(one, ips)))
