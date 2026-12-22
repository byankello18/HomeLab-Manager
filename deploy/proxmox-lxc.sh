#!/bin/bash
# HomeLab Manager in a Proxmox LXC container.
# Run as root on a Proxmox host, from the extracted release folder:
#     tar xzf homelab-manager-X.Y.Z.tar.gz && cd homelabmgr && ./deploy/proxmox-lxc.sh
# It creates an unprivileged Debian container, copies this release into it and runs the normal installer
# there (its questions and the dashboard password are asked as usual). Every answer has a default; set it
# ahead of time instead with an environment variable of the same name, e.g. CTID=120 MEMORY=1024 ./deploy/...
# Upgrades afterwards come from the dashboard's own About & Updates, as on a VM.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run as root on the Proxmox host." >&2; exit 1; }
command -v pct >/dev/null && command -v pveam >/dev/null || { echo "This is for a Proxmox VE host (pct and pveam not found)." >&2; exit 1; }
SRC="$(cd "$(dirname "$0")/.." && pwd)"
[ -f "$SRC/install.sh" ] && [ -f "$SRC/VERSION" ] || { echo "Run this from the extracted release folder (install.sh not found)." >&2; exit 1; }
VERSION="$(tr -d '[:space:]' < "$SRC/VERSION")"

ask() {   # ask VAR "Question" "default" regex
  local var="$1" q="$2" def="$3" re="$4" ans
  if [ -n "${!var:-}" ]; then def="${!var}"; fi
  while true; do
    printf '%s\n  [%s]: ' "$q" "$def"
    IFS= read -r ans || true
    ans="${ans:-$def}"
    if [[ "$ans" =~ $re ]]; then printf -v "$var" '%s' "$ans"; return; fi
    echo "  That doesn't look right, try again."
  done
}

echo
echo "HomeLab Manager $VERSION in a Proxmox LXC container"
echo

NEXT="$(pvesh get /cluster/nextid 2>/dev/null || echo 100)"
ROOT_STORES="$(pvesm status -content rootdir 2>/dev/null | awk 'NR>1 && $3=="active" {print $1}' | tr '\n' ' ')"
DEF_ROOT="$(echo "$ROOT_STORES" | tr ' ' '\n' | grep -x local-lvm || echo "$ROOT_STORES" | awk '{print $1}')"
TMPL_STORES="$(pvesm status -content vztmpl 2>/dev/null | awk 'NR>1 && $3=="active" {print $1}' | tr '\n' ' ')"
DEF_TMPL="$(echo "$TMPL_STORES" | tr ' ' '\n' | grep -x local || echo "$TMPL_STORES" | awk '{print $1}')"

ask CTID "Container ID:" "$NEXT" '^[1-9][0-9]{2,8}$'
pct status "$CTID" >/dev/null 2>&1 && { echo "Container $CTID already exists." >&2; exit 1; }
ask CT_NAME "Host name:" "homelabmgr" '^[A-Za-z0-9]([A-Za-z0-9-]{0,62})$'
ask CORES "CPU cores:" "1" '^[1-9][0-9]?$'
ask MEMORY "Memory (MB):" "1024" '^[1-9][0-9]{2,5}$'
ask DISK "Disk size (GB):" "4" '^[1-9][0-9]{0,3}$'
ask ROOT_STORE "Storage for its disk (${ROOT_STORES:-none found}):" "${DEF_ROOT:-local-lvm}" '^[A-Za-z0-9._-]+$'
ask TMPL_STORE "Storage for the Debian template (${TMPL_STORES:-none found}):" "${DEF_TMPL:-local}" '^[A-Za-z0-9._-]+$'
ask BRIDGE "Network bridge:" "vmbr0" '^[A-Za-z0-9._-]+$'
ask IP_ADDR "Address: dhcp, or a fixed one like 192.168.1.30/24:" "dhcp" '^(dhcp|([0-9]{1,3}\.){3}[0-9]{1,3}/[0-9]{1,2})$'
GW=""
if [ "$IP_ADDR" != dhcp ]; then
  ask GW "Gateway:" "$(echo "$IP_ADDR" | sed -E 's#^(([0-9]+\.){3})[0-9]+/.*#\11#')" '^([0-9]{1,3}\.){3}[0-9]{1,3}$'
fi
ask VLAN "VLAN tag (blank for none):" "${VLAN:-}" '^([0-9]{1,4})?$'
ask TUN "Allow Tailscale inside it (passes /dev/net/tun through)? (y/n)" "n" '^[YyNn]'
ask ONBOOT "Start it when the host boots? (y/n)" "y" '^[YyNn]'

