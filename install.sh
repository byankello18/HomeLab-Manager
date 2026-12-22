#!/bin/bash
# HomeLab Manager (homelabmgr) installer for an Ubuntu or Debian VM, or a Proxmox LXC container
# (deploy/proxmox-lxc.sh creates one and runs this inside it).
# Run from the extracted folder:
#     sudo ./install.sh                  install, or upgrade keeping your settings
#     sudo ./install.sh --reconfigure    upgrade and go through every question again
# Answers are saved in /etc/homelabmgr.conf. On an upgrade only questions that
# haven't been answered before are asked. Your VM list, SSH key and dashboard
# password are always kept.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo: sudo ./install.sh" >&2; exit 1; }
SRC="$(cd "$(dirname "$0")" && pwd)"
for f in VERSION CHANGELOG.md server/api.py server/selfupgrade.py server/release-key.pem server/askpass.sh agent/setup.sh.in \
         agent/windows-setup.ps1.in web/index.html web/js/core.js web/css/app.css; do
  [ -f "$SRC/$f" ] || { echo "Missing $f; run this from the extracted folder." >&2; exit 1; }
done

RECONFIGURE=no
case "${1:-}" in
  "") ;;
  --reconfigure) RECONFIGURE=yes ;;
  *) echo "Usage: sudo ./install.sh [--reconfigure]" >&2; exit 1 ;;
esac

VERSION="$(tr -d '[:space:]' < "$SRC/VERSION")"
OLD_VERSION="$(cat /opt/homelabmgr/VERSION 2>/dev/null | tr -d '[:space:]' || true)"
echo
if [ -z "$OLD_VERSION" ] && [ ! -d /opt/homelabmgr ]; then
  echo "Installing HomeLab Manager $VERSION"
elif [ -z "$OLD_VERSION" ]; then
  echo "Upgrading HomeLab Manager to $VERSION"
elif [ "$OLD_VERSION" = "$VERSION" ]; then
  echo "Reinstalling HomeLab Manager $VERSION"
else
  echo "Upgrading HomeLab Manager $OLD_VERSION -> $VERSION"
fi

CONF=/etc/homelabmgr.conf

# A container (Proxmox LXC) uses its host's clock and has no TUN device unless it's passed through
CONTAINER="$(systemd-detect-virt --container 2>/dev/null || true)"
[ "$CONTAINER" = none ] && CONTAINER=""
THIS=VM
if [ -n "$CONTAINER" ]; then
  THIS=container
  if [ "$CONTAINER" = lxc ]; then echo "Running in an LXC container: the time comes from its host"
  else echo "Running in a container ($CONTAINER): the time comes from its host"; fi
fi
SERVER_NAME="" LAN_CIDR="" WEB_USER="" ADD_SELF="" ALLOW_WEB_UPGRADE="" HTTPS="" CERT_FILE="" KEY_FILE=""
FRESH=yes; [ -f /etc/nginx/sites-available/homelabmgr ] && FRESH=no
# shellcheck disable=SC1090
[ -f "$CONF" ] && . "$CONF"

# ---------------------------------------------------------------- questions
TTY=""
if { : > /dev/tty; } 2>/dev/null; then TTY=/dev/tty; fi

ASKED=no
intro() {
  [ "$ASKED" = yes ] && return
  ASKED=yes
  echo
  echo "Press Enter to accept the suggestion in [brackets]."
  echo
}
ask() {  # ask VAR "Question" "default" regex
  local var="$1" q="$2" def="$3" re="$4" ans
  intro
  while true; do
    ans=""
    if [ -n "$TTY" ]; then
      printf '%s\n  [%s]: ' "$q" "$def" > "$TTY"
      IFS= read -r ans < "$TTY" || true
    fi
    ans="${ans:-$def}"
    if [[ "$ans" =~ $re ]]; then printf -v "$var" '%s' "$ans"; return; fi
    if [ -z "$TTY" ]; then echo "Invalid value for $var: $ans" >&2; exit 1; fi
    echo "  That doesn't look right, try again." > "$TTY"
  done
}
# ask only if there's no saved answer yet (or --reconfigure)
need() { [ "$RECONFIGURE" = yes ] || [ -z "${!1:-}" ]; }

