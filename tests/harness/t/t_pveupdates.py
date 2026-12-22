# Proxmox node updates from the fakes: pve-a has four (a new Proxmox VE and kernel), pve-b none, and the standalone
# node's token isn't allowed to list them. Prints OK or what's wrong.
import sys, time
sys.path.insert(0, "/tmp/t"); from apic import call
call("/api/proxmox/recheck", {}); time.sleep(3)
nodes = {n["name"]: n.get("updates") or {} for s in call("/api/proxmox")["servers"] for n in s.get("nodes", [])}
bad = []
if nodes.get("pve-a", {}).get("count") != 4 or nodes["pve-a"].get("pve") != ["8.3.2", "8.3.5"] or not nodes["pve-a"].get("kernel"): bad.append(f"pve-a: {nodes.get('pve-a')}")
if nodes.get("pve-b", {}).get("count") != 0: bad.append(f"pve-b: {nodes.get('pve-b')}")
if nodes.get("pve-solo", {}).get("error") != "denied": bad.append(f"pve-solo: {nodes.get('pve-solo')}")
time.sleep(30)
al = [(x["title"], x["text"]) for x in call("/api/monitoring").get("open", []) if ":updates" in str(x.get("key", "")) and str(x.get("key", "")).startswith("pve:")]
if al != [("pve-a", "4 updates available (Proxmox VE 8.3.2 → 8.3.5)")]: bad.append(f"alerts: {al}")
print("OK" if not bad else "PROBLEM: " + "; ".join(bad))
