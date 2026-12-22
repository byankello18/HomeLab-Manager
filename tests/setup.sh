#!/bin/bash
# Sets up the test system used while developing: fake vCenter/ESXi, UPS (NUT), TrueNAS, Veeam, UniFi,
# DC, Web Push and SMB, plus a test dashboard on http://127.0.0.1:8099 (sign in: admin / correct horse).
# Expects this checkout at /home/claude/updash2 (the scripts use fixed paths).
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
[ "$HERE" = /home/claude/updash2/tests ] || { echo "Clone the repo to /home/claude/updash2 first (the test scripts use that path)." >&2; exit 1; }
rm -rf /tmp/t /tmp/hs
cp -r "$HERE/harness/t" /tmp/t
cp -r "$HERE/harness/hs" /tmp/hs
chmod 600 /tmp/t/key 2>/dev/null || true
chmod +x /tmp/t/bin/* /tmp/t/*.sh
cd /tmp/t && bash restart.sh >/dev/null 2>&1
sleep 3
curl -s -o /dev/null -w "test dashboard: HTTP %{http_code}\n" http://127.0.0.1:8099/
