# The fake Proxmox connections the page tests expect: the cluster (with pve-b as another node) and the standalone node
import sys, time
sys.path.insert(0, "/tmp/t"); from apic import call
TOK, SEC = "homelabmgr@pve!dashboard", "11111111-2222-3333-4444-555555555555"
for c in call("/api/proxmox/config").get("servers", []):
    call("/api/proxmox/remove", {"id": c["id"]})
a = call("/api/proxmox/save", {"url": "https://127.0.0.1:8006", "token_id": TOK, "secret": SEC, "alt_urls": ["127.0.0.2"]})
b = call("/api/proxmox/save", {"url": "https://127.0.0.1:8007", "token_id": TOK, "secret": SEC, "label": "Garage"})
print("connections:", a.get("server", {}).get("id") or a, b.get("server", {}).get("id") or b)
call("/api/proxmox/recheck", {}); time.sleep(2)