MY_IP="$(ip -o -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' || true)"
MY_DEV="$(ip -o -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* dev \([^ ]*\).*/\1/p' || true)"
GUESS_CIDR="$(ip -o -4 route show dev "${MY_DEV:-lo}" scope link 2>/dev/null | awk '$1 ~ /\// {print $1; exit}' || true)"
DOMAIN="$(hostname -d 2>/dev/null || true)"
SELF_NAME="$(hostname -f 2>/dev/null || true)"

HOST_RE='^[A-Za-z0-9]([A-Za-z0-9-]{0,62})(\.[A-Za-z0-9]([A-Za-z0-9-]{0,62}))*$'
CIDR_RE='^([0-9]{1,3}\.){3}[0-9]{1,3}/([0-9]|[12][0-9]|3[0-2])$'
USER_RE='^[A-Za-z0-9._-]{1,32}$'
# This VM's full name (FQDN). hostname -f only knows it if the VM is configured with a
# domain, so also try a reverse DNS lookup of its IP, then the network's search domain.
if [[ "$SELF_NAME" != *.* ]] && [ -n "$MY_IP" ]; then
  PTR="$(getent hosts "$MY_IP" 2>/dev/null | awk '{print $2; exit}' | sed 's/\.$//' || true)"
  [[ "$PTR" == *.* ]] && SELF_NAME="$PTR"
fi
if [[ "$SELF_NAME" != *.* ]]; then
  SEARCH="$(resolvectl domain 2>/dev/null | awk '{for (i = 2; i <= NF; i++) if ($i ~ /\./ && $i !~ /^[~(]/) {print $i; exit}}' || true)"
  [ -z "$SEARCH" ] && SEARCH="$(awk '/^search /{print $2; exit}' /etc/resolv.conf 2>/dev/null || true)"
  [ -n "$SEARCH" ] && SELF_NAME="$(hostname -s).$SEARCH"
fi
[[ "$SELF_NAME" == *.* && "$SELF_NAME" =~ $HOST_RE ]] || SELF_NAME="$(hostname)"

# If server_name was changed by hand in nginx, keep that instead of overwriting it
SITE_FILE=/etc/nginx/sites-available/homelabmgr
if [ -f "$SITE_FILE" ] && [ "$RECONFIGURE" = no ]; then
  NGINX_NAMES="$(sed -n 's/^[[:space:]]*server_name[[:space:]]\+\([^;]*\);.*/\1/p' "$SITE_FILE" | head -1 | xargs)"
  if [ -n "$NGINX_NAMES" ] && [ "$NGINX_NAMES" != "$SERVER_NAME" ]; then
    echo "Keeping the web address set in nginx: $NGINX_NAMES (was $SERVER_NAME in $CONF)"
    SERVER_NAME="$NGINX_NAMES"
  fi
fi
NAMES_RE='^[A-Za-z0-9]([A-Za-z0-9.-]{0,252})( [A-Za-z0-9]([A-Za-z0-9.-]{0,252})){0,3}$'
if need SERVER_NAME; then
  ask SERVER_NAME "Web address for the dashboard (the name you'll type in the browser; several allowed, space separated):" \
      "${SERVER_NAME:-homelab.${DOMAIN:-home.lan}}" "$NAMES_RE"
fi
if need LAN_CIDR; then
  ask LAN_CIDR "Network allowed to open the dashboard (anything else is refused):" \
      "${LAN_CIDR:-${GUESS_CIDR:-192.168.1.0/24}}" "$CIDR_RE"
fi
if need WEB_USER; then
  ask WEB_USER "Login name for the first account (a super admin; add others in Settings → Users):" "${WEB_USER:-admin}" "$USER_RE"
fi
if need ADD_SELF; then
  ask ADD_SELF "Show this $THIS ($SELF_NAME) on the dashboard too? (y/n)" "${ADD_SELF:-y}" '^[YyNn]'
