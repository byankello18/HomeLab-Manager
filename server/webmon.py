"""
Website monitoring: every Apps tab link (unless its Monitor switch is off) is asked for its page every
minute, or as set in Settings → Servers → Check intervals. A link is down when it doesn't answer, or
answers with a server error (5xx), twice in a row; a login page or any other answer counts as up.
Certificates aren't checked (homelab sites often use their own). The Monitoring tab shows a down link
under Websites, and alerts follow the rules there.

Results are kept in webmon.json: {link id: {up, code, error, ms, checked, fails, since, hist}}, where hist
is the last 24 hours in half-hour buckets, [[bucket start, checks, failed checks], …] (the Dashboard's strips).
"""
import json, os, re, ssl, tempfile, threading, time
import tlsctx
import urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

import collect

STATE_FILE = os.path.join(collect.STATE_DIR, "webmon.json")
FAILS_TO_DOWN = 2            # failed checks in a row before a link counts as down
TIMEOUT = 10                 # seconds a page has to answer
BUCKET = 1800                # history: half-hour buckets, kept for a day
KEEP = 86400
_lock = threading.Lock()
_wake = threading.Event()
_started = False
_state = None


def _read():
    try:
        with open(STATE_FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(d):
    fd, tmp = tempfile.mkstemp(dir=collect.STATE_DIR, prefix=".webmon-", suffix=".json")
    with os.fdopen(fd, "w") as f:
        json.dump(d, f)
    os.chmod(tmp, 0o644)
    os.replace(tmp, STATE_FILE)


def monitored(link):
    return link.get("monitor", True) is not False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect (to a login page, say) is an answer: don't follow it to somewhere else."""
    def redirect_request(self, *a, **k):
        return None


def check(url, timeout=TIMEOUT):
    """Ask for the page once: (answered ok, HTTP status or None, error text, milliseconds)."""
    ctx = tlsctx.insecure()
    # straight to the site: never through a proxy from the environment (these are LAN addresses)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=ctx), _NoRedirect)
    req = urllib.request.Request(url, headers={"User-Agent": "HomeLab-Manager website check", "Accept": "*/*"})
    t0 = time.time()
    try:
        with opener.open(req, timeout=timeout) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code                     # 3xx (not followed), 4xx and 5xx all land here
    except (urllib.error.URLError, OSError, ValueError) as e:
        reason = getattr(e, "reason", e)
        text = re.sub(r"^\[Errno -?\d+\]\s*", "", str(reason)) or type(reason).__name__   # "[Errno 111] Connection refused"
        if isinstance(reason, TimeoutError) or "timed out" in text:
            text = f"no answer in {timeout} seconds"
        text = text[:1].lower() + text[1:]
        return False, None, text, int((time.time() - t0) * 1000)
    ms = int((time.time() - t0) * 1000)
    if code >= 500:
        return False, code, f"server error {code}", ms
    return True, code, "", ms


def run_once(now=None):
    """Check every monitored link (all at once) and keep the results."""
    import links
    now = int(now or time.time())
    lst = [x for x in links.get()["links"] if monitored(x)]
    with ThreadPoolExecutor(max_workers=max(1, min(16, len(lst)))) as ex:
        res = dict(zip([x["id"] for x in lst], ex.map(lambda x: check(x["url"]), lst))) if lst else {}
    global _state
    with _lock:
        old = _state if _state is not None else _read()
        new = {}
        for x in lst:
            ok, code, err, ms = res[x["id"]]
            prev = old.get(x["id"]) or {}
            fails = 0 if ok else (prev.get("fails") or 0) + 1
            up = ok or fails < FAILS_TO_DOWN and prev.get("up", True)
            b = now // BUCKET * BUCKET
            hist = [h for h in (prev.get("hist") or []) if isinstance(h, list) and len(h) == 3 and h[0] > now - KEEP]
            if hist and hist[-1][0] == b:
                hist[-1] = [b, hist[-1][1] + 1, hist[-1][2] + (0 if ok else 1)]
            else:
                hist.append([b, 1, 0 if ok else 1])
            new[x["id"]] = {"up": up, "code": code, "error": err, "ms": ms, "checked": now, "fails": fails,
                            "since": prev.get("since", now) if prev.get("up", True) == up else now, "hist": hist}
        _state = new
        _write(new)
    return new


def state():
    """The latest results: {link id: {up, code, error, ms, checked, fails, since}} (monitored links only)."""
    global _state
    with _lock:
        if _state is None:
            _state = _read()
        return json.loads(json.dumps(_state))


def wake():
    """Check again now (after a link was added or changed)."""
    _wake.set()


def _loop():
    import schedule
    while True:
        try:
            run_once()
        except Exception:
            pass
        _wake.wait(schedule.get("websites") * 60)
        _wake.clear()


def start():
    global _started
    if _started:
        return
    _started = True
    threading.Thread(target=_loop, daemon=True).start()
