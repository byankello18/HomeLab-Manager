# HomeLab Manager: Windows setup. Run by the dashboard over SSH with your admin
# login when you add a Windows VM (safe to run again; Re-run setup does).
#  - creates a STANDARD (non-admin) user 'homelabmgr' that logs in with the dashboard's SSH key only
#  - installs a SYSTEM scheduled task that checks Windows Update every 4 hours (read-only)
# Nothing here installs updates or changes any other settings.
$ErrorActionPreference = 'Stop'
$AgentVersion = 9
$PubKey = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITESTKEYTESTKEYTESTKEY homelabmgr'
$Dir = Join-Path $env:ProgramData 'homelabmgr'
$SshDir = Join-Path $env:ProgramData 'ssh'
$Cfg = Join-Path $SshDir 'sshd_config'
$Keys = Join-Path $SshDir 'homelabmgr_authorized_keys'
function Say($m) { [Console]::Out.WriteLine("==> $m"); [Console]::Out.Flush() }   # flushed so the log updates live

try {
    $cs = Get-CimInstance Win32_ComputerSystem
    $isDC = $cs.DomainRole -ge 4
    if (-not (Test-Path $Cfg)) { throw "OpenSSH Server isn't installed (no $Cfg). The commands are in Add VM when you pick Windows." }

    # ---- the homelabmgr user (standard user; its password is random and never used)
    # 14 characters: 'net user' stops to ask a Y/N question for anything longer. The account
    # can't log in with a password anyway (sshd_config below allows its key only).
    $chars = 'abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    $bytes = New-Object byte[] 11
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $pw = 'Aa1' + (-join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] }))
    # (redirects go through cmd: in Windows PowerShell, redirecting a native command's
    #  stderr while ErrorActionPreference is Stop turns it into a terminating error)
    cmd /c "net user homelabmgr >nul 2>&1"
    if ($LASTEXITCODE -eq 0) {
        Say "homelabmgr user exists; giving it a new random password"
        & net user homelabmgr $pw | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "couldn't reset the homelabmgr user's password" }
    } else {
        Say $(if ($isDC) { "Creating the homelabmgr user (a standard DOMAIN user, because this is a domain controller)" } else { "Creating the homelabmgr user (standard local user)" })
        & net user homelabmgr $pw /add /comment:"HomeLab Manager (read-only status checks)" /passwordchg:no | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "couldn't create the homelabmgr user" }
    }
    try {   # password never expires (the account only ever logs in with its SSH key)
        $where = if ($isDC) { $env:USERDOMAIN } else { $env:COMPUTERNAME }
        $u = [ADSI]"WinNT://$where/homelabmgr,user"
        $u.UserFlags.Value = $u.UserFlags.Value -bor 0x10000
        $u.SetInfo()
    } catch { Say "Note: couldn't set 'password never expires' ($($_.Exception.Message))" }

    # ---- its SSH key, in a file only admins/SYSTEM can change
    Say "Installing the dashboard's SSH key"
    [IO.File]::WriteAllText($Keys, $PubKey + "`n", (New-Object Text.ASCIIEncoding))
    & icacls $Keys /inheritance:r /grant "SYSTEM:F" /grant "Administrators:F" /grant "homelabmgr:R" | Out-Null
    # ---- sshd_config: where homelabmgr's key lives, and let homelabmgr through AllowGroups/AllowUsers
    $orig = [IO.File]::ReadAllText($Cfg)
    $lines = [Collections.Generic.List[string]]($orig -split "\r?\n")
    $firstMatch = -1
    for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match '^\s*Match\s') { $firstMatch = $i; break } }
    $end = if ($firstMatch -ge 0) { $firstMatch } else { $lines.Count }
    for ($i = 0; $i -lt $end; $i++) {
        if ($lines[$i] -match '^\s*AllowGroups\s+(.*)$' -and $Matches[1] -notmatch '(^|\s)homelabmgr-ssh(\s|$)') {
            cmd /c "net localgroup homelabmgr-ssh >nul 2>&1"
            if ($LASTEXITCODE -ne 0) {
                Say "Creating the group homelabmgr-ssh (your sshd_config only lets listed groups log in)"
                & net localgroup homelabmgr-ssh /add /comment:"HomeLab Manager SSH access" | Out-Null
                if ($LASTEXITCODE -ne 0) { throw "couldn't create the homelabmgr-ssh group" }
            }
            cmd /c "net localgroup homelabmgr-ssh homelabmgr /add >nul 2>&1"   # errors harmlessly if it's already a member
            if (-not ((& net localgroup homelabmgr-ssh) -match '^homelabmgr$')) { throw "couldn't add homelabmgr to the homelabmgr-ssh group" }
            Say "Adding homelabmgr-ssh to AllowGroups in sshd_config"
            $lines[$i] = $lines[$i].TrimEnd() + ' homelabmgr-ssh'
        } elseif ($lines[$i] -match '^\s*AllowUsers\s+(.*)$' -and $Matches[1] -notmatch '(^|\s|\\)homelabmgr(\s|$)') {
            Say "Adding homelabmgr to AllowUsers in sshd_config"
            $lines[$i] = $lines[$i].TrimEnd() + $(if ($isDC) { " $($env:USERDOMAIN.ToLower())\homelabmgr" } else { ' homelabmgr' })
        }
    }
    # On a domain controller homelabmgr is a domain account, which sshd knows as domain\homelabmgr
    $matchLine = if ($isDC) { "Match User homelabmgr,$($env:USERDOMAIN.ToLower())\homelabmgr" } else { 'Match User homelabmgr' }
    $old = -1
    for ($i = 0; $i -lt $lines.Count; $i++) { if ($lines[$i] -match '^\s*Match User homelabmgr(,\S+)?\s*$') { $old = $i; break } }
    if ($old -ge 0 -and $lines[$old].Trim() -ne $matchLine) {
        Say "Updating the homelabmgr Match block in sshd_config"
        $lines[$old] = $matchLine
    } elseif ($old -lt 0) {
        Say "Pointing sshd at homelabmgr's key file (a Match block at the end of sshd_config)"
        $lines.AddRange([string[]]@('', '# Added by HomeLab Manager', $matchLine,
            '       AuthorizedKeysFile __PROGRAMDATA__/ssh/homelabmgr_authorized_keys', '       PasswordAuthentication no'))
    }
    $text = ($lines -join "`r`n").TrimEnd() + "`r`n"
    $restart = $false
    if ($text -ne $orig) {
        Copy-Item $Cfg "$Cfg.homelabmgr-backup" -Force
        [IO.File]::WriteAllText($Cfg, $text, (New-Object Text.UTF8Encoding $false))
        $sshd = Join-Path $env:WINDIR 'System32\OpenSSH\sshd.exe'
        if (Test-Path $sshd) {
            $check = cmd /c "`"$sshd`" -t 2>&1" | Out-String
            if ($LASTEXITCODE -ne 0) {
                Copy-Item "$Cfg.homelabmgr-backup" $Cfg -Force
                throw "sshd rejected the config change, so it was undone: $check"
            }
        }
        $restart = $true
    }

    # ---- the Windows Update check (SYSTEM scheduled task) and its output folder
    Say "Installing the Windows Update check (scheduled task 'homelabmgr-update-check', every 4 hours)"
    New-Item -ItemType Directory -Force -Path $Dir | Out-Null
    $wu = @'
# HomeLab Manager: Windows Update check.
# Runs as SYSTEM from the "homelabmgr-update-check" scheduled task (every 4 hours and at
# startup), because Windows Update can't be queried fully from a remote session.
# Writes C:\ProgramData\homelabmgr\wu-status.json, which the dashboard's homelabmgr user reads.
# Read-only: it only searches for updates, it never downloads or installs anything.
$ErrorActionPreference = 'Stop'
$dir = Join-Path $env:ProgramData 'homelabmgr'
$out = Join-Path $dir 'wu-status.json'
$r = [ordered]@{
    checked      = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    ok           = $true
    error        = $null
    updates      = @()
    last_install = $null
}
try {
    $session = New-Object -ComObject Microsoft.Update.Session
    $searcher = $session.CreateUpdateSearcher()
    $result = $searcher.Search("IsInstalled=0 and IsHidden=0 and Type='Software'")
    $list = @()
    foreach ($u in $result.Updates) {
        $cats = @($u.Categories | ForEach-Object { $_.Name })
        $list += [ordered]@{
            title    = [string]$u.Title
            kb       = (@($u.KBArticleIDs) | ForEach-Object { "KB$_" }) -join ' '
            severity = [string]$u.MsrcSeverity
            security = [bool](($cats -contains 'Security Updates') -or ($u.MsrcSeverity -in @('Critical', 'Important')))
            critical = [bool](($cats -contains 'Critical Updates') -or ($u.MsrcSeverity -eq 'Critical'))
        }
    }
    $r.updates = $list
    $count = $searcher.GetTotalHistoryCount()
    if ($count -gt 0) {
        $last = $searcher.QueryHistory(0, [Math]::Min($count, 100)) |
            Where-Object { $_.Operation -eq 1 -and $_.ResultCode -eq 2 } |
            Sort-Object Date -Descending | Select-Object -First 1
        if ($last) { $r.last_install = ([DateTimeOffset]$last.Date).ToUnixTimeSeconds() }
    }
} catch {
    $r.ok = $false
    $r.error = $_.Exception.Message
}
$json = $r | ConvertTo-Json -Depth 5
[IO.File]::WriteAllText("$out.tmp", $json, (New-Object Text.UTF8Encoding $false))
Move-Item -Force "$out.tmp" $out
'@
    [IO.File]::WriteAllText((Join-Path $Dir 'wu-check.ps1'), $wu, (New-Object Text.UTF8Encoding $false))
    $status = @'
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

# network byte counters (physical adapters) for the history graphs
$netRx = $null; $netTx = $null
$stats = @(Get-NetAdapterStatistics -ErrorAction SilentlyContinue)
if ($stats.Count) {
    $netRx = [int64](($stats | Measure-Object ReceivedBytes -Sum).Sum)
    $netTx = [int64](($stats | Measure-Object SentBytes -Sum).Sum)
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
} | ConvertTo-Json -Depth 5 -Compress
$tmp = Join-Path $dir 'status.json.tmp'
[IO.File]::WriteAllText($tmp, $out, (New-Object Text.UTF8Encoding $false))
Move-Item -LiteralPath $tmp -Destination (Join-Path $dir 'status.json') -Force
'@
    [IO.File]::WriteAllText((Join-Path $Dir 'status.ps1'), $status, (New-Object Text.UTF8Encoding $false))
    [IO.File]::WriteAllText((Join-Path $Dir 'agent-version.txt'), "$AgentVersion", (New-Object Text.ASCIIEncoding))
    & icacls $Dir /inheritance:r /grant "SYSTEM:(OI)(CI)F" /grant "Administrators:(OI)(CI)F" /grant "homelabmgr:(OI)(CI)RX" | Out-Null
    $action = New-ScheduledTaskAction -Execute 'powershell.exe' `
        -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$Dir\wu-check.ps1`""
    $triggers = @((New-ScheduledTaskTrigger -AtStartup),
                  (New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Hours 4)))
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 30)
    Register-ScheduledTask -TaskName 'homelabmgr-update-check' -Action $action -Trigger $triggers -Settings $settings `
        -User 'SYSTEM' -RunLevel Highest -Description 'HomeLab Manager: checks Windows Update (read-only)' -Force | Out-Null
    Start-ScheduledTask -TaskName 'homelabmgr-update-check'

    # ---- the status collector (SYSTEM, every 15 minutes); homelabmgr may only start it
    Say "Installing the status collector (scheduled task 'homelabmgr-status', every 5 minutes)"
    $sa = New-ScheduledTaskAction -Execute 'powershell.exe' `
        -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File `"$Dir\status.ps1`""
    $st = @((New-ScheduledTaskTrigger -AtStartup),
            (New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 5)))
    $ss = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
    Register-ScheduledTask -TaskName 'homelabmgr-status' -Action $sa -Trigger $st -Settings $ss `
        -User 'SYSTEM' -RunLevel Highest -Description 'HomeLab Manager: collects status (read-only)' -Force | Out-Null
    $sid = (New-Object Security.Principal.NTAccount('homelabmgr')).Translate([Security.Principal.SecurityIdentifier]).Value
    $svc = New-Object -ComObject Schedule.Service; $svc.Connect()
    $task = $svc.GetFolder('\').GetTask('homelabmgr-status')
    $sd = $task.GetSecurityDescriptor(4)            # DACL only
    if ($sd -notmatch [regex]::Escape($sid)) { $task.SetSecurityDescriptor($sd + "(A;;FRFX;;;$sid)", 0) }
    Start-ScheduledTask -TaskName 'homelabmgr-status'
    Say "Started the first update check (it can take a few minutes)"

    # ---- sshd only reads the new key location after a restart; do it a few seconds after this session ends
    if ($restart) {
        Say "Restarting OpenSSH Server in a few seconds to pick up the homelabmgr key"
        $r = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument ('-NoProfile -Command "Start-Sleep 6; Restart-Service sshd -Force; ' +
             'Unregister-ScheduledTask -TaskName homelabmgr-sshd-restart -Confirm:$false"')
        Register-ScheduledTask -TaskName 'homelabmgr-sshd-restart' -Action $r -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
        Start-ScheduledTask -TaskName 'homelabmgr-sshd-restart'
    }
    Say "Done: $env:COMPUTERNAME is ready for the dashboard"
    exit 0
} catch {
    Write-Output "!! $($_.Exception.Message)"
    exit 1
}
#HOMELABMGR-END-OF-SCRIPT
