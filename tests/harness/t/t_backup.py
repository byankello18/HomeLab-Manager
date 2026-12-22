# Backup and restore: every file the backup lists comes back byte for byte on an empty machine; a backup
# with an unknown item or damaged JSON is refused before anything is written; and every file the app keeps
# is either in the backup or on the list of things left out on purpose (so a new setting can't be forgotten).
# Prints OK or PROBLEM.
import glob, json, os, re, shutil, sys, tempfile
SRV = "/home/claude/updash2/server"
d = tempfile.mkdtemp(prefix="bk-")
os.environ.update(HOMELABMGR_STATE=d, HOMELABMGR_HOSTS=f"{d}/hosts.json", HOMELABMGR_SITES=f"{d}/sites.json", HOMELABMGR_OUT=f"{d}/status.json")
sys.path.insert(0, SRV)
import backup
bad = []
# left out on purpose: accounts, sessions, readings and their history, logs, caches, run state
LEFT_OUT = {"users.json", "sessions.json", "status.json", "history.db", "alerts-state.json", "alerts-history.json", "autobackup-state.json",
            "brand-icons.json", "dns-history.jsonl", "powerplan-run.json", "powerplan-dry.json", "powerplan-hand.json", "truenas-seen.json",
            "ups-history.json", "webmon.json", "upgrade", "jobs"}
kept = set()
for f in glob.glob(f"{SRV}/*.py"):
    for m in re.finditer(r'os\.path\.join\((?:collect\.|store\.)?STATE_DIR,\s*"([^"]+)"\)', open(f).read()):
        kept.add(m.group(1))
paths = {os.path.basename(p) for p, _ in backup._files().values()}
for n in sorted(kept - paths - LEFT_OUT - {"link-icons", "rack-photos"}):
    bad.append(f"{n} is neither backed up nor left out on purpose")
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 40
orig = {}
for name, (path, _) in backup._files().items():
    data = (b'[{"host": "vm1.example.home"}]' if name == "hosts.json" else PNG if name == "brand-logo" else
            b"-----BEGIN OPENSSH PRIVATE KEY-----\nx\n-----END OPENSSH PRIVATE KEY-----\n" if name == "ssh_key" else
            json.dumps({"item": name}).encode() if name.endswith(".json") else f"{name}\n".encode())
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "wb").write(data); orig[name] = data
blob = backup.make("correct horse battery", "1.0.0")
for name, (path, _) in backup._files().items():
    os.remove(path)
summary = backup.restore(backup.read(blob, "correct horse battery"))
for name, (path, _) in backup._files().items():
    if not os.path.exists(path): bad.append(f"{name} didn't come back")
    elif open(path, "rb").read() != orig[name]: bad.append(f"{name} changed")
if summary.get("vms") != 1 or not summary.get("key"): bad.append(f"summary {summary}")
try: backup.read(blob, "wrong passphrase!"); bad.append("wrong passphrase taken")
except ValueError: pass
import base64, subprocess
def reenc(bundle):
    p = backup._openssl(["-salt"], json.dumps(bundle).encode(), "correct horse battery"); return p.stdout
b = json.loads(backup._openssl(["-d"], blob, "correct horse battery").stdout)
for change, why in ((lambda x: x["files"].update({"../etc/passwd": "eA=="}), "unknown item"),
                    (lambda x: x["files"].update({"mail.json": base64.b64encode(b"{not json").decode()}), "damaged json")):
    x = json.loads(json.dumps(b)); change(x)
    try: backup.read(reenc(x), "correct horse battery"); bad.append(f"{why} taken")
    except ValueError: pass
shutil.rmtree(d)
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
