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
