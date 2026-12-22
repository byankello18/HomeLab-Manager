# HomeLab Manager: Windows status collector. Runs as SYSTEM from the scheduled task
# 'homelabmgr-status' (every 5 minutes, and on demand when the dashboard rechecks) and writes
# one JSON object shaped like the Linux probe's to C:\ProgramData\homelabmgr\status.json.
# SYSTEM because Windows doesn't let a standard user that logged in over SSH query WMI.
# Read-only; changes nothing.
$ErrorActionPreference = 'SilentlyContinue'
$now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
$dir = Join-Path $env:ProgramData 'homelabmgr'

$os  = Get-CimInstance Win32_OperatingSystem
$cs  = Get-CimInstance Win32_ComputerSystem
$cpu = @(Get-CimInstance Win32_Processor)
$cpus = [int](($cpu | Measure-Object NumberOfLogicalProcessors -Sum).Sum)
if ($cpus -lt 1) { $cpus = 1 }
$loadPct = [double](($cpu | Measure-Object LoadPercentage -Average).Average)

$disks = @(Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Where-Object { $_.Size -gt 0 } | ForEach-Object {
    $used = [int64]$_.Size - [int64]$_.FreeSpace
    [ordered]@{ mount = $_.DeviceID; fstype = $_.FileSystem; size = [int64]$_.Size; used = $used
                avail = [int64]$_.FreeSpace; pct = [math]::Round(100.0 * $used / $_.Size, 1) }
})

$nics = @(Get-CimInstance Win32_NetworkAdapterConfiguration -Filter 'IPEnabled=True')
$main = $nics | Where-Object { $_.DefaultIPGateway } | Select-Object -First 1
$ips = @($nics | ForEach-Object { $_.IPAddress } | Where-Object { $_ -match '^\d+\.\d+\.\d+\.\d+$' -and $_ -notlike '169.254.*' })

# Time: timezone, where Windows Time gets its time from
$w32 = Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\W32Time\Parameters'
$type = [string]$w32.Type
$ntpServers = @(([string]$w32.NtpServer -split '\s+') | Where-Object { $_ } | ForEach-Object { ($_ -split ',')[0] })
$ntpSource = switch ($type) { 'NT5DS' { 'domain' } 'NoSync' { 'none' } 'AllSync' { 'configured' } default { 'configured' } }
$cur = (& w32tm /query /source 2>$null | Out-String).Trim()
if ($cur -match 'denied|error|0x8') { $cur = $null }
$synced = $null
$st = (& w32tm /query /status 2>$null | Out-String)
if ($st -match 'Last Successful Sync Time:\s*(.+)') { $synced = ($Matches[1] -notmatch 'unspecified') }

