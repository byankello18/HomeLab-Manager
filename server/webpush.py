"""Web Push: native notifications on phones and browsers, without an app.

A browser that turns alerts on (Monitoring → Connected devices → Enable on this device) gives us a
push subscription: an address at its push service (Google's for Chrome on Android, Mozilla's,
Apple's, Microsoft's) plus keys. Each alert is encrypted for that one device (RFC 8291, aes128gcm),
so the push service carries it without being able to read it, and signed with this app's own VAPID
key (RFC 8292) so the push service knows it's from us.

push.json (mode 600): {"vapid": {"private": PEM, "public": base64url}, "devices": [...]}
Needs python3-cryptography (installed by install.sh).
"""
import base64, hashlib, hmac, json, os, secrets, struct, tempfile, threading, time, urllib.error, urllib.parse, urllib.request
import tlsctx

STATE_DIR = os.environ.get("HOMELABMGR_STATE", "/var/lib/homelabmgr")
PUSH_FILE = os.path.join(STATE_DIR, "push.json")
MAX_DEVICES = 20
_lock = threading.Lock()


class PushError(Exception):
    pass


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s):
    s = str(s or "")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def available():
    try:
        import cryptography  # noqa: F401
        return True
    except ImportError:
        return False


def _load():
    try:
        with open(PUSH_FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(d):
    fd, tmp = tempfile.mkstemp(dir=STATE_DIR, prefix=".push-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, PUSH_FILE)


def _vapid():
    """This app's signing key, made the first time it's needed."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    with _lock:
        d = _load()
        v = d.get("vapid") or {}
        if not v.get("private"):
            key = ec.generate_private_key(ec.SECP256R1())
            pub = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
            v = {"private": key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                              serialization.NoEncryption()).decode(), "public": _b64(pub)}
            d["vapid"] = v
            _save(d)
    key = serialization.load_pem_private_key(v["private"].encode(), None)
    return key, v["public"]


def public_key():
    return _vapid()[1]


# ---------- devices ----------
def devices():
    """For the page: never the keys."""
    return [{k: x.get(k) for k in ("id", "name", "agent", "added", "by", "last_ok", "last_error", "last_try")}
            for x in _load().get("devices") or []]


def add_device(sub, name, agent, user):
    ep = (sub or {}).get("endpoint") if isinstance(sub, dict) else None
    keys = (sub or {}).get("keys") or {}
    if not isinstance(ep, str) or not ep.startswith("https://") or len(ep) > 2000:
        raise ValueError("That browser didn't give a usable push address")
    try:
        if len(_unb64(keys.get("p256dh"))) != 65 or len(_unb64(keys.get("auth"))) != 16:
            raise ValueError
    except (ValueError, TypeError):
        raise ValueError("That browser's push keys aren't valid") from None
    name = " ".join(str(name or "").split())[:40] or "Device"
    with _lock:
        d = _load()
        lst = [x for x in d.get("devices") or [] if x.get("endpoint") != ep]   # the same browser again: replace it
        if len(lst) >= MAX_DEVICES:
            raise ValueError(f"Up to {MAX_DEVICES} devices")
        dev = {"id": secrets.token_hex(6), "name": name, "agent": str(agent or "")[:60], "endpoint": ep,
               "p256dh": keys["p256dh"], "auth": keys["auth"], "added": int(time.time()), "by": user or ""}
        lst.append(dev)
        d["devices"] = lst
        _save(d)
    return dev["id"]


def rename_device(dev_id, name):
    name = " ".join(str(name or "").split())[:40]
    if not name:
        raise ValueError("Enter a name")
    with _lock:
        d = _load()
        for x in d.get("devices") or []:
            if x.get("id") == dev_id:
                x["name"] = name
                _save(d)
                return
    raise ValueError("No such device")


def remove_device(dev_id=None, endpoint=None):
    with _lock:
        d = _load()
        lst = d.get("devices") or []
        keep = [x for x in lst if x.get("id") != dev_id and (endpoint is None or x.get("endpoint") != endpoint)]
        if len(keep) == len(lst):
            return False
        d["devices"] = keep
        _save(d)
        return True


def find_device(endpoint):
    return next((x["id"] for x in _load().get("devices") or [] if x.get("endpoint") == endpoint), None)


# ---------- sending ----------
def _hkdf(salt, ikm, info, n):
    prk = hmac.new(salt, ikm, hashlib.sha256).digest()
    return hmac.new(prk, info + b"\x01", hashlib.sha256).digest()[:n]


def encrypt(payload, p256dh, auth):
    """RFC 8291: the message, encrypted so only that browser can read it (one aes128gcm record)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    ua_pub = _unb64(p256dh)
    secret = _unb64(auth)
    eph = ec.generate_private_key(ec.SECP256R1())
    as_pub = eph.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    shared = eph.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_pub))
    ikm = _hkdf(secret, shared, b"WebPush: info\x00" + ua_pub + as_pub, 32)
    salt = secrets.token_bytes(16)
    cek = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16)
    nonce = _hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    body = AESGCM(cek).encrypt(nonce, payload + b"\x02", None)
    return salt + struct.pack(">I", 4096) + bytes([len(as_pub)]) + as_pub + body


