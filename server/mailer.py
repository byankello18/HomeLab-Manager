"""Email: the outgoing mail server (Settings → Integrations → Email) and the weekly summary that uses it
(Monitoring → Weekly Summary).

mail.json (mode 600) keeps {"smtp": {host, port, security: "starttls" | "ssl" | "none", username, password,
from, to: [addresses]}, "weekly": {on, day: "Sun", time: "08:00", mode: "auto" | "light" | "dark"},
"last_sent": epoch, "last_error": ""}. The password only ever goes back to the server it was saved for.
A background thread sends the weekly summary at its day and time (this server's time zone), once.

The email is plain HTML for mail apps: tables and inline styles, two columns side by side in a wide window
that stack on a phone (fluid columns, with Outlook-for-Windows tables in [if mso] comments), light or dark
(prefers-color-scheme, where the mail app supports it), in the dashboard's theme (Default or Frosted Glass).
A plain-text copy goes with it."""
import datetime, html, json, os, re, smtplib, ssl, tempfile, threading, time
import tlsctx
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

import collect

CONF_FILE = os.path.join(collect.STATE_DIR, "mail.json")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
ADDR_RE = re.compile(r"^[^@\s<>\"',;]{1,64}@[A-Za-z0-9.\-]{1,253}\.[A-Za-z]{2,}$")
HOST_RE = re.compile(r"^[A-Za-z0-9.\-]{1,253}$|^\[[0-9A-Fa-f:]+\]$")
_lock = threading.Lock()
_started = False


# ---------------------------------------------------------------- settings
def load():
    try:
        with open(CONF_FILE) as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(c):
    os.makedirs(collect.STATE_DIR, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=collect.STATE_DIR, prefix=".mail-")
    with os.fdopen(fd, "w") as f:
        json.dump(c, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONF_FILE)


def weekly_conf(c=None):
    w = (c or load()).get("weekly") or {}
    return {"on": bool(w.get("on")), "day": w.get("day") if w.get("day") in DAYS else "Sun",
            "time": w.get("time") if re.match(r"^([01]\d|2[0-3]):[0-5]\d$", str(w.get("time") or "")) else "08:00",
            "mode": w.get("mode") if w.get("mode") in ("auto", "light", "dark") else "auto"}


def public():
    c = load()
    s = c.get("smtp") or {}
    return {"smtp": {"host": s.get("host", ""), "port": s.get("port", 587), "security": s.get("security", "starttls"),
                     "username": s.get("username", ""), "has_password": bool(s.get("password")), "from": s.get("from", ""),
                     "to": s.get("to") or []} if s.get("host") else None,
            "weekly": weekly_conf(c), "last_sent": c.get("last_sent"), "last_error": c.get("last_error", ""),
            "next": next_send(c)}


def clean_smtp(body, old):
    sec = body.get("security") if body.get("security") in ("starttls", "ssl", "none") else "starttls"
    host = str(body.get("host") or "").strip()
    if not HOST_RE.match(host):
        raise ValueError("Enter the mail server's address, like smtp.example.com")
    try:
        port = int(body.get("port") or (465 if sec == "ssl" else 587))
    except (TypeError, ValueError):
        raise ValueError("The port should be a number")
    if not 1 <= port <= 65535:
        raise ValueError("The port should be 1 to 65535")
    user = str(body.get("username") or "").strip()
    if len(user) > 254 or any(ch in user for ch in "\r\n"):
        raise ValueError("That username can't be used")
    same = (host.lower(), port) == (str(old.get("host") or "").lower(), old.get("port"))
    pw = str(body.get("password") or "") or (old.get("password", "") if same else "")
    if user and not pw:
        raise ValueError("Type the password again: the server changed" if old.get("password") else "Enter the password (an app password, for most providers)")
    if len(pw) > 256 or any(ch in pw for ch in "\r\n"):
        raise ValueError("That password can't be used")
    frm = str(body.get("from") or "").strip()
    if not ADDR_RE.match(frm):
        raise ValueError("Enter the address it sends from, like homelab@example.com")
    to = [a.strip() for a in re.split(r"[,;\s]+", str(body.get("to") or "")) if a.strip()] if isinstance(body.get("to"), str) else \
         [str(a).strip() for a in body.get("to") or []]
    if not to or len(to) > 10 or not all(ADDR_RE.match(a) for a in to):
        raise ValueError("Enter one to ten addresses to send to")
    return {"host": host, "port": port, "security": sec, "username": user, "password": pw if user else "", "from": frm, "to": to}