# Reboot pending (readable without admin rights)
$reboot = (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired') -or
          (Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending')

# Windows Update results, written by the SYSTEM scheduled task
$wu = $null
$wuFile = Join-Path $dir 'wu-status.json'
if (Test-Path $wuFile) { $wu = Get-Content $wuFile -Raw | ConvertFrom-Json }
$pk = @()
if ($wu -and $wu.updates) {
    $pk = @($wu.updates | ForEach-Object {
        [ordered]@{ name = $_.title; new = $_.kb; old = ''; security = [bool]$_.security
                    critical = [bool]$_.critical; severity = $_.severity }
    })
}

$agentVersion = 0
$av = Join-Path $dir 'agent-version.txt'
if (Test-Path $av) { $agentVersion = [int](Get-Content $av -Raw).Trim() }

# Veeam Backup & Replication on this machine: everything the dashboard shows about it comes from
# Veeam's own PowerShell module (jobs, their runs and each VM's result in them, restore points, the
# configuration backup). Loading the module takes a while, so a helper runs in its own process every
# 5 minutes and leaves veeam.json; this sends the latest one. Nothing at all when Veeam isn't here.
$veeamPs = $null
if ((Test-Path 'HKLM:\SOFTWARE\Veeam\Veeam Backup and Replication') -or (Get-WinEvent -ListLog 'Veeam Backup' -ErrorAction SilentlyContinue)) {
    $vbFile = Join-Path $dir 'veeam.json'
    $vbRun = Join-Path $dir 'veeam.running'
    $stale = -not (Test-Path $vbFile) -or ((Get-Date) - (Get-Item $vbFile).LastWriteTime).TotalMinutes -ge 4
    $busy = (Test-Path $vbRun) -and ((Get-Date) - (Get-Item $vbRun).LastWriteTime).TotalMinutes -lt 10
    if ($stale -and -not $busy) {
        $ps = (Get-Command pwsh -ErrorAction SilentlyContinue).Source
        if (-not $ps) { $ps = Join-Path $env:ProgramFiles 'PowerShell\7\pwsh.exe' }
        if (-not (Test-Path $ps)) { $ps = 'powershell.exe' }        # Veeam 12's module also loads in Windows PowerShell
        $child = {      # a script block, not a here-string: setup embeds this file in one
            $ErrorActionPreference = 'Stop'
            $dir = Join-Path $env:ProgramData 'homelabmgr'
            $now = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
            function Unix($d) { if ($d -and ([datetime]$d).Year -gt 2000) { [int64]([DateTimeOffset][datetime]$d).ToUnixTimeSeconds() } else { $null } }
            try {
                Import-Module Veeam.Backup.PowerShell -WarningAction SilentlyContinue -DisableNameChecking
                $all = @(Get-VBRJob -WarningAction SilentlyContinue)
                $jobs = @($all | ForEach-Object {
                    $j = $_; $next = $null; $objs = @(); $sched = $null
                    try { $o = Get-VBRJobScheduleOptions -Job $j; if ($o.NextRun) { $next = Unix $o.NextRun } } catch {}
                    try {      # when it runs: daily (every day, weekdays or chosen days), monthly, every N hours, continuously or after another job
                        if ($o.OptionsDaily.Enabled) {
                            $sched = [ordered]@{ kind = 'daily'; days = [string]$o.OptionsDaily.Kind; time = ([datetime]$o.OptionsDaily.TimeLocal).ToString('HH:mm')
                                                 on = @($o.OptionsDaily.DaysSrv | ForEach-Object { ([string]$_).Substring(0, 3) }) }
                        } elseif ($o.OptionsMonthly.Enabled) {
                            $m = $o.OptionsMonthly
                            $sched = [ordered]@{ kind = 'monthly'; time = ([datetime]$m.TimeLocal).ToString('HH:mm'); week = [string]$m.DayNumberInMonth
                                                 day = [string]$m.DayOfWeek; date = [int]$m.DayOfMonth.Day }
                        } elseif ($o.OptionsPeriodically.Enabled) {
                            $sched = [ordered]@{ kind = 'periodic'; every = [int]$o.OptionsPeriodically.FullPeriod; unit = [string]$o.OptionsPeriodically.Kind }
                        } elseif ($o.OptionsContinuous.Enabled) {
                            $sched = [ordered]@{ kind = 'continuous' }
                        } elseif ($o.OptionsScheduleAfterJob.IsEnabled) {
                            $prev = $all | Where-Object { [string]$_.Id -eq [string]$j.PreviousJobIdInScheduleChain } | Select-Object -First 1
                            $sched = [ordered]@{ kind = 'after'; job = [string]$prev.Name }
                        }
                    } catch {}
                    try {      # what the job names: VMs, or containers like tags and folders
                        $objs = @(Get-VBRJobObject -Job $j | Where-Object { -not $_.IsExcluded } | ForEach-Object {
                            $ty = [string]$_.TypeDisplayName
                            if (-not $ty) { $ty = [string]$_.Object.ViType }
                            if (-not $ty) { $ty = [string]$_.Object.Type }
                            [ordered]@{ name = [string]$_.Name; type = $ty } })
                    } catch {}
                    [ordered]@{ name = [string]$j.Name; id = [string]$j.Id; type = [string]$j.JobType
                                scheduled = [bool]$j.IsScheduleEnabled; next = $next; sched = $sched; objects = $objs }
                })
                # runs in the last 30 days, with each VM's result in them. A finished run's VMs don't
                # change, so they're kept in veeam-tasks.json and only new or running ones are asked for.
                $cacheFile = Join-Path $dir 'veeam-tasks.json'
                $cache = @{}
                if (Test-Path $cacheFile) { try { (Get-Content $cacheFile -Raw | ConvertFrom-Json).PSObject.Properties | ForEach-Object { $cache[$_.Name] = @($_.Value) } } catch {} }
                $keep = @{}
                $since = (Get-Date).AddDays(-30)
                $sessions = @(Get-VBRBackupSession -WarningAction SilentlyContinue | Where-Object { $_.CreationTime -gt $since } | Sort-Object CreationTime | Select-Object -Last 300 | ForEach-Object {
                    $s = $_; $id = [string]$s.Id; $state = [string]$s.State; $res = [string]$s.Result
                    $tasks = $null
                    if ($state -eq 'Stopped' -and $cache.ContainsKey($id)) { $tasks = $cache[$id] }
                    else {
                        try { $tasks = @(Get-VBRTaskSession -Session $s | ForEach-Object { [ordered]@{ vm = [string]$_.Name; status = [string]$_.Status; reason = [string]$_.Info.Reason } }) } catch { $tasks = @() }
                    }
                    if ($state -eq 'Stopped') { $keep[$id] = $tasks }
                    $detail = ''
                    if ($res -ne 'Success') {
                        try { $detail = [string]$s.Info.Reason } catch {}
                        if (-not $detail) { try { $detail = [string](@($s.Logger.GetLog().UpdatedRecords | Where-Object { [string]$_.Status -match 'Fail|Warn' }) | Select-Object -Last 1).Title } catch {} }
                    }
                    $by = ''; try { $by = [string]$s.Info.Initiator.Name } catch {}
                    [ordered]@{ id = $id; job = [string]$s.JobName; job_id = [string]$s.JobId; start = Unix $s.CreationTime; end = Unix $s.EndTime
                                result = $res; state = $state; by = $by; detail = $detail; tasks = @($tasks) }
                })
                try { [IO.File]::WriteAllText($cacheFile, ($keep | ConvertTo-Json -Depth 5 -Compress), (New-Object Text.UTF8Encoding $false)) } catch {}
                # restore points per VM, the space their files take (each VM has its own files) and the
                # newest one; only the current jobs' backups, not imported ones
                $pts = [ordered]@{}
                try {
                    Get-VBRBackup -WarningAction SilentlyContinue | Where-Object { $_.JobId -in $all.Id } | ForEach-Object {
                        $b = $_; $jn = [string](($all | Where-Object { $_.Id -eq $b.JobId } | Select-Object -First 1).Name)
                        Get-VBRRestorePoint -Backup $b -WarningAction SilentlyContinue | ForEach-Object {
                            $k = $jn + '|' + $_.Name
                            if (-not $pts.Contains($k)) { $pts[$k] = @{ job = $jn; job_id = [string]$b.JobId; vm = [string]$_.Name; n = 0; size = [int64]0; last = $null; seen = @{} } }
                            $p = $pts[$k]; $p['n'] = $p['n'] + 1
                            $t = Unix $_.CreationTime
                            if ($t -and (-not $p['last'] -or $t -gt $p['last'])) { $p['last'] = $t }
                            try {
                                $st = $_.GetStorage()
                                if (-not $p['seen'].ContainsKey([string]$st.Id)) { $p['seen'][[string]$st.Id] = 1; $p['size'] = $p['size'] + [int64]$st.Stats.BackupSize }
                            } catch {}
                        }
                    }
                } catch {}
                $points = @($pts.Values | ForEach-Object { [ordered]@{ job = $_['job']; job_id = $_['job_id']; vm = $_['vm']; n = $_['n']; size = $_['size']; last = $_['last'] } })
                $config = $null
                try { $cj = Get-VBRConfigurationBackupJob; $config = [ordered]@{ result = [string]$cj.LastResult; state = [string]$cj.LastState } } catch {}
                $ver = ''
                try { $ver = [string](Get-VBRBackupServerInfo).Build } catch {}
                if (-not $ver) {
                    try {
                        $core = (Get-ItemProperty 'HKLM:\SOFTWARE\Veeam\Veeam Backup and Replication').CorePath
                        $ver = (Get-Item (Join-Path $core 'Veeam.Backup.Service.exe')).VersionInfo.ProductVersion
                    } catch {}
                }
                $res = [ordered]@{ t = $now; ok = $true; version = $ver; jobs = $jobs; sessions = $sessions; points = $points; config = $config }
            } catch {
                $res = [ordered]@{ t = $now; ok = $false; error = [string]$_.Exception.Message }
            }
            $tmp = Join-Path $dir 'veeam.json.tmp'
            [IO.File]::WriteAllText($tmp, ($res | ConvertTo-Json -Depth 6 -Compress), (New-Object Text.UTF8Encoding $false))
            $dest = Join-Path $dir 'veeam.json'
            try { if (Test-Path -LiteralPath $dest) { [IO.File]::Replace($tmp, $dest, $null) } else { [IO.File]::Move($tmp, $dest) } }
            catch { Move-Item -LiteralPath $tmp -Destination $dest -Force }
            Remove-Item -LiteralPath (Join-Path $dir 'veeam.running') -Force
        }
        Set-Content -LiteralPath $vbRun -Value ([DateTimeOffset]::UtcNow.ToUnixTimeSeconds())
        $enc = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($child.ToString()))
        Start-Process -FilePath $ps -ArgumentList '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', $enc -WindowStyle Hidden
    }
    $veeamPs = [ordered]@{ pending = $true }
    if (Test-Path $vbFile) { try { $veeamPs = Get-Content $vbFile -Raw | ConvertFrom-Json } catch {} }
    Remove-Item -LiteralPath (Join-Path $dir 'veeam-jobs.json'), (Join-Path $dir 'veeam-jobs.running') -Force -ErrorAction SilentlyContinue   # before 0.50.0
}

# network byte counters (physical adapters) for the history graphs
$netRx = $null; $netTx = $null
$stats = @(Get-NetAdapterStatistics -ErrorAction SilentlyContinue)
if ($stats.Count) {
    $netRx = [int64](($stats | Measure-Object ReceivedBytes -Sum).Sum)
    $netTx = [int64](($stats | Measure-Object SentBytes -Sum).Sum)
}
# Scheduled tasks in the folder set at setup (task-folder.txt, "\Custom\" by default): shown on the
# VM's page, where their schedule can be changed (through the SYSTEM task homelabmgr-tasks)
$taskFolder = $null; $schedTasks = $null
$tf = Join-Path $dir 'task-folder.txt'
if (Test-Path $tf) {
    $taskFolder = ([IO.File]::ReadAllText($tf)).Trim()
    $epoch = { param($d) if ($d -and $d.Year -ge 2000) { [int64]([DateTimeOffset]$d).ToUnixTimeSeconds() } else { $null } }
    $schedTasks = @(Get-ScheduledTask -TaskPath $taskFolder -ErrorAction SilentlyContinue | ForEach-Object {
        $t = $_
        $info = Get-ScheduledTaskInfo -InputObject $t -ErrorAction SilentlyContinue
        $trig = @($t.Triggers | ForEach-Object {
            $k = [string]$_.CimClass.CimClassName
            $start = $null; try { $start = [datetime]$_.StartBoundary } catch {}
            $rep = [string]$_.Repetition.Interval
            $kind = switch -regex ($k) { 'Daily' { 'daily' } 'Weekly' { 'weekly' } 'Time' { 'once' } 'Boot' { 'boot' } 'Logon' { 'logon' } default { 'other' } }
            $days = @(); if ($kind -eq 'weekly') { $bits = [int]$_.DaysOfWeek
                $names = 'Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'
                for ($i = 0; $i -lt 7; $i++) { if ($bits -band (1 -shl $i)) { $days += $names[$i] } } }
            $every = $(if ($kind -eq 'daily') { [int]$_.DaysInterval } elseif ($kind -eq 'weekly') { [int]$_.WeeksInterval } else { 1 })
            [ordered]@{ kind = $kind; time = $(if ($start) { $start.ToString('HH:mm') } else { $null }); days = $days; every = $every
                        repeat = $rep; enabled = [bool]$_.Enabled
                        editable = [bool](($kind -eq 'daily' -or $kind -eq 'weekly') -and $every -le 1 -and -not $rep -and $start) }
        })
        $act = @($t.Actions | ForEach-Object { (([string]$_.Execute) + ' ' + ([string]$_.Arguments)).Trim() }) -join ' ; '
        [ordered]@{ name = $t.TaskName; path = $t.TaskPath; state = [string]$t.State; enabled = [bool]($t.Settings.Enabled)
                    last_run = (& $epoch $info.LastRunTime); last_result = $(if ($info) { [int64]$info.LastTaskResult } else { $null })
                    next_run = (& $epoch $info.NextRunTime); triggers = $trig
                    action = $(if ($act.Length -gt 300) { $act.Substring(0, 300) + '...' } else { $act })
                    run_as = [string]$t.Principal.UserId; logon = [string]$t.Principal.LogonType; description = [string]$t.Description }
    })
}

$out = [ordered]@{
    ok = $true
    collected = $now
    net_rx = $netRx
    net_tx = $netTx
    os_family = 'windows'
    hostname = $env:COMPUTERNAME
    os = [string]$os.Caption
    os_version = [string]$os.Version
    kernel = "build $($os.BuildNumber)"
    arch = [string]$os.OSArchitecture
    virt = $(if ($cs.Manufacturer -match 'VMware') { 'vmware' } elseif ($cs.Model -match 'Virtual') { 'virtual' } else { 'none' })
    vmtools = [bool]((Get-Service VMTools -ErrorAction SilentlyContinue).Status -eq 'Running')
    cpu_model = [string]($cpu[0].Name).Trim()
    cpus = $cpus
    load = @([math]::Round($loadPct / 100.0 * $cpus, 2), 0, 0)
    uptime = [int64]((Get-Date) - $os.LastBootUpTime).TotalSeconds
    mem = [ordered]@{ total = [int64]$os.TotalVisibleMemorySize * 1024; available = [int64]$os.FreePhysicalMemory * 1024
                      swap_total = 0; swap_free = 0 }
    disks = $disks
    ips = $ips
    failed_units = @()           # services aren't monitored on Windows
    timezone = [string](Get-TimeZone).Id
    ntp_service = 'w32time'
    ntp_servers = $ntpServers
    ntp_source = $ntpSource
    ntp_current = $cur
    ntp_synced = $synced
    dns_servers = @($main.DNSServerSearchOrder | Where-Object { $_ })
    dns_iface = [string]$main.Description
    dns_current = $null
    packages = $pk
    total = $pk.Count
    security = @($pk | Where-Object { $_.security }).Count
    held = 0
    reboot_required = [bool]$reboot
    reboot_pkgs = @()
    apt_lists_updated = $(if ($wu) { [int64]$wu.checked } else { 0 })
    last_upgrade = $(if ($wu -and $wu.last_install) { [int64]$wu.last_install } else { 0 })
    unattended_upgrades = $null
    wu_ok = $(if ($wu) { [bool]$wu.ok } else { $null })
    wu_error = $(if ($wu) { $wu.error } else { $null })
    agent_ok = [bool](Test-Path (Join-Path $dir 'wu-check.ps1'))
    agent_version = $agentVersion
    docker = @{ installed = $false }
    is_dc = [bool]($cs.DomainRole -ge 4)
    domain = [string]$cs.Domain
    veeam_ps = $veeamPs
    task_folder = $taskFolder
    sched_tasks = $schedTasks
} | ConvertTo-Json -Depth 8 -Compress
$tmp = Join-Path $dir 'status.json.tmp'
[IO.File]::WriteAllText($tmp, $out, (New-Object Text.UTF8Encoding $false))
# swapped in one step, so the dashboard reading it never finds it missing (Move-Item deletes, then renames)
$dest = Join-Path $dir 'status.json'
try { if (Test-Path -LiteralPath $dest) { [IO.File]::Replace($tmp, $dest, $null) } else { [IO.File]::Move($tmp, $dest) } }
catch { Move-Item -LiteralPath $tmp -Destination $dest -Force }