def _jwt(endpoint, key):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    u = urllib.parse.urlsplit(endpoint)
    head = _b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    claims = _b64(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600,
                              "sub": "mailto:homelabmgr@example.com"}).encode())
    r, s = decode_dss_signature(key.sign(f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"{head}.{claims}.{_b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def _send_one(dev, payload, urgency, ttl, key, pub):
    req = urllib.request.Request(dev["endpoint"], data=encrypt(payload, dev["p256dh"], dev["auth"]), method="POST", headers={
        "TTL": str(ttl), "Urgency": urgency, "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream",
        "Authorization": f"vapid t={_jwt(dev['endpoint'], key)}, k={pub}"})
    try:
        with urllib.request.urlopen(req, timeout=20, context=tlsctx.verified()) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        try:
            detail = e.read(300).decode(errors="replace").strip()
        except OSError:
            detail = ""
        return e.code, detail
    except (urllib.error.URLError, OSError) as e:
        return 0, str(getattr(e, "reason", e))


def send(message, only=None):
    """Send one alert to every device (or the device ids in only). message: {title, body, tag, url,
    level}. Returns {"sent": n, "failed": [(name, error)]}. A device its push service says is gone
    (404/410: the browser dropped it) is removed."""
    devs = [x for x in _load().get("devices") or [] if only is None or x.get("id") in only]
    if not devs:
        return {"sent": 0, "failed": []}
    if not available():
        return {"sent": 0, "failed": [("all", "python3-cryptography isn't installed")]}
    key, pub = _vapid()
    urgent = message.get("level") == "bad" or message.get("urgent")
    try:
        import brand
        message = dict(message, v=brand.icons_from() or "")    # so the phone fetches the icons again when the logo changes
    except Exception:
        pass
    payload = json.dumps({k: message.get(k) for k in ("title", "body", "tag", "url", "level", "t", "v")}, separators=(",", ":")).encode()
    if len(payload) > 3000:
        payload = json.dumps(dict(json.loads(payload), body=(message.get("body") or "")[:1500]), separators=(",", ":")).encode()
    sent, failed, now = 0, [], int(time.time())
    results = {}
    for dev in devs:
        code, err = _send_one(dev, payload, "high" if urgent else "normal", 3600 if urgent else 86400, key, pub)
        results[dev["id"]] = (code, err)
    with _lock:
        d = _load()
        keep = []
        for x in d.get("devices") or []:
            if x["id"] in results:
                code, err = results[x["id"]]
                x["last_try"] = now
                if 200 <= code < 300:
                    sent += 1
                    x["last_ok"], x["last_error"] = now, ""
                elif code in (404, 410):
                    failed.append((x["name"], "the browser no longer accepts alerts; removed"))
                    continue
                else:
                    x["last_error"] = f"HTTP {code}{': ' + err[:120] if err else ''}" if code else (err or "couldn't reach its push service")[:160]
                    failed.append((x["name"], x["last_error"]))
            keep.append(x)
        d["devices"] = keep
        _save(d)
    return {"sent": sent, "failed": failed}
