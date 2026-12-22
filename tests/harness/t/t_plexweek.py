# simulate a week of Plex playback through plex._record and check what week() and the email make of it
import os, sys, tempfile, time, json
d = tempfile.mkdtemp(); os.environ["HOMELABMGR_STATE"] = d
sys.path.insert(0, "/home/claude/updash2/server")
import collect; collect.STATE_DIR = d
import plex
plex.CONF_FILE = os.path.join(d, "plex.json"); plex.PLAYS_FILE = os.path.join(d, "plex-plays.json")
json.dump({"url": "http://127.0.0.1:32400", "token": "x"}, open(plex.CONF_FILE, "w"))
T0 = time.time() - 7 * 86400 + 3600
def s(sid, key, user, name, kind="movie", dec="direct play", state="playing", device="Living Room TV", reason="", local=True):
    return {"id": sid, "key": key, "user": user, "name": name, "sub": "", "kind": kind, "device": device, "state": state,
            "decision": dec, "reason": reason, "res": "1080p", "local": local}
def play(t, secs, sessions_fn, step=30):
    for k in range(0, secs + 1, step):
        plex._record(sessions_fn(k), now=t + k)
    plex._record([], now=t + secs + step)
# day 1: Alex watches a movie (2 h) while Sam watches 2 episodes transcoded on a phone, remotely
play(T0, 7200, lambda k: [s("1", "101", "Alex", "The Long Voyage")] + ([s("2", "202", "Sam", "Harbor Lights", "episode", "transcode", device="Sam's iPhone", reason="HEVC → H264", local=False)] if k < 2640 else
                                                                         [s("3", "203", "Sam", "Harbor Lights", "episode", "transcode", device="Sam's iPhone", reason="HEVC → H264", local=False)] if k < 5280 else []))
# day 2: Alex: 45 min of music, paused for 30 min in the middle (paused time doesn't count)
play(T0 + 86400, 4500, lambda k: [s("4", "303", "Alex", "Northern Road", "track", state="paused" if 1350 <= k < 3150 else "playing", device="Kitchen Speaker")])
# day 3: a 40-second play (too short to count), then the dashboard restarts mid-movie: one play, not two
play(T0 + 2 * 86400, 40, lambda k: [s("5", "104", "Sam", "Short Clip")])
plex._open.clear()                       # (a restart: what was being recorded in memory is gone)
play(T0 + 3 * 86400, 1800, lambda k: [s("6", "105", "Jordan", "Quiet Harbor", dec="direct stream", device="Bedroom TV")])
plex._open.clear(); plex._plays = None   # restart: read back from the file
play(T0 + 3 * 86400 + 1830, 1800, lambda k: [s("6", "105", "Jordan", "Quiet Harbor", dec="direct stream", device="Bedroom TV")])
w = plex.week(time.time() - 7 * 86400, time.time())
print(json.dumps({k: v for k, v in w.items()}, indent=None, default=str)[:1500])
ok = (w["plays"] == 5 and w["transcode"] == 2 and w["direct_stream"] == 1 and w["remote"] == 2 and w["peak"] == 2
      and abs(w["secs"] - (7200 + 2640 + 2640 + 2700 + 3600)) <= 200
      and [u["name"] for u in w["users"]] == ["Alex", "Sam", "Jordan"] and w["transcodes"][0]["n"] == 2)
print("PASS" if ok else "FAIL")
import weekly, mailer
sm = {"start": int(time.time() - 7 * 86400), "end": int(time.time()), "numbers": {"updates": 12, "updates_vms": 4}, "disks": [], "nas": [], "plex": w,
      "happened": [], "changed": [], "coming": []}
for mode in ("light", "dark"):
    subj, doc, text = mailer.render(sm, mode, "default", "HomeLab Manager")
    open(f"/tmp/plexmail-{mode}.html", "w").write(doc)
print(text)
