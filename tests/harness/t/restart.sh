cd /tmp/t
pkill -f fakebmc.py; pkill -f fakesmtp.py; pkill -f fakenut.py; pkill -f faketn.py; pkill -f fakeveeam.py; pkill -f fakepush.py; pkill -f fakeplex.py; pkill -f fakepve.py
(nohup python3 fakenut.py 3493 > fakenut.log 2>&1 &)
(nohup python3 faketn.py 8446 main-nas > /dev/null 2>&1 &)       # the two TrueNAS servers in truenas.json
(nohup python3 faketn.py 8444 backup-nas > /dev/null 2>&1 &)
(nohup python3 fakebmc.py 8461 supermicro > /dev/null 2>&1 &)   # BMCs: an X10 and an iDRAC
(nohup python3 fakebmc.py 8462 dell > /dev/null 2>&1 &)
(nohup python3 fakepve.py 8006 cluster > /dev/null 2>&1 &)   # Proxmox: a three-node cluster and a standalone node
(nohup python3 fakepve.py 8007 solo > /dev/null 2>&1 &)
(nohup python3 fakepve.py 8006 cluster 127.0.0.2 > /dev/null 2>&1 &)   # the same cluster through its second node, pve-b
(nohup python3 fakesmtp.py 2525 > /dev/null 2>&1 &)   # a mail server: mailer / app-password
(nohup python3 fakeplex.py 32400 > /dev/null 2>&1 &)   # a Plex server: token plex-test-token
source up.sh >/dev/null 2>&1
sleep 1
(nohup python3 fakepush.py > fakepush.log 2>&1 &)