echo
ARCH="$(dpkg --print-architecture 2>/dev/null || echo amd64)"     # templates come for amd64 and arm64: only this node's
echo "==> Finding the newest Debian template ($ARCH)"
pveam update >/dev/null 2>&1 || echo "    (couldn't refresh the template list; using what's known)"
TEMPLATE="$(pveam available --section system 2>/dev/null | awk '{print $2}' | grep -E '^debian-[0-9]+-standard_' | grep "_${ARCH}\." | sort -V | tail -1)"
[ -n "$TEMPLATE" ] || { echo "No Debian template for $ARCH found in 'pveam available'." >&2; exit 1; }
if ! pveam list "$TMPL_STORE" 2>/dev/null | grep -q "$TEMPLATE"; then
  echo "    downloading $TEMPLATE to $TMPL_STORE"
  pveam download "$TMPL_STORE" "$TEMPLATE" >/dev/null
fi

TMP=""
CREATED=""
cleanup() {
  local rc=$?
  [ -n "$TMP" ] && rm -f "$TMP"
  if [ "$rc" -ne 0 ] && [ -n "$CREATED" ]; then
    echo >&2
    echo "Setting up container $CTID didn't finish. To remove it and start over:" >&2
    echo "    pct stop $CTID 2>/dev/null; pct destroy $CTID" >&2
  fi
}
trap cleanup EXIT

echo "==> Creating container $CTID ($CT_NAME)"
NET="name=eth0,bridge=$BRIDGE,ip=$IP_ADDR${GW:+,gw=$GW}${VLAN:+,tag=$VLAN}"
pct create "$CTID" "$TMPL_STORE:vztmpl/$TEMPLATE" --hostname "$CT_NAME" --cores "$CORES" --memory "$MEMORY" --swap 512 \
  --rootfs "$ROOT_STORE:$DISK" --net0 "$NET" --unprivileged 1 --features nesting=1 --ostype debian \
  --onboot "$([ "${ONBOOT,,}" = y ] && echo 1 || echo 0)" --timezone host >/dev/null
CREATED=1
if [ "${TUN,,}" = y ]; then
  printf '%s\n' "lxc.cgroup2.devices.allow: c 10:200 rwm" "lxc.mount.entry: /dev/net/tun dev/net/tun none bind,create=file" \
    >> "/etc/pve/lxc/$CTID.conf"
  echo "    /dev/net/tun passed through for Tailscale"
fi

echo "==> Starting it and waiting for the network"
pct start "$CTID" || { echo "Container $CTID was made but won't start ('pct start $CTID --debug' says why)." >&2; exit 1; }
pct exec "$CTID" -- sh -c 'for i in $(seq 90); do getent hosts deb.debian.org >/dev/null 2>&1 && exit 0; sleep 1; done; exit 1' \
  || { echo "The container has no working network or DNS after 90 seconds. Check the bridge and address, then run the" >&2
       echo "installer by hand: pct enter $CTID, then /root/homelabmgr/install.sh" >&2; }

echo "==> Copying $VERSION into it"
TMP="$(mktemp)"
tar -C "$SRC/.." --exclude=.git --exclude=tests --exclude=__pycache__ -czf "$TMP" "$(basename "$SRC")"
pct push "$CTID" "$TMP" /root/homelabmgr.tar.gz
pct exec "$CTID" -- sh -c "rm -rf /root/homelabmgr && mkdir -p /root/homelabmgr && tar -xzf /root/homelabmgr.tar.gz -C /root/homelabmgr --strip-components=1 && rm /root/homelabmgr.tar.gz"

echo "==> Running the installer inside it"
echo
# the installer asks its questions on a terminal: script gives it one inside the container
# C.UTF-8 is in every Debian container; the language this shell asks for (en_US.UTF-8, say) may not be, and apt
# and perl then print a page of locale warnings
pct exec "$CTID" -- env LANG=C.UTF-8 LC_ALL=C.UTF-8 LANGUAGE= script -qec "cd /root/homelabmgr && ./install.sh" /dev/null

ADDR="$(pct exec "$CTID" -- env LC_ALL=C.UTF-8 sh -c "ip -o -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p'" || true)"
echo
echo "Done: container $CTID ($CT_NAME)${ADDR:+ at $ADDR}. Open the web address you chose; new versions install from"
echo "About & Updates. To move an existing dashboard here, make a backup in the old one (Settings → Backup) and"
echo "restore it in this one."