fi
ADD_SELF="$(printf '%s' "$ADD_SELF" | cut -c1 | tr 'YN' 'yn')"
if need ALLOW_WEB_UPGRADE; then
  ask ALLOW_WEB_UPGRADE "Allow installing new versions of the dashboard from its web page? (y/n)" \
      "${ALLOW_WEB_UPGRADE:-y}" '^[YyNn]'
fi
ALLOW_WEB_UPGRADE="$(printf '%s' "$ALLOW_WEB_UPGRADE" | cut -c1 | tr 'YN' 'yn')"
if need HTTPS; then
  if [ -z "$TTY" ] && [ "$FRESH" = no ]; then
    HTTPS=n      # upgrading from the web page: keep plain HTTP; HTTPS can be turned on in Settings
  else
    ask HTTPS "Use HTTPS? The dashboard makes its own certificate authority, which you trust once on your PCs (y/n)" \
        "${HTTPS:-y}" '^[YyNn]'
  fi
fi
HTTPS="$(printf '%s' "$HTTPS" | cut -c1 | tr 'YN' 'yn')"
SCHEME=http; [ "$HTTPS" = y ] && SCHEME=https

SET_PASSWORD=yes
if python3 "$SRC/server/auth.py" has "$WEB_USER" 2>/dev/null; then
  SET_PASSWORD=no
  if [ "$RECONFIGURE" = yes ]; then
    ask KEEP_PW "Keep $WEB_USER's current password? (y/n)" "y" '^[YyNn]'
    [[ "$KEEP_PW" =~ ^[Yy] ]] || SET_PASSWORD=yes
  fi
fi
if [ "$SET_PASSWORD" = yes ]; then
  [ -n "$TTY" ] || { echo "A terminal is needed to set the password." >&2; exit 1; }
  intro
  while true; do
    printf 'Password for %s: ' "$WEB_USER" > "$TTY"; IFS= read -rs PW1 < "$TTY"; echo > "$TTY"
    printf 'Type it again: ' > "$TTY"; IFS= read -rs PW2 < "$TTY"; echo > "$TTY"
    if [ "${#PW1}" -lt 8 ]; then echo "  Use at least 8 characters." > "$TTY"
    elif [ "$PW1" != "$PW2" ]; then echo "  They didn't match, try again." > "$TTY"
    else break; fi
  done
fi

if [ "$ASKED" = no ]; then
  echo "Using your saved settings: $SCHEME://${SERVER_NAME%% *}/ (login $WEB_USER), allowed from $LAN_CIDR,"
  echo "this $THIS on the dashboard: $([ "$ADD_SELF" = y ] && echo yes || echo no), upgrades from the page: $([ "$ALLOW_WEB_UPGRADE" = y ] && echo on || echo off)."
  echo "To change them: sudo ./install.sh --reconfigure"
fi

cat > "$CONF" <<EOF
# HomeLab Manager install settings (reused when install.sh runs again)
SERVER_NAME='$SERVER_NAME'
LAN_CIDR=$LAN_CIDR
WEB_USER=$WEB_USER
ADD_SELF=$ADD_SELF
ALLOW_WEB_UPGRADE=$ALLOW_WEB_UPGRADE
HTTPS=$HTTPS
EOF
# your own certificate, if you set one (see README)
[ -n "$CERT_FILE" ] && [ -n "$KEY_FILE" ] && printf "CERT_FILE='%s'\nKEY_FILE='%s'\n" "$CERT_FILE" "$KEY_FILE" >> "$CONF"
chmod 644 "$CONF"
echo

# ------------------------------------------------------------------ install
echo "==> Installing packages (nginx, python3, ssh client, python3-cryptography for phone alerts, smbclient for backups, ipmitool for older server BMCs)"
APT=(apt-get -o DPkg::Lock::Timeout=300 -qq)     # wait for unattended-upgrades instead of failing
"${APT[@]}" update
DEBIAN_FRONTEND=noninteractive "${APT[@]}" install -y nginx python3 python3-cryptography openssh-client openssl smbclient sudo cron >/dev/null
# ipmitool alone: on Debian it brings openipmi along, whose service loads drivers for a BMC in this machine
# and fails where there's none (a container, most VMs). The dashboard only uses ipmitool over the network.
DEBIAN_FRONTEND=noninteractive "${APT[@]}" install -y --no-install-recommends ipmitool >/dev/null
if systemctl is-failed --quiet openipmi.service 2>/dev/null; then
  systemctl disable --now openipmi.service >/dev/null 2>&1 || true
  systemctl reset-failed openipmi.service 2>/dev/null || true
  echo "    turned off openipmi (its service failed: there's no BMC in this $THIS for it)"
