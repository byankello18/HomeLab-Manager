cd /tmp/t && source env.sh
export HOMELABMGR_CONF=/tmp/hs/updash.conf HOMELABMGR_WEB=/tmp/hs/web HOMELABMGR_UPGRADE_INBOX=/tmp/hs/inbox HOMELABMGR_UPGRADE_OUT=/tmp/hs/out
pkill -f run_api.py; pkill -f "proxy.py full"; pkill -f fakevc.py; pkill -f rootsim.sh; pkill -f "fakeuni""fi"; sleep 0.3
(SSL_CERT_FILE=/tmp/t/cabundle.pem nohup env NO_PROXY="127.0.0.2,127.0.0.3,127.0.0.9,$NO_PROXY" no_proxy="127.0.0.2,127.0.0.3,127.0.0.9,$no_proxy" MALLOC_ARENA_MAX=2 HOMELABMGR_PLEXTV=http://127.0.0.1:32400 HOMELABMGR_PLEXAUTH=http://127.0.0.1:32400/auth python3 run_api.py > api.log 2>&1 &); (nohup python3 proxy.py full 8099 > proxy.log 2>&1 &); (nohup python3 /tmp/t/fakevc.py 8443 > fakevc.log 2>&1 &); (nohup python3 /tmp/t/fakevc.py 8447 > fakeesxi.log 2>&1 &); (nohup /tmp/t/rootsim.sh > /dev/null 2>&1 &); (nohup python3 /tmp/t/fakeunifi.py 8445 > /dev/null 2>&1 &)
sleep 1.5
