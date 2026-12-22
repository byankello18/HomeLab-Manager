# HomeLab Manager: changes to scheduled tasks. Runs as SYSTEM from the on-demand task
# 'homelabmgr-tasks', which the dashboard's homelabmgr user may only start. It reads the one request
# the dashboard left in requests\task-request.json, and only ever touches tasks in the folder set at
# setup (task-folder.txt): a daily or weekly time and its days, on/off, or Run now. What a task runs,
# and who it runs as, are never changed.
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:ProgramData 'homelabmgr'
$res = Join-Path $dir 'task-result.json'
function Done($o) {
    $tmp = "$res.tmp"
    [IO.File]::WriteAllText($tmp, ($o | ConvertTo-Json -Compress), (New-Object Text.UTF8Encoding $false))
    Move-Item -LiteralPath $tmp -Destination $res -Force
    exit 0
}
$id = $null
try {
    $reqFile = Join-Path $dir 'requests\task-request.json'
    $req = [IO.File]::ReadAllText($reqFile) | ConvertFrom-Json
    Remove-Item -LiteralPath $reqFile -Force -ErrorAction SilentlyContinue
    $id = [string]$req.id
    if ($id -notmatch '^[a-f0-9]{8,32}$') { $id = $null; throw 'bad request' }
    $folder = ([IO.File]::ReadAllText((Join-Path $dir 'task-folder.txt'))).Trim()
    if ([string]$req.path -ne $folder) { throw "Only tasks in $folder can be changed from the dashboard" }
    $name = [string]$req.name
    if (-not $name -or $name -match '[\\/]' -or $name.Length -gt 200) { throw 'bad task name' }
    $t = Get-ScheduledTask -TaskPath $folder -TaskName $name -ErrorAction SilentlyContinue
    if (-not $t) { throw "There's no task '$name' in $folder any more" }
    switch ([string]$req.action) {
        'enable'  { Enable-ScheduledTask -InputObject $t | Out-Null }
        'disable' { Disable-ScheduledTask -InputObject $t | Out-Null }
        'run'     { Start-ScheduledTask -InputObject $t }
        'set' {
            $time = [string]$req.time
            if ($time -notmatch '^([01]\d|2[0-3]):[0-5]\d$') { throw 'bad time' }
            $at = [datetime]::ParseExact($time, 'HH:mm', [Globalization.CultureInfo]::InvariantCulture)
            $map = @{ Sun = 'Sunday'; Mon = 'Monday'; Tue = 'Tuesday'; Wed = 'Wednesday'; Thu = 'Thursday'; Fri = 'Friday'; Sat = 'Saturday' }
            $days = @($req.days | ForEach-Object { [string]$_ } | Where-Object { $_ })
            if (@($days | Where-Object { -not $map.ContainsKey($_) }).Count) { throw 'bad days' }
            $trig = @($t.Triggers)
            $i = [int]$req.trigger
            if ($i -lt 0 -or $i -ge $trig.Count) { throw 'Its schedule changed on the VM: recheck it and try again' }
            $old = $trig[$i]
            if ([string]$old.CimClass.CimClassName -notmatch 'Daily|Weekly' -or [string]$old.Repetition.Interval) {
                throw 'That schedule is more than a daily or weekly time: change it in Task Scheduler'
            }
            if ([string]$t.Principal.LogonType -eq 'Password') {
                throw "It runs as $($t.Principal.UserId) with a saved password, which Windows asks for again to change it: change it in Task Scheduler"
            }
            $new = if ($days.Count -eq 0 -or $days.Count -eq 7) { New-ScheduledTaskTrigger -Daily -At $at }
                   else { New-ScheduledTaskTrigger -Weekly -DaysOfWeek @($days | ForEach-Object { $map[$_] }) -At $at }
            $new.Enabled = $old.Enabled
            $trig[$i] = $new
            Set-ScheduledTask -TaskPath $folder -TaskName $name -Trigger $trig | Out-Null
        }
        default { throw 'bad request' }
    }
    Done @{ id = $id; ok = $true }
} catch {
    Done @{ id = $id; ok = $false; error = $_.Exception.Message }
}