fi

echo "==> Creating the homelabmgr service user"
id homelabmgr >/dev/null 2>&1 || useradd -m -s /bin/bash -c "HomeLab Manager" homelabmgr
passwd -l homelabmgr >/dev/null 2>&1 || true
install -d -m 700 -o homelabmgr -g homelabmgr /home/homelabmgr/.ssh
if [ ! -f /home/homelabmgr/.ssh/homelabmgr_ed25519 ]; then
  sudo -u homelabmgr ssh-keygen -q -t ed25519 -N "" -C "homelabmgr@$(hostname)" -f /home/homelabmgr/.ssh/homelabmgr_ed25519
  echo "    generated SSH key /home/homelabmgr/.ssh/homelabmgr_ed25519"
fi
# label the key as this app's (shown in each VM's authorized_keys)
sudo -u homelabmgr ssh-keygen -q -c -C "homelabmgr@$(hostname -s)" -f /home/homelabmgr/.ssh/homelabmgr_ed25519 >/dev/null 2>&1 || true

echo "==> Installing files"
install -d -m 755 /opt/homelabmgr /opt/homelabmgr/agent
rm -f /opt/homelabmgr/*.py /opt/homelabmgr/*.pem /opt/homelabmgr/agent/*         # so files a newer version dropped don't linger
install -m 644 "$SRC"/server/*.py "$SRC"/CHANGELOG.md /opt/homelabmgr/
chmod 700 /opt/homelabmgr/selfupgrade.py                   # runs as root
install -m 755 "$SRC"/server/askpass.sh /opt/homelabmgr/
install -m 644 "$SRC"/server/release-key.pem /opt/homelabmgr/      # checks releases downloaded from GitHub
install -m 644 "$SRC"/agent/* /opt/homelabmgr/agent/
# only the dashboard (and root) can read its state: saved logins, keys and settings live here
install -d -m 750 -o homelabmgr -g homelabmgr /var/lib/homelabmgr /var/lib/homelabmgr/jobs
install -d -m 700 -o homelabmgr -g homelabmgr /var/lib/homelabmgr/upgrade      # dashboard drops upgrades here
install -d -m 755 -o root -g root /var/lib/homelabmgr-upgrade           # root's upgrade status + log
install -m 644 "$SRC"/VERSION /opt/homelabmgr/VERSION
# the web page: everything in /var/www/homelabmgr is replaced, except the published CA certificate
install -d -m 755 -o root -g root /var/www/homelabmgr
find /var/www/homelabmgr -mindepth 1 -maxdepth 1 ! -name homelabmgr-ca.crt -exec rm -rf {} +
cp -r "$SRC"/web/. /var/www/homelabmgr/
sed -i "s/__VERSION__/$VERSION/g" /var/www/homelabmgr/index.html
chown -R root:root /var/www/homelabmgr
find /var/www/homelabmgr -type d -exec chmod 755 {} + ; find /var/www/homelabmgr -type f -exec chmod 644 {} +
if [ "$SET_PASSWORD" = yes ]; then
  printf '%s' "$PW1" | sudo -u homelabmgr python3 /opt/homelabmgr/auth.py set "$WEB_USER" >/dev/null
  unset PW1 PW2
  echo "    password set for $WEB_USER"
fi

echo "==> Installing the API service"
cat > /etc/systemd/system/homelabmgr-api.service <<'EOF'
[Unit]
Description=HomeLab Manager API
After=network-online.target
Wants=network-online.target

[Service]
User=homelabmgr
Group=homelabmgr
WorkingDirectory=/opt/homelabmgr
ExecStart=/usr/bin/python3 /opt/homelabmgr/api.py
# fewer malloc arenas: a long-running threaded Python otherwise keeps memory it has finished with
Environment=MALLOC_ARENA_MAX=2
Restart=always
RestartSec=3
NoNewPrivileges=true
# only to send pings (the DNS tab's IP map); nothing else
AmbientCapabilities=CAP_NET_RAW
CapabilityBoundingSet=CAP_NET_RAW
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths=/var/lib/homelabmgr /home/homelabmgr/.ssh
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable homelabmgr-api >/dev/null 2>&1
systemctl restart homelabmgr-api

echo "==> Web page upgrades: $([ "$ALLOW_WEB_UPGRADE" = y ] && echo on || echo off)"
cat > /etc/systemd/system/homelabmgr-selfupgrade.service <<'EOF'
[Unit]
Description=HomeLab Manager: install a dashboard version uploaded from the web page

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/homelabmgr/selfupgrade.py
TimeoutStartSec=25min
EOF
cat > /etc/systemd/system/homelabmgr-selfupgrade.path <<'EOF'
[Unit]
Description=HomeLab Manager: watch for upgrades uploaded from the web page

[Path]
PathExists=/var/lib/homelabmgr/upgrade/request.json
Unit=homelabmgr-selfupgrade.service

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
if [ "$ALLOW_WEB_UPGRADE" = y ]; then
  systemctl enable --now homelabmgr-selfupgrade.path >/dev/null 2>&1
else
  systemctl disable --now homelabmgr-selfupgrade.path >/dev/null 2>&1 || true
fi

echo "==> Keeping the web page up (nginx retries after a failed start; a watchdog every 2 minutes)"
# nginx: if it fails to start (say DNS isn't ready yet after a reboot), keep trying
install -d /etc/systemd/system/nginx.service.d
cat > /etc/systemd/system/nginx.service.d/homelabmgr.conf <<'EOF'
# HomeLab Manager: don't stay down after a failed start
[Unit]
After=network-online.target nss-lookup.target
Wants=network-online.target
StartLimitIntervalSec=0
[Service]
Restart=on-failure
RestartSec=15
EOF
cat > /etc/systemd/system/homelabmgr-watchdog.service <<'EOF'
[Unit]
Description=HomeLab Manager: restart nginx or the API if the web page is down

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /opt/homelabmgr/watchdog.py
TimeoutStartSec=10min
EOF
cat > /etc/systemd/system/homelabmgr-watchdog.timer <<'EOF'
[Unit]
Description=HomeLab Manager: check the web page every 2 minutes

[Timer]
OnBootSec=3min
OnUnitActiveSec=2min

[Install]
WantedBy=timers.target
EOF
chmod 700 /opt/homelabmgr/watchdog.py
systemctl daemon-reload
systemctl enable --now homelabmgr-watchdog.timer >/dev/null 2>&1

# Tailscale (Settings → Remote access): if it's installed, the dashboard runs it as its operator
if command -v tailscale >/dev/null 2>&1 && systemctl is-active --quiet tailscaled; then
  tailscale set --operator=homelabmgr >/dev/null 2>&1 && echo "==> Tailscale: the dashboard is its operator"
elif [ -n "$CONTAINER" ] && command -v tailscale >/dev/null 2>&1 && [ ! -c /dev/net/tun ]; then
  echo "==> Tailscale is installed but this container has no /dev/net/tun. On the Proxmox host, add to"
  echo "    /etc/pve/lxc/<container id>.conf, then restart the container:"
  echo "        lxc.cgroup2.devices.allow: c 10:200 rwm"
  echo "        lxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file"
fi

echo "==> Scheduling the checks (how often: Settings → Servers → Check intervals)"
cat > /etc/cron.d/homelabmgr <<'EOF'
# HomeLab Manager: check every VM's updates, health and containers when it's due (every 15
# minutes unless set otherwise in Settings → Servers → Check intervals)
*/5 * * * * homelabmgr /usr/bin/python3 /opt/homelabmgr/collect.py --scheduled >/dev/null 2>&1
# light sample for the 24-hour graphs, vCenter when it's due, and the Veeam server's results
2-59/5 * * * * homelabmgr /usr/bin/python3 /opt/homelabmgr/collect.py sample >/dev/null 2>&1
# renew HTTPS certificates (the app's and its sites') within 30 days of expiring
17 4 * * * root /usr/bin/python3 /opt/homelabmgr/nginxsite.py renew >/dev/null 2>&1
EOF
chmod 644 /etc/cron.d/homelabmgr
# first install: check every VM now so the page isn't empty (upgrades keep the last results)
[ -f /var/lib/homelabmgr/status.json ] || sudo -u homelabmgr /usr/bin/python3 /opt/homelabmgr/collect.py >/dev/null

