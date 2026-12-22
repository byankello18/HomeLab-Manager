"""Jobs on VMs (updates, Docker, reboots) and checking VMs again, including after the Power button."""
import os, re, subprocess, threading, time, uuid

import collect
import monitor
import store
import vmpower
from api_info import _tail, request_ctx


JOB_DIR = os.environ.get("HOMELABMGR_JOBS", os.path.join(collect.STATE_DIR, "jobs"))
ASKPASS = os.path.join(collect.HERE, "askpass.sh")
APT_ACTIONS = {"upgrade", "upgrade-reboot", "refresh", "reboot"}
DOCKER_ACTIONS = {"update", "restart"}
CONTAINER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
JOB_TIMEOUT = 3600
REBOOT_FIRST_CHECK = int(os.environ.get("HOMELABMGR_REBOOT_FIRST_CHECK", "25"))  # seconds before first "is it back?" check
REBOOT_GIVE_UP = 600         # stop waiting for a rebooted VM after this
KEEP_JOBS = 300
JOB_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")
os.makedirs(JOB_DIR, exist_ok=True)
jobs = {}
lock = threading.Lock()          # guards jobs
hosts_lock = threading.Lock()    # guards hosts.json
collect_all_running = threading.Event()

class Conflict(Exception):
    pass

def public(job):
    j = {k: v for k, v in job.items() if not k.startswith("_")}
    if j.get("phase") == "running":
        j["last_line"] = last_line(job)
    return j

def _log_tail(job, nbytes=16384):
    return _tail(job["_log"], nbytes)

def _clean_lines(text):
    out = []
    for raw in text.splitlines():
        line = raw.split("\r")[-1].strip()        # apt progress uses \r
        if line and not line.startswith("###"):
            out.append(line)
    return out

def last_line(job):
    """Latest meaningful output line, for the progress strip."""
    lines = _clean_lines(_log_tail(job))
    if not lines:
        return "Starting…"
    line = lines[-1]
    if line.startswith("==> "):
        line = line[4:]
    elif line.startswith("$ "):
        line = line[2:]
    return line[:160]
APT_COUNTS = re.compile(r"(\d+) upgraded, (\d+) newly installed, (\d+) to remove")

def summarize(job, rc, text):
    """One-line result for the card, e.g. 'Updated 12 packages'."""
    a, lines = job["action"], _clean_lines(text)
    if rc != 0:
        bad = [l for l in lines if l.startswith(("!!", "E:", "ERROR", "sudo:", "ssh:")) or "Permission denied" in l]
        msg = (bad or lines or ["failed"])[-1].lstrip("! ").strip()
        return msg[:200]
    if a in ("upgrade", "upgrade-reboot"):
        counts = APT_COUNTS.findall(text)
        if counts:
            up, new, _ = map(int, counts[0])
            removed = sum(int(c[2]) for c in counts[1:])
            n = up + new
            msg = f"Updated {n} package{'s' if n != 1 else ''}" if n else "Nothing to install yet"
            if removed:
                msg += f", removed {removed} unused"
            held = 0
            m = re.search(r"deferred due to phasing:\n((?:[ \t]+\S.*\n)+)", text)
            if m:
                held = len(m.group(1).split())
                msg += f" · {held} held back by Ubuntu's phased rollout"
            elif not n:
                msg = "Already up to date"
            return msg
        return "Packages updated"
    if a == "refresh":
        return "Package lists refreshed"
    if a == "reboot":
        return "Rebooted"
    if a == "docker-update":
        cs = job.get("containers") or []
        return "Updated " + (cs[0] if len(cs) == 1 else f"{len(cs)} containers")
    if a == "docker-restart":
        cs = job.get("containers") or []
        return "Restarted " + (cs[0] if len(cs) == 1 else f"{len(cs)} containers")
    if a == "setup":
        return "Setup re-run" if job.get("resetup") else "Added to the dashboard"
    if a == "autoupdate":
        return "Scheduled updates turned on" if job.get("autoupdate_on") else "Scheduled updates turned off"
    if a == "apply-defaults":
        words = {"timezone": "Timezone", "ntp": "NTP", "dns": "DNS"}
        fixed = [words[x] for x in job.get("settings_fixed") or [] if x in words]
        return (" and ".join(fixed) + " set to your default" + ("s" if len(fixed) > 1 else "")) if fixed \
            else "Default settings applied"
    return "Done"

def busy_hosts():
    with lock:
        return [j["host"] for j in jobs.values() if j.get("phase") in ("running", "waiting")]

def new_job(host, action, **extra):
    extra.setdefault("by", getattr(request_ctx, "user", None))
    with lock:
        if any(j["host"] == host and j.get("phase") in ("running", "waiting") for j in jobs.values()):
            raise Conflict(f"A job is already running on {host}")
        jid = time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
        job = {"id": jid, "host": host, "action": action, "status": "running", "phase": "running",
               "started": int(time.time()), "finished": None, "exit_code": None,
               "_log": os.path.join(JOB_DIR, jid + ".log"), **extra}
        jobs[jid] = job
        for old in sorted(jobs.values(), key=lambda j: j["started"])[:-KEEP_JOBS]:
            if old.get("phase") == "done":
                jobs.pop(old["id"], None)
    return job

