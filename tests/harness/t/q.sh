#!/bin/bash
# HomeLab VM Dashboard (updash) installer for the nginx VM (Ubuntu).
# Run from the extracted folder:
#     sudo ./install.sh                  install, or upgrade keeping your settings
#     sudo ./install.sh --reconfigure    upgrade and go through every question again
# Answers are saved in /etc/updash.conf. On an upgrade only questions that
# haven't been answered before are asked. Your VM list, SSH key and dashboard
# password are always kept.
set -euo pipefail


SRC=/home/claude/updash2
for f in VERSION CHANGELOG.md server/api.py server/auth.py server/collect.py server/registry.py \
         server/askpass.sh server/selfupgrade.py \
         agent/probe.py agent/updash-upgrade agent/updash-docker agent/setup.sh.in web/index.html; do
  [ -f "$SRC/$f" ] || { echo "Missing $f; run this from the extracted updash folder." >&2; exit 1; }
done

RECONFIGURE=no
case "${1:-}" in
  "") ;;
  --reconfigure) RECONFIGURE=yes ;;
  *) echo "Usage: sudo ./install.sh [--reconfigure]" >&2; exit 1 ;;
esac

VERSION="$(tr -d '[:space:]' < "$SRC/VERSION")"
OLD_VERSION="$(cat /tmp/t/oldver 2>/dev/null | tr -d '[:space:]' || true)"
echo
if [ -z "$OLD_VERSION" ] && [ ! -d /opt/updash ]; then
  echo "Installing HomeLab VM Dashboard $VERSION"
elif [ -z "$OLD_VERSION" ]; then
  echo "Upgrading HomeLab VM Dashboard to $VERSION"
elif [ "$OLD_VERSION" = "$VERSION" ]; then
  echo "Reinstalling HomeLab VM Dashboard $VERSION"
else
  echo "Upgrading HomeLab VM Dashboard $OLD_VERSION -> $VERSION"
fi

CONF=/tmp/t/updash.conf
SERVER_NAME="" LAN_CIDR="" WEB_USER="" ADD_SELF="" ALLOW_WEB_UPGRADE=""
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
[[ "$SELF_NAME" == *.* && "$SELF_NAME" =~ $HOST_RE ]] || SELF_NAME="$(hostname)"

if need SERVER_NAME; then
  ask SERVER_NAME "Web address for the dashboard (the name you'll type in the browser):" \
      "${SERVER_NAME:-updates.${DOMAIN:-home.lan}}" "$HOST_RE"
fi
if need LAN_CIDR; then
  ask LAN_CIDR "Network allowed to open the dashboard (anything else is refused):" \
      "${LAN_CIDR:-${GUESS_CIDR:-192.168.1.0/24}}" "$CIDR_RE"
fi
if need WEB_USER; then
  ask WEB_USER "Dashboard login name:" "${WEB_USER:-admin}" "$USER_RE"
fi
if need ADD_SELF; then
  ask ADD_SELF "Show this VM ($SELF_NAME) on the dashboard too? (y/n)" "${ADD_SELF:-y}" '^[YyNn]'
fi
ADD_SELF="$(printf '%s' "$ADD_SELF" | cut -c1 | tr 'YN' 'yn')"
if need ALLOW_WEB_UPGRADE; then
  ask ALLOW_WEB_UPGRADE "Allow installing new versions of the dashboard from its web page? (y/n)" \
      "${ALLOW_WEB_UPGRADE:-y}" '^[YyNn]'
fi
ALLOW_WEB_UPGRADE="$(printf '%s' "$ALLOW_WEB_UPGRADE" | cut -c1 | tr 'YN' 'yn')"

SET_PASSWORD=yes
if UPDASH_STATE=/tmp/t/qstate python3 "$SRC/server/auth.py" has "$WEB_USER" 2>/dev/null; then
  SET_PASSWORD=no
  if [ "$RECONFIGURE" = yes ]; then
    ask KEEP_PW "Keep the current dashboard password? (y/n)" "y" '^[YyNn]'
    [[ "$KEEP_PW" =~ ^[Yy] ]] || SET_PASSWORD=yes
  fi
fi
if [ "$SET_PASSWORD" = yes ]; then
  [ -n "$TTY" ] || { echo "A terminal is needed to set the dashboard password." >&2; exit 1; }
  intro
  while true; do
    printf 'Dashboard password for %s: ' "$WEB_USER" > "$TTY"; IFS= read -rs PW1 < "$TTY"; echo > "$TTY"
    printf 'Type it again: ' > "$TTY"; IFS= read -rs PW2 < "$TTY"; echo > "$TTY"
    if [ -z "$PW1" ]; then echo "  The password can't be empty." > "$TTY"
    elif [ "$PW1" != "$PW2" ]; then echo "  They didn't match, try again." > "$TTY"
    else break; fi
  done
fi

if [ "$ASKED" = no ]; then
  echo "Using your saved settings: http://$SERVER_NAME/ (login $WEB_USER), allowed from $LAN_CIDR,"
  echo "this VM on the dashboard: $([ "$ADD_SELF" = y ] && echo yes || echo no), upgrades from the page: $([ "$ALLOW_WEB_UPGRADE" = y ] && echo on || echo off)."
  echo "To change them: sudo ./install.sh --reconfigure"
fi

cat > "$CONF" <<EOF
# updash install settings (reused when install.sh runs again)
SERVER_NAME=$SERVER_NAME
LAN_CIDR=$LAN_CIDR
WEB_USER=$WEB_USER
ADD_SELF=$ADD_SELF
ALLOW_WEB_UPGRADE=$ALLOW_WEB_UPGRADE
EOF
chmod 644 "$CONF"
echo

echo "RESULT: self=$ADD_SELF web_upgrade=$ALLOW_WEB_UPGRADE set_pw=$SET_PASSWORD"
