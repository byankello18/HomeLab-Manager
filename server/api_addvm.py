"""Adding a VM: its OS, the dashboard's key on it, and the setup scripts."""
import base64, os, subprocess, threading, time

import collect
import store
import wintasks
from api_jobs import ASKPASS, finish, hosts_lock, new_job, run_logged



def public_key():
    """The app's SSH public key, as setup puts it on VMs (labeled homelabmgr, whatever the key file says)."""
    with open(collect.SSH_KEY + ".pub") as f:
        kind, key = f.read().split()[:2]
    return f"{kind} {key} homelabmgr"

def build_setup_script():
    pubkey = public_key()
    parts = {}
    for key, name in (("__UPGRADE__", "homelabmgr-upgrade"), ("__DOCKER__", "homelabmgr-docker"),
                      ("__CONFIG__", "homelabmgr-config"), ("__TEMPLATE__", "setup.sh.in")):
        with open(os.path.join(collect.AGENT_DIR, name)) as f:
            parts[key] = f.read().rstrip("\n")
    return (parts["__TEMPLATE__"].replace("__PUBKEY__", pubkey)
            .replace("__UPGRADE__", parts["__UPGRADE__"])
            .replace("__CONFIG__", parts["__CONFIG__"])
            .replace("__DOCKER__", parts["__DOCKER__"]))

def build_windows_setup():
    pubkey = public_key()
    with open(os.path.join(collect.AGENT_DIR, "windows-wu-check.ps1")) as f:
        wucheck = f.read().rstrip("\n")
    with open(os.path.join(collect.AGENT_DIR, "windows-status.ps1")) as f:
        status = f.read().rstrip("\n")
    with open(os.path.join(collect.AGENT_DIR, "windows-tasks.ps1")) as f:
        tasks = f.read().rstrip("\n")
    folder = wintasks.clean_folder(store.get_settings()["win_task_folder"])
    with open(os.path.join(collect.AGENT_DIR, "windows-setup.ps1.in")) as f:
        return (f.read().replace("__PUBKEY__", pubkey).replace("__WUCHECK__", wucheck)
                .replace("__STATUS__", status).replace("__TASKS__", tasks).replace("__TASKFOLDER__", folder))

def password_ssh(host, port, username, password, remote):
    """(argv, env) for one SSH login with a password typed into the dashboard."""
    cmd = (["ssh"] + collect.ssh_opts(port, 15) +
           ["-o", "BatchMode=no", "-o", "PubkeyAuthentication=no",
            "-o", "PreferredAuthentications=password,keyboard-interactive",
            "-o", "NumberOfPasswordPrompts=1", "-l", username, host, remote])
    env = dict(os.environ, SSH_ASKPASS=ASKPASS, SSH_ASKPASS_REQUIRE="force",
               DISPLAY=os.environ.get("DISPLAY", "none"), HOMELABMGR_SSH_PW=password)
    return cmd, env

def ssh_banner(host, port):
    """The SSH server's greeting, e.g. 'SSH-2.0-OpenSSH_for_Windows_8.1'. Read before any login."""
    import socket
    try:
        with socket.create_connection((host, int(port)), timeout=8) as sock:
            sock.settimeout(8)
            data = b""
            while b"\n" not in data and len(data) < 1024:
                chunk = sock.recv(256)
                if not chunk:
                    break
                data += chunk
        return data.decode("utf-8", "replace").strip()
    except OSError:
        return ""

def detect_os(host, port, username=None, password=None):
    """('windows'|'linux', ssh exit code). Windows OpenSSH announces itself as
    'OpenSSH_for_Windows' in its greeting; 'cmd /c ver' is a second check (and tests the login)."""
    banner = ssh_banner(host, port)
    if username:
        cmd, env = password_ssh(host, port, username, password, "cmd /c ver")
    else:
        cmd, env = collect.ssh_base(host, port, 10) + ["cmd /c ver"], None
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=45, env=env, stdin=subprocess.DEVNULL)
        out, rc = (p.stdout + p.stderr).decode("utf-8", "replace"), p.returncode
    except subprocess.TimeoutExpired:
        out, rc = "", 255
    win = "windows" in banner.lower() or "Microsoft Windows" in out
    detect_os.last_error = next((l.strip() for l in reversed(out.splitlines())
                                 if l.strip() and "Warning: Permanently added" not in l), "") if rc else ""
    return ("windows" if win else "linux"), rc