def finish(job, rc, waiting=False):
    """Record the result. waiting=True: the command worked but the VM is rebooting."""
    with open(job["_log"], encoding="utf-8", errors="replace") as f:
        text = f.read()
    with lock:
        job.update(status="ok" if rc == 0 else "failed", exit_code=rc, finished=int(time.time()),
                   summary=summarize(job, rc, text), phase="waiting" if waiting else "done")

def wait_for_reboot(job, host):
    """Poll the rebooted VM until it answers with a fresh uptime (or we give up)."""
    time.sleep(REBOOT_FIRST_CHECK)
    deadline = time.time() + REBOOT_GIVE_UP
    while time.time() < deadline:
        try:
            res = collect.collect([host])
        except Exception:
            res = []
        r = res[0] if res else {}
        if r.get("ok") and r.get("uptime", 10 ** 9) < time.time() - job["finished"] + 30:
            with lock:
                job.update(phase="done", back=True, back_at=int(time.time()),
                           summary=f"Back online after {int(time.time() - job['finished'])}s")
            monitor.wake()
            return
        time.sleep(10)
    with lock:
        job.update(phase="done", back=False, status="failed",
                   summary=f"Didn't come back within {REBOOT_GIVE_UP // 60} minutes")

def run_logged(cmd, log, input_text=None, env=None, timeout=JOB_TIMEOUT):
    try:
        p = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, timeout=timeout, env=env,
                           input=input_text, text=True,
                           stdin=None if input_text is not None else subprocess.DEVNULL)
        return p.returncode
    except subprocess.TimeoutExpired:
        log.write(f"\n### Timed out after {timeout}s\n")
        return -1
    except Exception as e:  # noqa
        log.write(f"\n### Failed to start: {e}\n")
        return -2

def recheck(host, force=False, delay=0):
    if delay:
        time.sleep(delay)
    try:
        collect.collect([host], force=force)
    except Exception:
        pass
    monitor.wake()                  # alerts: look again now, not on the next round

def _after_power(vid, action, pending):
    """After a Power button: show the new state. vCenter's part now, and again once a guest shutdown or
    restart has really happened (or vCenter has finished a slow task); the VM's own card once it's off,
    or once it answers again after starting."""
    def refresh():
        try:
            collect.collect_vsphere()
        except Exception:
            pass
    refresh()
    if action in ("shutdown", "restart"):
        # vCenter only passes these on to the OS: watch until it's off (or back), then show it
        vmpower.watch(vid, action)
        refresh()                   # done, or gave up after 15 minutes: either way show it as it is now
    elif pending:                   # a task vCenter was still working on
        for wait in (20, 60):
            time.sleep(wait)
            refresh()
    # the VM's own card: at once when it's off (so it shows as off, not with its last readings);
    # when it starts again, checked again and again until it answers (SSH comes up a while after power on)
    data = collect._read_status()
    host = next((h for h, m in monitor.vs_links(data.get("hosts", []), data.get("vsphere")).items()
                 if m and m.get("id") == vid), None)
    if host and action in ("shutdown", "off"):
        recheck(host, True)
    elif host:
        for wait in BOOT_CHECKS:
            time.sleep(wait)
            recheck(host, True)
            if next((h for h in collect._read_status().get("hosts", []) if h.get("host") == host), {}).get("ok"):
                break
        refresh()                   # and vCenter's view of it (IP, VMware Tools) now that it's up
    monitor.wake()
BOOT_CHECKS = (20, 20, 20, 30, 30, 60, 60, 120, 120)     # seconds between checks of a VM that's starting (~8 min)

def apply_steps(only=None, settings=None):
    """Remote steps that put a VM on the defaults. only: limit to these ('timezone', 'ntp', 'dns')."""
    s = settings or store.get_settings()
    want = lambda k: only is None or k in only
    cfg = ["sudo", "-n", collect.helper("config")]
    steps = []
    if s["timezone"] and want("timezone"):
        steps.append((cfg + ["timezone"], s["timezone"] + "\n"))
    if s["ntp_servers"] and want("ntp"):
        steps.append((cfg + ["ntp"], " ".join(s["ntp_servers"]) + "\n"))
    if store.dns_list(s) and want("dns"):
        steps.append((cfg + ["dns"], " ".join(store.dns_list(s)) + "\n"))
    return steps

def run_steps(h, steps, log):
    rc = 0
    for argv, stdin in steps:
        rc = run_logged(collect.ssh_to(h, 10) + argv,
                        log, input_text=stdin)
        if rc != 0:
            break
    return rc

def start_remote_job(host, action, remote_argv, label, force_registry=False, input_text=None,
                     steps=None, **extra):
    h = collect.get_host(host)
    job = new_job(host, action, **extra)
    steps = steps or [(remote_argv, input_text)]

    def work():
        with open(job["_log"], "w", buffering=1) as log:
            log.write(f"### {label} on {host} — {time.strftime('%Y-%m-%d %H:%M:%S')}"
                      + (f" — by {job['by']}" if job.get("by") else "") + "\n")
            rc = run_steps(h, steps, log)
            log.write(f"\n### Finished with exit code {rc}\n")
        rebooting = rc == 0 and "==> Rebooting in" in _log_tail(job, 4096)
        if not rebooting:           # recheck it first, so the job is done only once its card is up to date
            recheck(host, force=force_registry)
        finish(job, rc, waiting=rebooting)
        if rebooting:
            wait_for_reboot(job, host)

    threading.Thread(target=work, daemon=True).start()
    return job

def run_collect_all():
    try:
        collect.collect(None)
    finally:
        collect_all_running.clear()
        monitor.wake()