def save_smtp(body):
    with _lock:
        c = load()
        c["smtp"] = clean_smtp(body, c.get("smtp") or {})
        c.pop("last_error", None)
        _save(c)
    return public()


def remove_smtp():
    with _lock:
        c = load()
        c.pop("smtp", None)
        c["weekly"] = dict(weekly_conf(c), on=False)
        _save(c)
    return public()


def save_weekly(body):
    with _lock:
        c = load()
        if body.get("on") and not (c.get("smtp") or {}).get("host"):
            raise ValueError("Set up Email in Settings → Integrations first")
        w = weekly_conf({"weekly": {**weekly_conf(c), **{k: body[k] for k in ("on", "day", "time", "mode") if k in body}}})
        if "day" in body and body["day"] not in DAYS or "time" in body and w["time"] != body["time"]:
            raise ValueError("Pick a day and a time")
        c["weekly"] = w
        _save(c)
    return public()


# ---------------------------------------------------------------- sending
def send(subject, html_body, text_body, smtp=None, images=None):
    s = smtp or (load().get("smtp") or {})
    if not s.get("host"):
        raise ValueError("Email isn't set up (Settings → Integrations → Email)")
    m = EmailMessage()
    m["Subject"] = subject
    m["From"] = formataddr(("HomeLab Manager", s["from"]))
    m["To"] = ", ".join(s["to"])
    m["Message-ID"] = make_msgid(domain=s["from"].split("@")[1])
    m["Date"] = datetime.datetime.now().astimezone().strftime("%a, %d %b %Y %H:%M:%S %z")
    m.set_content(text_body)
    m.add_alternative(html_body, subtype="html")
    for cid, png in (images or {}).items():          # pictures the HTML shows as cid:<name> (the logo)
        m.get_payload()[1].add_related(png, maintype="image", subtype="png", cid=f"<{cid}>")
    ctx = tlsctx.verified()
    try:
        if s["security"] == "ssl":
            srv = smtplib.SMTP_SSL(s["host"].strip("[]"), s["port"], timeout=30, context=ctx)
        else:
            srv = smtplib.SMTP(s["host"].strip("[]"), s["port"], timeout=30)
        with srv:
            srv.ehlo()
            if s["security"] == "starttls":
                srv.starttls(context=ctx)
                srv.ehlo()
            if s.get("username"):
                srv.login(s["username"], s["password"])
            srv.send_message(m)
    except smtplib.SMTPAuthenticationError:
        raise ValueError("The mail server refused the username or password (most providers want an app password)")
    except smtplib.SMTPNotSupportedError:
        raise ValueError("The mail server doesn't offer STARTTLS on that port: try SSL/TLS on port 465")
    except ssl.SSLCertVerificationError:
        raise ValueError("The mail server's certificate isn't trusted")
    except (smtplib.SMTPException, OSError) as e:
        raise ValueError(f"Couldn't send: {e}")


def send_test(body=None):
    c = load()
    s = clean_smtp(body, c.get("smtp") or {}) if body else c.get("smtp")
    if not s:
        raise ValueError("Email isn't set up yet")
    send("HomeLab Manager: test email",
         '<p style="font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;font-size:15px">'
         "Email works. The weekly summary will arrive like this.</p>",
         "Email works. The weekly summary will arrive like this.", s)


def next_send(c=None, now=None):
    c = c or load()
    w = weekly_conf(c)
    if not w["on"] or not (c.get("smtp") or {}).get("host"):
        return None
    now = now or time.time()
    t = datetime.datetime.fromtimestamp(now)
    hh, mm = map(int, w["time"].split(":"))
    slot = (t - datetime.timedelta(days=(t.weekday() - DAYS.index(w["day"])) % 7)).replace(hour=hh, minute=mm, second=0, microsecond=0)
    if slot.timestamp() <= now:
        slot += datetime.timedelta(days=7)
    return int(slot.timestamp())


def send_weekly():
    import brand, weekly
    c = load()
    sm = weekly.summary()
    icon = brand.app_icon("192")
    subject, html_body, text_body = render(sm, weekly_conf(c)["mode"], brand.theme(), brand.get().get("name") or "HomeLab Manager",
                                           logo="cid:applogo" if icon else None)
    send(subject, html_body, text_body, images={"applogo": icon} if icon else None)
    with _lock:
        c = load()
        c["last_sent"] = int(time.time())
        c.pop("last_error", None)
        _save(c)
    return subject


