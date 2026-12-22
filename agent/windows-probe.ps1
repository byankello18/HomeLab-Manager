# HomeLab Manager: Windows status reader. Piped over SSH and run as the
# unprivileged 'homelabmgr' user. Asks the SYSTEM task 'homelabmgr-status' to refresh
# C:\ProgramData\homelabmgr\status.json, waits briefly for it, then prints it.
# With $HlmNoRefresh set first, it only prints the last status.
$ErrorActionPreference = 'SilentlyContinue'
$f = Join-Path $env:ProgramData 'homelabmgr\status.json'
$before = if (Test-Path $f) { (Get-Item $f).LastWriteTimeUtc } else { [datetime]::MinValue }
$why = $null
if ($HlmNoRefresh) {          # the 5-minute history sample just reads the last status
    # nothing to start
} else { try {
    $ts = New-Object -ComObject Schedule.Service
    $ts.Connect()
    $null = $ts.GetFolder('\').GetTask('homelabmgr-status').Run($null)
    $deadline = (Get-Date).AddSeconds(40)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 500
        if ((Test-Path $f) -and (Get-Item $f).LastWriteTimeUtc -gt $before) { break }
    }
} catch { $why = $_.Exception.Message } }
# read it, trying again for a couple of seconds if it's being swapped or briefly locked (antivirus, backups)
$json = $null; $seen = $before -ne [datetime]::MinValue; $err = $null
for ($i = 0; $i -lt 10 -and -not $json; $i++) {
    if (Test-Path $f) { $seen = $true; try { $json = [IO.File]::ReadAllText($f) } catch { $err = $_.Exception.InnerException.Message; if (-not $err) { $err = $_.Exception.Message } } }
    if (-not $json) { Start-Sleep -Milliseconds 250 }
}
if ($json) {
    [Console]::Out.Write($json)
} else {
    if ($seen) { $msg = "Couldn't read its status file (status.json)" + $(if ($err) { ": $err" } else { '.' }) }
    else { $msg = "The VM hasn't written its status yet (scheduled task homelabmgr-status)." + $(if ($why) { " Couldn't start it: $why" } else { '' }) }
    [Console]::Out.Write((@{ ok = $false; error = $msg } | ConvertTo-Json -Compress))
}
[Console]::Out.Flush()
