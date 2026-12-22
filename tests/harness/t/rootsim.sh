#!/bin/bash
# stands in for homelabmgr-selfupgrade.path/.service in tests
export HOMELABMGR_UPGRADE_INBOX=/tmp/hs/inbox HOMELABMGR_UPGRADE_OUT=/tmp/hs/out HOMELABMGR_CONF=/tmp/hs/updash.conf \
  HOMELABMGR_SITE=/tmp/hs/avail/homelabmgr HOMELABMGR_SITE_ENABLED=/tmp/hs/enabled/homelabmgr \
  HOMELABMGR_PROXIES=/tmp/hs/avail/homelabmgr-sites HOMELABMGR_PROXIES_ENABLED=/tmp/hs/enabled/homelabmgr-sites \
  HOMELABMGR_SITES=/tmp/t/state/sites.json HOMELABMGR_TLS=/tmp/hs/tls HOMELABMGR_WEB=/tmp/hs/web \
  HOMELABMGR_NGINX_TEST="${NGINX_TEST_CMD:-true}" HOMELABMGR_NGINX_RELOAD=true
while true; do
  if [ -f /tmp/hs/inbox/request.json ]; then sleep 0.5; python3 /home/claude/updash2/server/selfupgrade.py >> /tmp/t/rootsim.log 2>&1; fi
  sleep 0.5
done