def forget_host_key(host, port):
    # a rebuilt VM with the same name has a new host key; trust the new one
    if not os.path.exists(collect.KNOWN_HOSTS):
        return
    for name in (host, f"[{host}]:{port}"):
        try:
            subprocess.run(["ssh-keygen", "-R", name, "-f", collect.KNOWN_HOSTS],
                           capture_output=True, stdin=subprocess.DEVNULL, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            pass

def start_add_host(host, port, username, password, sudo_password, skip_setup,
                   name="", existing=None, os_hint=None):
    """Add a VM (existing=None) or re-run setup on one already on the dashboard."""
    job = new_job(host, "setup", resetup=bool(existing))
    address = (existing or {}).get("address")

    def work():
        rc = 0
        with open(job["_log"], "w", buffering=1) as log:
            log.write(f"### {'Re-running setup on' if existing else 'Adding'} {host} — "
                      f"{time.strftime('%Y-%m-%d %H:%M:%S')}" + (f" — by {job['by']}" if job.get("by") else "") + "\n")
            forget_host_key(address or host, port)
            target = address or host
            kind = (existing or {}).get("os") or "linux"
            hint = os_hint or (existing or {}).get("os")
            if not skip_setup:
                log.write(f"==> Logging in as {username} with your password\n")
                detected, rc = detect_os(target, port, username, password)
                kind = hint or detected
                if hint == "linux" and detected == "windows":
                    log.write("==> You picked Linux, but this VM's SSH server is Windows OpenSSH; setting it up as Windows\n")
                    kind = "windows"
                if rc == 255:
                    if getattr(detect_os, "last_error", ""):
                        log.write(f"ssh said: {detect_os.last_error}\n")
                    log.write("\n!! Couldn't log in to the VM. Check the hostname, username and password, "
                              "and that the VM allows password SSH logins. For a Windows VM, check that "
                              "OpenSSH Server is turned on (the commands are in Add VM when you pick Windows).\n")
                else:
                    rc = 0
                    log.write("==> It's a Windows VM\n" if kind == "windows" else "==> It's a Linux VM\n")
                if rc == 0 and kind == "windows":
                    cmd, env = password_ssh(target, port, username, password, collect.WIN_BOOT)
                    rc = run_logged(cmd, log, input_text=collect.win_input(build_windows_setup()), env=env, timeout=600)
                    if rc != 0:
                        log.write("\n!! Setup failed on the Windows VM (see the messages above"
                                  + ("" if rc > 0 else "; it stopped responding") + ").\n")
                    else:
                        log.write("\n==> Waiting for OpenSSH Server to restart on the VM\n")
                        time.sleep(20)
                elif rc == 0:
                    b64 = base64.b64encode(build_setup_script().encode()).decode()
                    remote = ('f=$(mktemp) && echo ' + b64 + ' | base64 -d > "$f" && '
                              'sudo -S -p "" bash "$f"; rc=$?; rm -f "$f"; exit $rc')
                    cmd, env = password_ssh(target, port, username, password, remote)
                    rc = run_logged(cmd, log, input_text=(sudo_password or password) + "\n",
                                    env=env, timeout=600)
                    if rc == 255:
                        log.write("\n!! Couldn't log in to the VM. Check the hostname, username and password, "
                                  "and that the VM allows password SSH logins. If it only allows keys, run the "
                                  "setup script by hand (see the Add VM dialog) and add it with 'Already set up'.\n")
                    elif rc != 0:
                        log.write("\n!! Logged in fine, but setup failed on the VM (see the messages above). "
                                  "If it mentions a sudo password, check the sudo password field.\n")
            elif not existing:
                kind = hint or detect_os(target, port)[0]
            entry = dict(existing or {"host": host, "port": port, "added": int(time.time())})
            if name is not None and not existing:
                entry["name"] = name
            if kind == "windows":
                entry["os"] = "windows"
            if rc == 0:
                log.write(f"\n==> Testing key login as {collect.REMOTE_USER} and reading the VM's status\n")
                cache = collect.registry.Cache()
                res = collect.check_host(entry, cache)
                cache.save()
                # setup itself worked, so keep the VM on the dashboard even if this first check
                # fails; its page then shows the error with Recheck and Re-run setup
                with hosts_lock:
                    hosts = collect.load_hosts()
                    if existing:
                        hosts = [entry if x["host"] == host else x for x in hosts]
                    else:
                        hosts = [x for x in hosts if x["host"] != host] + [entry]
                    collect.save_hosts(hosts)
                collect._write_status([res], full=False)
                if res.get("ok"):
                    log.write(f"OK: {res.get('os', '')}, {res.get('total', 0)} pending update(s)"
                              + (", Docker found" if (res.get("docker") or {}).get("installed") else "")
                              + (". Setup is up to date.\n" if existing else f". {host} is on the dashboard.\n"))
                else:
                    rc = 3
                    log.write(f"!! {res.get('error')}\n")
                    log.write(f"\nSetup finished, so {host} is on the dashboard showing this error. "
                              "Once it's fixed, click Recheck on its page.\n")
            log.write(f"\n### Finished with exit code {rc}\n")
        finish(job, rc)

    threading.Thread(target=work, daemon=True).start()
    return job