if [ "$ADD_SELF" = y ]; then
  echo "==> Adding this $THIS ($SELF_NAME) to the dashboard"
  if [ ! -x /usr/sbin/sshd ]; then
    echo "    installing openssh-server (the dashboard checks every VM over SSH, this one too)"
    DEBIAN_FRONTEND=noninteractive "${APT[@]}" install -y openssh-server >/dev/null
  fi
  SELF_SETUP="$(mktemp)"
  sudo -u homelabmgr python3 /opt/homelabmgr/api.py setup-script > "$SELF_SETUP"
  bash "$SELF_SETUP" >/dev/null
  rm -f "$SELF_SETUP"
  if ! sudo -u homelabmgr /usr/bin/python3 /opt/homelabmgr/collect.py --add-self "$SELF_NAME" | sed 's/^/    /'; then
    echo "    !! Couldn't check this VM over SSH (homelabmgr@127.0.0.1). It's on the dashboard,"
    echo "       but will show as unreachable until SSH to 127.0.0.1 works."
  fi
else
  sudo -u homelabmgr /usr/bin/python3 /opt/homelabmgr/collect.py --remove-self
fi

# first install: turn off nginx's stock welcome page, which otherwise answers for any name or
# address nginx doesn't know (the app's own site takes over as the fallback)
if [ "$FRESH" = yes ] && [ "$(readlink /etc/nginx/sites-enabled/default 2>/dev/null)" = /etc/nginx/sites-available/default ]; then
  rm -f /etc/nginx/sites-enabled/default
  echo "==> Turned off nginx's welcome page"