def start():
    global _started
    with _lock:
        if _started:
            return
        _started = True

    def loop():
        while True:
            time.sleep(60)
            try:
                c = load()
                w = weekly_conf(c)
                if not w["on"] or not (c.get("smtp") or {}).get("host"):
                    continue
                now = time.time()
                last_slot = next_send(c, now - 7 * 86400)          # the slot that has most recently come round
                if last_slot and last_slot <= now < last_slot + 6 * 3600 and (c.get("last_sent") or 0) < last_slot:
                    try:
                        send_weekly()
                    except Exception as e:
                        with _lock:
                            c = load()
                            c["last_error"] = str(e)[:300]
                            c["last_sent"] = int(now)           # don't retry every minute; the error shows in Settings
                            _save(c)
                        try:
                            import monitor
                            monitor.notify("problem", "Weekly summary", f"Couldn't send: {e}"[:200], "warn", "/#settings/alerts", cat="settings")
                        except Exception:
                            pass
            except Exception:
                pass
    threading.Thread(target=loop, daemon=True).start()


# ---------------------------------------------------------------- the email
LIGHT = {"bg": "#e9ecf1", "card": "#ffffff", "line": "#e1e5eb", "tile": "#f4f6f9", "tx": "#1a1f27", "sub": "#4b5563", "mut": "#616b7a",
         "trk": "#eef0f4", "teal": "#0f8f84", "blue": "#2563eb", "violet": "#6d28d9", "amber": "#b45309", "red": "#dc2626", "orange": "#d97706"}
DARK = {"bg": "#0e1115", "card": "#161a20", "line": "#29303a", "tile": "#1c2128", "tx": "#e6e9ee", "sub": "#a6afbb", "mut": "#8b95a3",
        "trk": "#262c35", "teal": "#2dd4bf", "blue": "#58a6ff", "violet": "#a78bfa", "amber": "#f0b45b", "red": "#f0716b", "orange": "#e0a23a"}
GLASS_LIGHT = dict(LIGHT, bg="#eef0f6", card="rgba(255,255,255,0.72)", line="rgba(255,255,255,0.9)", tile="rgba(255,255,255,0.6)",
                   bgimg="radial-gradient(600px 500px at 0% 0%, rgba(14,165,164,.22), transparent 70%), radial-gradient(600px 500px at 100% 8%, rgba(124,58,237,.18), transparent 70%), radial-gradient(700px 600px at 45% 100%, rgba(219,39,119,.12), transparent 70%)")
GLASS_DARK = dict(DARK, bg="#07080c", card="rgba(255,255,255,0.055)", line="rgba(255,255,255,0.10)", tile="rgba(255,255,255,0.05)", trk="rgba(255,255,255,0.08)",
                  bgimg="radial-gradient(600px 600px at 0% 0%, rgba(14,165,164,.32), transparent 68%), radial-gradient(600px 600px at 100% 8%, rgba(124,58,237,.30), transparent 68%), radial-gradient(700px 600px at 45% 100%, rgba(219,39,119,.20), transparent 68%)")
FONT = "-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
ROLES = ("bg", "card", "line", "tile", "tx", "sub", "mut", "trk", "teal", "blue", "violet", "amber", "red", "orange")


def _size(b):
    b = float(b)
    for u in ("B", "KB", "MB", "GB", "TB", "PB"):
        if abs(b) < 1000 or u == "PB":
            return f"{b:.0f} {u}" if u in ("B", "KB", "MB") or abs(b) >= 10 else f"{b:.1f} {u}"
        b /= 1000


