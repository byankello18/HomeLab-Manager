#!/bin/bash
# The checks a release has to pass. GitHub runs this before building a release (.github/workflows/tests.yml);
# run it by hand the same way: bash tests/ci.sh (it sets up the test system from tests/harness first, so it
# replaces /tmp/t). ESLINT=path/to/eslint if it isn't on the PATH. Exits non-zero if anything fails.
set -u
ROOT=/home/claude/updash2
cd "$ROOT" || { echo "The checkout has to be at $ROOT (the test scripts use that path)"; exit 2; }
ESLINT=${ESLINT:-eslint}
FAILED=()
group() { [ -n "${GITHUB_ACTIONS:-}" ] && echo "::group::$1" || echo "== $1"; }
endgroup() { [ -n "${GITHUB_ACTIONS:-}" ] && echo "::endgroup::"; true; }
fail() { FAILED+=("$1"); [ -n "${GITHUB_ACTIONS:-}" ] && echo "::error::$1 failed"; }
quiet() { grep -v "agent-proxy\|accounts.google\|^If a host\|^Allowed domains\|^Use the Read"; }

group "Lint"
"$ESLINT" -c tests/lint/eslint.config.mjs web/js || fail "Lint"
for f in web/js/*.js; do node --check "$f" || fail "Syntax: $f"; done
python3 -m py_compile server/*.py agent/*.py 2>&1 || fail "Python syntax"
python3 tests/private_check.py || fail "No personal details"
endgroup

group "Test system"
bash tests/setup.sh
cd /tmp/t
(source env.sh; SSL_CERT_FILE=/tmp/t/cabundle.pem timeout 300 python3 "$ROOT/server/collect.py" >/dev/null 2>&1)
curl -s -o /dev/null -w "test dashboard: HTTP %{http_code}\n" http://127.0.0.1:8099/ | grep -q "HTTP 200" || { fail "Test system"; }
python3 pvsetup.py 2>&1 | quiet
endgroup

# run one check: name, the command, and a test its output must pass
check() {
  local name="$1" cmd="$2" pass="$3" out
  group "$name"
  out=$(cd /tmp/t && timeout 900 bash -c "$cmd" 2>&1 | quiet)
  echo "$out" | tail -40
  echo "$out" | bash -c "$pass" >/dev/null || fail "$name"
  endgroup
}

check "Regression" "python3 regress.py" "tail -1 | grep -qx 'errors: \[\]'"
check "Page rules (CSP)" "python3 csptest.py" "grep 'violations/errors' | grep -v 'violations/errors: \[\]' | wc -l | grep -qx 0"
# everything the security test tries should be refused (a 4xx): a 2xx is a hole
check "Security" "python3 sectest.py" "grep -- '->' | grep -E -- '-> 2[0-9][0-9]' | wc -l | grep -qx 0"
check "Buttons on VM pages" "python3 pvbuttons.py" "grep -qx 'ALL OK'"
check "Quick search" "python3 qstest.py" "tail -1 | grep -qx OK"
check "Dashboard, different setups" "python3 dbscen.py" "grep ' errs ' | grep -v 'errs \[\]' | wc -l | grep -qx 0"
check "Proxmox backups" "python3 t_pvebackup.py" "tail -1 | grep -qx OK"
check "Proxmox node updates" "python3 t_pveupdates.py" "tail -1 | grep -qx OK"
check "Proxmox in the weekly email" "python3 t_pveweek.py" "tail -1 | grep -qx OK"
check "TrueNAS in the weekly email" "python3 t_tnweek.py" "tail -1 | grep -qx OK"
check "Tailscale route" "python3 t_tsroute.py" "tail -1 | grep -qx OK"
check "Network shares" "python3 t_netshare.py" "tail -1 | grep -qx OK"
check "Network switch alignment" "python3 t_netalign.py" "tail -1 | grep -qx OK"
check "Glass server cards" "python3 t_glasscards.py" "tail -1 | grep -qx OK"
check "Sign-in page" "python3 t_login.py" "tail -1 | grep -qx OK"
check "Hidden tabs" "python3 t_tabs.py" "tail -1 | grep -qx OK"
check "Updater: release candidates" "python3 t_releases.py" "tail -1 | grep -qx OK"
check "Backup and restore" "python3 t_backup.py" "tail -1 | grep -qx OK"
check "Brand-new install, every page" "python3 t_fresh.py" "tail -1 | grep -qx OK"
check "IP reservations" "python3 t_reserve.py" "tail -1 | grep -qx OK"
check "Proxmox API" "python3 pveapi.py" "! grep -q Traceback"
check "Proxmox other nodes" "python3 t_pvefail.py" "grep -q 'pve-a down' && ! grep -q Traceback"

echo
if [ ${#FAILED[@]} -eq 0 ]; then echo "All checks passed"; exit 0; fi
echo "Failed: ${FAILED[*]}"; exit 1