fi

echo "==> Writing the nginx site for $SERVER_NAME ($([ "$HTTPS" = y ] && echo HTTPS || echo HTTP), allowed from $LAN_CIDR)"
python3 /opt/homelabmgr/nginxsite.py apply

sleep 1
if ! systemctl is-active --quiet homelabmgr-api; then
  echo "!! homelabmgr-api failed to start. See: journalctl -u homelabmgr-api -n 50" >&2
  exit 1
fi

FQDN="$(hostname -f 2>/dev/null || hostname)"
WEB_NAME="${SERVER_NAME%% *}"
if [ "${WEB_NAME,,}" = "${FQDN,,}" ] || [ "${WEB_NAME,,}" = "${FQDN%%.*}" ]; then
  DNS_HINT="an A record to ${MY_IP:-its IP address}"       # its own name: a CNAME would point at itself
else
  DNS_HINT="an A record to ${MY_IP:-its IP address}, or a CNAME to $FQDN"
fi
cat <<EOF

HomeLab Manager $VERSION is installed.
  Dashboard:  $SCHEME://${SERVER_NAME%% *}/   (login: $WEB_USER)
  Logs:       journalctl -u homelabmgr-api -f

Last step: add a DNS record for $SERVER_NAME pointing at this $THIS:
  $DNS_HINT.

To check it works before DNS is in place (should print {"user": null}):
  curl -k -H "Host: ${SERVER_NAME%% *}" $SCHEME://${MY_IP:-127.0.0.1}/api/me
EOF
if [ "$HTTPS" = y ] && [ -z "$CERT_FILE" ]; then
  cat <<EOF

HTTPS uses the dashboard's own certificate authority. Until your PCs trust it,
browsers show a warning. Download it from http://${SERVER_NAME%% *}/homelabmgr-ca.crt
(or Settings on the dashboard) and see "Trusting the certificate" in README.md.
EOF
fi
