"""Scheduled tasks on a Windows VM (its page on the Servers tab): change one task's schedule, turn it
on or off, or run it now.

The dashboard's homelabmgr user on the VM isn't an administrator, so it can't change tasks itself.
It leaves the request in C:\\ProgramData\\homelabmgr\\requests and starts the SYSTEM task
'homelabmgr-tasks' (installed by setup, which homelabmgr may only start); that checks the request
(only tasks in the folder set at setup, only their schedule and on/off) and writes its answer back.
The list of tasks itself comes with the VM's status (windows-status.ps1).
"""
import base64, json, re, secrets, subprocess

import collect

MARK = "HLM-JSON:"
FOLDER_RE = re.compile(r"^\\(?:[A-Za-z0-9 _.()-]{1,60}\\){1,3}$")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
function Send($o) { [Console]::Out.WriteLine('HLM-JSON:' + (ConvertTo-Json -InputObject $o -Compress)) }
try {
  $dir = Join-Path $env:ProgramData 'homelabmgr'
  $json = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__REQ__'))
  $id = ($json | ConvertFrom-Json).id
  $res = Join-Path $dir 'task-result.json'
  if (-not (Test-Path (Join-Path $dir 'tasks.ps1'))) { throw "Re-run setup on this VM first (it installs the task helper)" }
  [IO.File]::WriteAllText((Join-Path $dir 'requests\task-request.json'), $json, (New-Object Text.UTF8Encoding $false))
  $ts = New-Object -ComObject Schedule.Service
  $ts.Connect()
  $null = $ts.GetFolder('\').GetTask('homelabmgr-tasks').Run($null)
  $deadline = (Get-Date).AddSeconds(45)
  while ((Get-Date) -lt $deadline) {
    Start-Sleep -Milliseconds 400
    if (Test-Path $res) {
      $got = [IO.File]::ReadAllText($res) | ConvertFrom-Json
      if ($got.id -eq $id) { Send @{ ok = [bool]$got.ok; error = $got.error }; exit 0 }
    }
  }
  Send @{ ok = $false; error = "The VM's task helper didn't answer in time" }
} catch {
  Send @{ ok = $false; error = $_.Exception.Message }
}
"""


def clean_folder(v):
    """A task folder like \\Custom\\ (the backslashes added if left out)."""
    v = str(v or "").strip().strip("\\")
    v = "\\" + v + "\\" if v else "\\Custom\\"
    if not FOLDER_RE.match(v):
        raise ValueError("A task folder is a name like Custom (letters, digits, spaces, - _ . only)")
    return v


def change(host, body):
    """One change, checked here before it goes to the VM (and checked there again)."""
    action = body.get("action")
    if action not in ("enable", "disable", "run", "set"):
        raise ValueError("bad request")
    name = str(body.get("name") or "")
    if not name or len(name) > 200 or re.search(r"[\\/\x00-\x1f]", name):
        raise ValueError("bad task name")
    req = {"id": secrets.token_hex(8), "action": action, "path": str(body.get("path") or ""), "name": name}
    if action == "set":
        time = str(body.get("time") or "")
        if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", time):
            raise ValueError("Pick a time")
        days = [d for d in body.get("days") or [] if d in DAYS]
        try:
            trig = int(body.get("trigger") or 0)
        except (TypeError, ValueError):
            raise ValueError("bad request") from None
        req.update(time=time, days=days, trigger=trig)
    script = SCRIPT.replace("__REQ__", base64.b64encode(json.dumps(req).encode()).decode())
    try:
        p = subprocess.run(collect.ssh_to(host, connect_timeout=8) + [collect.WIN_BOOT],
                           input=collect.win_input(script), capture_output=True, text=True, timeout=75)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{host['host']} didn't answer in time") from None
    for line in reversed(p.stdout.splitlines()):
        if line.startswith(MARK):
            got = json.loads(line[len(MARK):])
            if not got.get("ok"):
                raise RuntimeError(got.get("error") or "the VM refused")
            return got
    err = (p.stderr or p.stdout).strip().splitlines()
    raise RuntimeError(f"couldn't run PowerShell on {host['host']} over SSH" + (f": {err[-1]}" if err else ""))
