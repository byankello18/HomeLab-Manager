"""UniFi devices for the Rack tab: gateways, switches and access points, with each port's traffic, link speed
and PoE draw, and which wired clients sit on which switch port.

It uses the same UniFi link as Network → DNS (Settings → Integrations → UniFi: the console's address and an
API key), and only reads: GET /proxy/network/api/s/<site>/stat/device and stat/sta. It asks only while the
Rack tab is open (the page polls), and keeps an answer for TTL seconds so several open pages share it.

Traffic is in Mb/s. UniFi's *_bytes-r are bytes a second, seen from the device's side: on a switch port,
tx is what the switch sends down to whatever is plugged in, so it's that device's download."""
import threading
import time

import dns

TTL = 8
KINDS = {"ugw": "gateway", "udm": "gateway", "uxg": "gateway", "usw": "switch", "uap": "ap"}

_lock = threading.Lock()
_cache = {"at": 0, "data": None}


def _mbps(v):
    try:
        return round(max(0.0, float(v or 0)) * 8 / 1e6, 1)
    except (TypeError, ValueError):
        return 0.0


def _num(v):
    try:
        return round(float(v), 1)
    except (TypeError, ValueError):
        return None


def _port(p):
    poe = _num(p.get("poe_power")) if p.get("poe_enable") or p.get("port_poe") else None
    return {"idx": int(p.get("port_idx") or 0), "name": str(p.get("name") or "")[:60],
            "up": bool(p.get("up")), "speed": int(p.get("speed") or 0),
            "down": _mbps(p.get("tx_bytes-r")), "up_mbps": _mbps(p.get("rx_bytes-r")),
            "poe": poe if poe else None, "uplink": bool(p.get("is_uplink"))}


def _device(d):
    kind = KINDS.get(d.get("type"), "other")
    ul = d.get("uplink") or {}
    out = {"mac": str(d.get("mac") or "").lower(), "name": str(d.get("name") or d.get("model") or "UniFi device")[:80],
           "model": str(d.get("model") or "")[:40], "kind": kind, "ip": str(d.get("ip") or ""),
           "online": d.get("state") == 1, "uptime": int(d.get("uptime") or 0),
           "clients": int(d.get("num_sta") or 0),
           "ports": [_port(p) for p in d.get("port_table") or [] if isinstance(p, dict)],
           # what it plugs into: the device above it and its port there
           "uplink": {"mac": str(ul.get("uplink_mac") or "").lower(), "port": ul.get("uplink_remote_port"),
                      "speed": int(ul.get("speed") or 0),
                      "down": _mbps(ul.get("rx_bytes-r")), "up_mbps": _mbps(ul.get("tx_bytes-r"))} if ul else None}
    if d.get("rx_bytes-r") is not None or d.get("tx_bytes-r") is not None:
        out["rate"] = {"down": _mbps(d.get("rx_bytes-r")), "up_mbps": _mbps(d.get("tx_bytes-r"))}
    ss = d.get("system-stats") or {}
    out["cpu"], out["mem"] = _num(ss.get("cpu")), _num(ss.get("mem"))
    if kind == "gateway":                    # the internet side
        w = d.get("wan1") or {}
        if w:
            out["wan"] = {"up": bool(w.get("up", True)), "speed": int(w.get("speed") or 0),
                          "down": _mbps(w.get("rx_bytes-r")), "up_mbps": _mbps(w.get("tx_bytes-r"))}
    poe = [p["poe"] for p in out["ports"] if p["poe"]]
    out["poe_total"] = round(sum(poe), 1) if poe else None
    return out


def _client(c):
    return {"mac": str(c.get("mac") or "").lower(), "ip": str(c.get("ip") or ""),
            "name": str(c.get("name") or c.get("hostname") or "")[:80],
            "sw_mac": str(c.get("sw_mac") or "").lower(), "sw_port": c.get("sw_port")}


def state():
    """{"linked", "at", "devices": [...], "clients": [wired clients on a switch port], "error"}."""
    u = dns.linked().get("unifi")
    if not u:
        return {"linked": False, "devices": [], "clients": []}
    with _lock:
        now = time.time()
        if _cache["data"] is not None and now - _cache["at"] < TTL:
            return _cache["data"]
        old = _cache["data"] or {}
        try:
            devs = [_device(d) for d in u._req("GET", u._old("stat/device")) or [] if isinstance(d, dict)]
            try:
                sta = [_client(c) for c in u._req("GET", u._old("stat/sta")) or []
                       if isinstance(c, dict) and c.get("is_wired") and c.get("sw_mac")]
            except Exception:      # keep the last list: without it, servers lose their switch ports for a moment
                sta = old.get("clients", [])
            data = {"linked": True, "at": int(now), "devices": devs, "clients": sta}
        except Exception as e:     # a slow or failed answer: keep showing the last one
            data = {"linked": True, "at": old.get("at", 0), "devices": old.get("devices", []),
                    "clients": old.get("clients", []), "error": str(e)}
        _cache.update(at=now, data=data)
        return data


def forget():
    with _lock:
        _cache.update(at=0, data=None)