def _scrub(r, now=None):
    """A pool's last scrub, as (words, role): its date and errors, one that's running, a resilver, or none lately."""
    sc = r.get("scan")
    if not sc:
        return None
    now = now or time.time()
    if sc["state"] == "SCANNING":
        pct = f", {round(sc['pct'])}% done" if sc.get("pct") is not None else ""
        return (f"resilvering{pct}", "orange") if sc["kind"] == "resilver" else (f"scrub running{pct}", "mut")
    if sc["kind"] != "scrub" or not sc.get("end"):
        return None
    when = datetime.datetime.fromtimestamp(sc["end"]).strftime("%b %-d")
    if sc["errors"]:
        return f"last scrub {when} found {sc['errors']} error{'s' if sc['errors'] != 1 else ''}", "red"
    weeks = int((now - sc["end"]) // (7 * 86400))
    if weeks >= 5:
        return f"no scrub in {weeks} weeks (last {when})", "orange"
    return f"last scrub {when}, no errors", "mut"


def _where_upd(n):
    """ "2 VMs", "1 Proxmox node", "2 VMs and 1 Proxmox node" """
    v, nd = n.get("updates_vms", 0), n.get("updates_nodes", 0)
    parts = ([f"{v} VM{'s' if v != 1 else ''}"] if v or not nd else []) + ([f"{nd} Proxmox node{'s' if nd != 1 else ''}"] if nd else [])
    return " and ".join(parts)


def _signed(b):
    return ("+" if b >= 0 else "−") + _size(abs(b))


def _when(t):
    d = datetime.datetime.fromtimestamp(t)
    return d.strftime("%a %-I:%M %p")


def _hm(secs):
    m = round((secs or 0) / 60)
    return f"{m // 60} h {m % 60} min" if m >= 60 and m % 60 else f"{m // 60} h" if m >= 60 else f"{max(1, m)} min"


def render(sm, mode="auto", theme="default", app_name="HomeLab Manager", logo=None):
    """(subject, html, text) for a summary from weekly.summary()."""
    glass = theme == "glass"
    base = (GLASS_DARK if glass else DARK) if mode == "dark" else (GLASS_LIGHT if glass else LIGHT)
    dark = GLASS_DARK if glass else DARK
    P = base
    e = html.escape
    n = sm["numbers"]

    # ---- the subject: the headline numbers
    bits = []
    if n.get("updates"):
        bits.append(f"{n['updates']} update{'s' if n['updates'] != 1 else ''}")
    outages = sum(1 for h in sm["happened"] if h.get("power"))
    if outages:
        bits.append(f"{outages} outage{'s' if outages != 1 else ''}")
    if sm["coming"]:
        bits.append(f"{len(sm['coming'])} thing{'s' if len(sm['coming']) != 1 else ''} coming up")
    quiet = not sm["happened"] and not sm["coming"]
    subject = "Your homelab this week: " + (", ".join(bits) if bits else "all quiet")
    start = datetime.datetime.fromtimestamp(sm["start"] + 9 * 3600)     # a morning send covers up to the day before
    end = datetime.datetime.fromtimestamp(sm["end"] - 9 * 3600)
    span = f"{start.strftime('%a %b %-d')} – {end.strftime('%a %b %-d')}"

    # ---- pieces (each colour is also a class, so dark mode can swap it)
    def c(role):
        return f"color:{P[role]}"

    def h2(t):
        return f'<div class="mut" style="font-size:12px;letter-spacing:.08em;text-transform:uppercase;font-weight:700;{c("mut")};padding:0 0 10px">{e(t)}</div>'

    def card(inner, pad="20px 24px"):
        glassfx = "-webkit-backdrop-filter:blur(22px);backdrop-filter:blur(22px);" if glass else ""
        return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="border-collapse:separate">'
                f'<tr><td class="card" style="background:{P["card"]};border:1px solid {P["line"]};border-radius:16px;padding:{pad};{glassfx}">{inner}</td></tr></table>')

    def gap(h=14):
        return f'<div style="height:{h}px;line-height:{h}px;font-size:1px">&nbsp;</div>'

    def two(a, b):
        """Side by side when there's room (and in Outlook for Windows), stacked on a phone."""
        if not a or not b:
            return (a or b or "") and (a or b) + gap()
        col = '<div class="col" style="display:inline-block;width:100%;max-width:440px;vertical-align:top;font-size:14px">'
        return ('<div class="row" style="font-size:0;text-align:left">'
                '<!--[if mso]><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td width="50%" valign="top" style="padding-right:7px"><![endif]-->'
                f'{col}<div class="cl" style="padding:0 7px 14px 0">{a}</div></div>'
                '<!--[if mso]></td><td width="50%" valign="top" style="padding-left:7px"><![endif]-->'
                f'{col}<div class="cr" style="padding:0 0 14px 7px">{b}</div></div>'
                '<!--[if mso]></td></tr></table><![endif]--></div>')

    def tile(v, lbl, role, per=6):
        return (f'<div class="tw{per}" style="display:inline-block;width:{100 / per:.3f}%;vertical-align:top;font-size:14px"><div style="padding:0 5px 10px 5px">'
                f'<div class="tile" style="background:{P["tile"]};border-radius:12px;padding:12px 14px">'
                f'<div class="{role}" style="font-size:22px;font-weight:700;{c(role)};line-height:1.2;white-space:nowrap">{e(v)}</div>'
                f'<div class="sub" style="font-size:12px;{c("sub")};line-height:1.4">{lbl}</div></div></div></div>')

    def bars(rows, fill=False):
        """fill: the bar is how full it is (pools); else this week's change, against the biggest one (VMs)."""
        out = ""
        top = max([abs(r["change"] or 0) for r in rows] + [1])
        for r in rows:
            up = (r["change"] or 0) >= 0
            w = max(2, min(100, r.get("pct") or 0)) if fill else max(2, round(100 * abs(r["change"] or 0) / top))
            col = "#f0a046" if up and not r["key"].startswith("pool:") else "#8b5cf6" if up else "#34b39a"
            role = "violet" if r["key"].startswith("pool:") and up else "amber" if up else "teal"
            pct = r.get("pct")
            pc = ("red" if pct >= 90 else "mut") if pct is not None else "mut"
            out += (f'<tr><td class="tx" style="font-size:13px;{c("tx")};padding:4px 10px 4px 0;white-space:nowrap;max-width:120px;overflow:hidden">{e(r["name"])}</td>'
                    f'<td width="100%" style="padding:4px 0"><div class="trk" style="background:{P["trk"]};border-radius:4px;height:8px;font-size:1px;line-height:8px">'
                    f'<div style="width:{w}%;background:{col};border-radius:4px;height:8px;font-size:1px;line-height:8px">&nbsp;</div></div></td>'
                    f'<td class="{role}" style="font-size:13px;font-weight:700;{c(role)};padding:4px 0 4px 10px;text-align:right;white-space:nowrap">{"" if r["change"] is None else _signed(r["change"])}</td>'
                    f'<td class="{pc}" style="font-size:13px;{c(pc)};padding:4px 0 4px 10px;text-align:right;white-space:nowrap">{"" if pct is None else str(pct) + "%"}</td></tr>')
        return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{out}</table>'

    def line(title, text, dot=None, when=None):
        d = (f'<td width="16" valign="top" style="padding:7px 0 0"><div style="width:9px;height:9px;border-radius:5px;background:{P[dot]};font-size:1px">&nbsp;</div></td>' if dot else "")
        w = f'<td valign="top" class="mut" style="font-size:12.5px;{c("mut")};padding:2px 12px 8px 0;white-space:nowrap">{e(when)}</td>' if when else ""
        return (f'<tr>{d}{w}<td valign="top" style="font-size:13.5px;line-height:1.45;padding:0 0 8px"><b class="tx" style="{c("tx")}">{e(title)}</b>'
                f'{" " if text else ""}<span class="sub" style="{c("sub")}">{e(text)}</span></td></tr>')

    def rows(items):
        return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{"".join(items)}</table>'

    # ---- the sections
    tiles = []
    if n.get("updates"):
        tiles.append(tile(str(n["updates"]), f"updates installed<br>on {_where_upd(n)}", "teal"))
    if n.get("containers"):
        tiles.append(tile(str(n["containers"]), "containers<br>updated", "blue"))
    if n.get("backups"):
        tiles.append(tile(f"{n['backups_ok']}/{n['backups']}", "backups<br>succeeded", "violet"))
    if n.get("disk_change") is not None:
        tiles.append(tile(_signed(n["disk_change"]), "disk space used<br>across your VMs", "amber"))
    if n.get("kwh") is not None:
        tiles.append(tile(f"{n['kwh']:.0f} kWh" if n["kwh"] >= 10 else f"{n['kwh']:g} kWh", f"used by the rack<br>{n['watts']} W on average", "teal"))
    if n.get("uptime") is not None:
        up = n["uptime"]
        tiles.append(tile(f"{up:.0f}%" if up >= 99.995 else f"{up:.2f}%".rstrip("0").rstrip("."), f"website uptime<br>{n['sites']} site{'s' if n['sites'] != 1 else ''}", "blue" if up >= 99 else "amber"))
    if n.get("alerts"):
        tiles.append(tile(str(n["alerts"]), f"alert{'s' if n['alerts'] != 1 else ''}, {n.get('alerts_cleared', 0)} cleared<br>on their own", "blue"))
    logo = (f'<td width="48" valign="middle"><img src="{e(logo)}" width="36" height="36" alt="" style="display:block;border:0;border-radius:10px"></td>' if logo else
            '<td width="48" valign="middle"><div style="width:36px;height:36px;border-radius:10px;background:#0d9488;'
            'background-image:linear-gradient(135deg,#5eead4,#0d9488);text-align:center;line-height:36px;font-size:18px;color:#0e1115;font-weight:800">'
            f'{e((app_name or "H")[:1].upper())}</div></td>')
    head = card(f'<table role="presentation" cellpadding="0" cellspacing="0"><tr>{logo}<td valign="middle">'
                f'<div class="tx" style="font-size:15px;font-weight:700;{c("tx")}">Your Homelab This Week</div>'
                f'<div class="mut" style="font-size:12.5px;{c("mut")}">{e(span)}</div></td></tr></table>'
                + (f'<div class="tx" style="font-size:22px;font-weight:700;{c("tx")};padding:16px 0 4px">All quiet. Nothing happened, nothing\'s coming up.</div>' if quiet else "")
                + ((gap(16) + h2("The Week in Numbers") + f'<div class="tiles" style="font-size:0;margin:0 -5px">{"".join(tiles)}</div>') if tiles else ""), "22px 24px")

    disks = card(h2("Where the Disk Space Went") + bars(sm["disks"])) if sm["disks"] else ""
    hap = card(h2("While You Weren't Looking") + rows(line(h["title"], h["text"], when=_when(h["t"])) for h in sm["happened"])) if sm["happened"] else ""
    nas = ""
    for g in sm["nas"]:
        t = g.get("traffic")
        tl = "".join([tile(_size(t["sent"]), "sent", "blue", 2), tile(_size(t["received"]), "received", "blue", 2)]) if t else ""
        sub = "off now, so its traffic isn't counted" if g.get("off") else ""
        scr = "".join(f'<div style="font-size:12.5px;padding:0 0 4px"><span class="tx" style="{c("tx")}">{e(r["name"])}</span> '
                      f'<span class="{x[1]}" style="{c(x[1])}">{e(x[0])}</span></div>' for r in g["pools"] for x in [_scrub(r)] if x)
        nas += (f'<div style="padding:0 0 6px"><b class="tx" style="font-size:14.5px;{c("tx")}">{e(g["name"])}</b>'
                f'{" " if sub else ""}<span class="mut" style="font-size:12.5px;{c("mut")}">{e(sub)}</span></div>'
                + (bars(g["pools"], fill=True) if g["pools"] else "") + (gap(4) + scr if scr else "")
                + (gap(8) + f'<div class="tiles" style="font-size:0;margin:0 -5px">{tl}</div>' if tl else "") + gap(10))
    nas = card(h2("TrueNAS Storage") + nas) if nas else ""
    pvs = "".join(f'<div style="padding:0 0 6px"><b class="tx" style="font-size:14.5px;{c("tx")}">{e(g["name"])}</b></div>'
                  + bars(g["pools"], fill=True) + gap(10) for g in sm.get("pve") or [] if g["pools"])
    nas += card(h2("Proxmox Storage") + pvs) if pvs else ""
    px = sm.get("plex")
    if px:
        tc = px["transcode"]
        ptl = [tile(_hm(px["secs"]), "watched<br>in total", "violet", 4), tile(str(px["plays"]), f"play{'s' if px['plays'] != 1 else ''}<br>by {len(px['users'])} {'people' if len(px['users']) != 1 else 'person'}", "blue", 4),
               tile(f"{round(100 * tc / px['plays'])}%" if tc else "0%", f"transcoded<br>{tc} of {px['plays']}", "amber" if tc else "teal", 4),
               tile(str(px["peak"]) if px.get("peak") else str(px["remote"]), "streams playing<br>at once, at most" if px.get("peak") else "played<br>remotely", "teal", 4)]
        mix = " · ".join(x for x in (f"{px['direct_play']} direct play" if px["direct_play"] else "", f"{px['direct_stream']} direct stream" if px["direct_stream"] else "",
                                     f"{tc} transcoded" if tc else "", f"{px['remote']} remote" if px["remote"] else "") if x)
        what = lambda t: (f"{t['plays']} episode{'s' if t['plays'] != 1 else ''}" if t["kind"] == "episode" else
                          f"{t['plays']} song{'s' if t['plays'] != 1 else ''}" if t["kind"] == "track" else
                          "movie" if t["plays"] == 1 else f"{t['plays']} plays") + " · " + _hm(t["secs"])
        who = rows(line(u["name"], f"{_hm(u['secs'])} · {u['plays']} play{'s' if u['plays'] != 1 else ''}") for u in px["users"][:5])
        top = rows(line(t["name"], what(t)) for t in px["titles"])
        half = lambda inner, side: (f'<div class="ph" style="display:inline-block;width:50%;vertical-align:top;font-size:14px">'
                                    f'<div class="{"cl" if side == "l" else "cr"}" style="padding:0 {"10px 0 0" if side == "l" else "0 0 10px"}">{inner}</div></div>')
        sub = lambda t: f'<div class="mut" style="font-size:12px;font-weight:700;{c("mut")};padding:4px 0 8px">{e(t)}</div>'
        tcs = rows(line(x["device"], " · ".join([x["user"], f"{x['n']} play{'s' if x['n'] != 1 else ''}"] + x["reasons"]), dot="orange") for x in px["transcodes"])
        px = card(h2("Plex") + f'<div class="tiles" style="font-size:0;margin:0 -5px">{"".join(ptl)}</div>'
                  + (f'<div class="mut" style="font-size:12.5px;{c("mut")};padding:0 0 10px">{e(mix)}</div>' if mix else "")
                  + f'<div style="font-size:0">{half(sub("Who Watched") + who, "l")}{half(sub("Most Watched") + top, "r")}</div>'
                  + ((gap(6) + sub("Transcodes") + tcs) if px["transcodes"] else ""))
    else:
        px = ""
    chg = card(h2("What Changed") + rows(line(x["title"], x["text"]) for x in sm["changed"])) if sm["changed"] else ""
    com = card(h2("Coming Up") + rows(line(x["title"], x["text"], dot="red" if x["level"] == "bad" else "orange") for x in sm["coming"])) if sm["coming"] else ""

    site = _site()
    body = head + gap() + two(disks, hap) + (nas + gap() if nas else "") + (px + gap() if px else "") + two(chg, com)
    foot = (f'<div style="text-align:center;padding:8px 0 4px"><a href="{e(site or "#")}/" style="display:inline-block;background:#2563eb;color:#ffffff;'
            f'text-decoration:none;font-weight:600;font-size:14px;padding:12px 26px;border-radius:10px">Open the dashboard</a></div>'
            f'<div class="mut" style="text-align:center;font-size:12px;{c("mut")};line-height:1.5;padding:12px 0 0">Sent by {e(app_name)}{" at " + e(site.split("//")[1]) if site else ""}.<br>'
            f'Change it or turn it off in Monitoring → Weekly Summary.</div>')

    # ---- dark mode (and the theme's background), as classes the mail app can swap
    def css_for(pal, pre=""):
        out = [f"{pre}.bg{{background-color:{pal['bg']}!important;{'background-image:' + pal['bgimg'] + '!important;' if pal.get('bgimg') else ''}}}",
               f"{pre}.card{{background:{pal['card']}!important;border-color:{pal['line']}!important}}", f"{pre}.tile{{background:{pal['tile']}!important}}",
               f"{pre}.trk{{background:{pal['trk']}!important}}"]
        out += [f"{pre}.{r}{{color:{pal[r]}!important}}" for r in ("tx", "sub", "mut", "teal", "blue", "violet", "amber", "red", "orange")]
        return "".join(out)
    # auto: light, and dark where the mail app is dark (prefers-color-scheme; [data-ogsc] is Outlook.com's dark mode)
    dark_css = f"@media (prefers-color-scheme: dark){{{css_for(dark)}}}{css_for(dark, '[data-ogsc] ')}" if mode == "auto" else ""
    style = ("body{margin:0;padding:0;-webkit-text-size-adjust:100%}table{border-collapse:collapse}"
             "@media (max-width:899px){.col{max-width:100%!important;display:block!important}.cl,.cr{padding:0 0 14px 0!important}}"
             "@media (max-width:899px){.tw6{width:33.333%!important}}"
             "@media (max-width:520px){.tw6,.tw4{width:50%!important}.wrap{padding:12px 8px!important}.ph{width:100%!important;display:block!important}.ph .cl,.ph .cr{padding:0!important}}" + dark_css)
    bgimg = f"background-image:{P['bgimg']};" if P.get("bgimg") else ""
    scheme = "light dark" if mode == "auto" else mode
    mso = ('<!--[if mso]><style>.card{background:%s!important;border-color:%s!important}.tile{background:%s!important}</style><![endif]-->'
           % ((DARK if mode == "dark" else LIGHT)["card"], (DARK if mode == "dark" else LIGHT)["line"], (DARK if mode == "dark" else LIGHT)["tile"]))
    doc = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
           f'<meta name="color-scheme" content="{scheme}"><meta name="supported-color-schemes" content="{scheme}"><title>{e(subject)}</title>'
           f'<style>{style}</style>{mso}</head>'
           f'<body class="bg" style="margin:0;padding:0;background-color:{P["bg"]};{bgimg}font-family:{FONT}">'
           f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" class="bg" style="background-color:{P["bg"]};{bgimg}"><tr>'
           f'<td align="center" class="wrap" style="padding:28px 16px;font-family:{FONT}">'
           '<!--[if mso]><table role="presentation" width="880" cellpadding="0" cellspacing="0"><tr><td><![endif]-->'
           f'<div style="max-width:880px;margin:0 auto;text-align:left">{body}{foot}</div>'
           '<!--[if mso]></td></tr></table><![endif]--></td></tr></table></body></html>')

    # ---- the plain-text copy
    tx = [f"Your homelab this week ({span})", ""]
    if quiet:
        tx += ["All quiet. Nothing happened, nothing's coming up.", ""]
    tx.append("THE WEEK IN NUMBERS")
    tx += [re.sub(r"<br>", " ", f"  {t}") for t in [
        f"{n['updates']} updates installed on {_where_upd(n)}" if n.get("updates") else "",
        f"{n['containers']} Docker containers updated" if n.get("containers") else "",
        f"{n.get('backups_ok', 0)} of {n['backups']} backups succeeded" if n.get("backups") else "",
        f"{_signed(n['disk_change'])} disk space used across your VMs" if n.get("disk_change") is not None else "",
        f"{n['kwh']:g} kWh used by the rack ({n['watts']} W on average)" if n.get("kwh") is not None else "",
        f"{n['uptime']}% website uptime across {n['sites']} sites" if n.get("uptime") is not None else "",
        f"{n['alerts']} alerts, {n.get('alerts_cleared', 0)} cleared on their own" if n.get("alerts") else ""] if t]
    if sm["disks"]:
        tx += ["", "WHERE THE DISK SPACE WENT"] + [f"  {r['name']}: {_signed(r['change'])}" + (f" (now {r['pct']}%)" if r.get("pct") is not None else "") for r in sm["disks"]]
    for g in sm["nas"]:
        tx += ["", f"TRUENAS: {g['name']}"] + [f"  {r['name']}: " + "; ".join(x for x in ("" if r["change"] is None else _signed(r["change"]),
                                                                                         f"{r['pct']}% full" if r.get("pct") is not None else "",
                                                                                         (_scrub(r) or ("",))[0]) if x) for r in g["pools"]]
        if g.get("traffic"):
            t = g["traffic"]
            tx.append(f"  sent {_size(t['sent'])}, received {_size(t['received'])}")
    for g in sm.get("pve") or []:
        tx += ["", f"PROXMOX: {g['name']}"] + [f"  {r['name']}: " + "; ".join(x for x in ("" if r["change"] is None else _signed(r["change"]),
                                                                                         f"{r['pct']}% full" if r.get("pct") is not None else "") if x) for r in g["pools"]]
    p = sm.get("plex")
    if p:
        tx += ["", "PLEX", f"  {_hm(p['secs'])} watched, {p['plays']} plays, {p['transcode']} transcoded"
               + (f", {p['remote']} remote" if p["remote"] else "") + (f", most at once: {p['peak']}" if p.get("peak") else "")]
        tx += ["  Who watched: " + ", ".join(f"{u['name']} ({_hm(u['secs'])})" for u in p["users"][:5])]
        tx += ["  Most watched: " + ", ".join(f"{t['name']} ({_hm(t['secs'])})" for t in p["titles"])]
        if p["transcodes"]:
            tx += ["  Transcodes: " + ", ".join(f"{x['device']} · {x['user']} ({x['n']})" for x in p["transcodes"])]
    for title, items in (("WHILE YOU WEREN'T LOOKING", [f"{_when(h['t'])}  {h['title']}" + (f" · {h['text']}" if h["text"] else "") for h in sm["happened"]]),
                         ("WHAT CHANGED", [f"{x['title']} {x['text']}".strip() for x in sm["changed"]]),
                         ("COMING UP", [f"{x['title']} {x['text']}".strip() for x in sm["coming"]])):
        if items:
            tx += ["", title] + [f"  {i}" for i in items]
    tx += ["", f"Open the dashboard: {site}/" if site else "", "Change it or turn it off in Monitoring → Weekly Summary."]
    return subject, doc, "\n".join(tx) + "\n"


def _site():
    """This dashboard's address, as set in Settings (the first name it answers to), for the email's link."""
    try:
        import nginxsite
        c = nginxsite.read_conf()
        names = [x for x in nginxsite.names_of(c) if "*" not in x and x != "_"]
        return f"{'https' if nginxsite.https_on(c) else 'http'}://{names[0]}" if names else ""
    except Exception:
        return ""
