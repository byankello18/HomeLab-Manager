#!/usr/bin/env bash
# Removes HomeLab Manager from this (nginx) VM.
#   sudo ./uninstall.sh            remove the dashboard, keep its data in /var/lib/homelabmgr
#   sudo ./uninstall.sh --purge    also delete the data, the SSH key, the HTTPS CA and the homelabmgr user
# It doesn't touch the VMs on the dashboard; see README.md for removing its pieces from them.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run with sudo." >&2; exit 1; }
PURGE=no
[ "${1:-}" = "--purge" ] && PURGE=yes

if [ "$PURGE" = yes ]; then
  echo "This deletes the dashboard, your VM list, saved credentials, its SSH key and its HTTPS CA."
else
  echo "This removes the dashboard but keeps its data in /var/lib/homelabmgr (use --purge to delete it too)."
fi
if [ -t 0 ]; then
  printf 'Continue? (y/n) '; read -r ans
  [[ "$ans" =~ ^[Yy] ]] || { echo "Nothing changed."; exit 0; }
fi

echo "==> Stopping services"
systemctl disable --now homelabmgr-selfupgrade.path >/dev/null 2>&1 || true
systemctl disable --now homelabmgr-api >/dev/null 2>&1 || true
systemctl disable --now homelabmgr-watchdog.timer >/dev/null 2>&1 || true
systemctl stop homelabmgr-selfupgrade.service >/dev/null 2>&1 || true
rm -f /etc/systemd/system/homelabmgr-api.service /etc/systemd/system/homelabmgr-selfupgrade.service \
      /etc/systemd/system/homelabmgr-selfupgrade.path \
      /etc/systemd/system/homelabmgr-watchdog.service /etc/systemd/system/homelabmgr-watchdog.timer \
      /etc/systemd/system/nginx.service.d/homelabmgr.conf
systemctl daemon-reload

echo "==> Removing the nginx site"
rm -f /etc/nginx/sites-enabled/homelabmgr /etc/nginx/sites-available/homelabmgr \
      /etc/nginx/sites-enabled/homelabmgr-sites /etc/nginx/sites-available/homelabmgr-sites
if command -v nginx >/dev/null && nginx -t >/dev/null 2>&1; then
  systemctl reload nginx || true
fi

echo "==> Removing files"
rm -f /etc/cron.d/homelabmgr
rm -rf /opt/homelabmgr /var/www/homelabmgr /var/lib/homelabmgr-upgrade

if [ "$PURGE" = yes ]; then
  echo "==> Deleting data, settings, SSH key, HTTPS CA and the homelabmgr user"
  rm -rf /var/lib/homelabmgr /etc/homelabmgr /etc/homelabmgr.conf
  userdel -r homelabmgr >/dev/null 2>&1 || true
else
  echo "    kept: /var/lib/homelabmgr, /etc/homelabmgr.conf, /etc/homelabmgr/tls, /home/homelabmgr/.ssh"
  echo "    (running install.sh again picks them back up)"
fi
echo "Done. nginx itself is still installed."
