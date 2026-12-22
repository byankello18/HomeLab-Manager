"""
The DNS tab's link to a Windows DNS server (a domain controller on the Servers tab).

The dashboard already reaches it over SSH as homelabmgr; with homelabmgr in the DnsAdmins group
it can run the DnsServer PowerShell cmdlets. Each call sends one fixed script plus a request
(JSON, base64) and reads one JSON answer back, so nothing typed on the page ever becomes code.
"""
import base64, json, subprocess

import collect

MARK = "HLM-JSON:"

SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
function Send($o) { [Console]::Out.WriteLine('HLM-JSON:' + (ConvertTo-Json -InputObject $o -Compress -Depth 6)) }
function Clean($n) { ([string]$n).TrimEnd('.').ToLower() }
try {
  $req = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('__REQ__')) | ConvertFrom-Json
  Import-Module DnsServer
  $reverse = @(Get-DnsServerZone | Where-Object { $_.IsReverseLookupZone } | ForEach-Object { $_.ZoneName.ToLower() })
  function PtrZone($ip) { $o = $ip.Split('.'); "$($o[2]).$($o[1]).$($o[0]).in-addr.arpa" }
  function Remove-Name($zone, $name, $fq) {
    foreach ($r in @(Get-DnsServerResourceRecord -ZoneName $zone -Name $name -ErrorAction SilentlyContinue |
                     Where-Object { $_.RecordType -eq 'A' -or $_.RecordType -eq 'CNAME' })) {
      if ($r.RecordType -eq 'A') {
        $ip = $r.RecordData.IPv4Address.ToString(); $rz = PtrZone $ip
        if ($reverse -contains $rz) {
          Get-DnsServerResourceRecord -ZoneName $rz -Name $ip.Split('.')[3] -RRType Ptr -ErrorAction SilentlyContinue |
            Where-Object { (Clean $_.RecordData.PtrDomainName) -eq $fq } |
            Remove-DnsServerResourceRecord -ZoneName $rz -Force
        }
      }
      $r | Remove-DnsServerResourceRecord -ZoneName $zone -Force
    }
  }
  if ($req.action -eq 'zones') {
    Send @{ ok = $true; zones = @(Get-DnsServerZone | Where-Object { -not $_.IsReverseLookupZone -and -not $_.IsAutoCreated -and $_.ZoneName -ne 'TrustAnchors' } | ForEach-Object { $_.ZoneName.ToLower() }) }
  } elseif ($req.action -eq 'list') {
    $rows = @(); $missing = @()
    foreach ($z in @($req.zones)) {
      if (-not (Get-DnsServerZone -Name $z -ErrorAction SilentlyContinue)) { $missing += $z; continue }
      foreach ($r in @(Get-DnsServerResourceRecord -ZoneName $z | Where-Object { $_.RecordType -eq 'A' -or $_.RecordType -eq 'CNAME' })) {
        if ($r.HostName -eq '@') { continue }
        $v = if ($r.RecordType -eq 'A') { $r.RecordData.IPv4Address.ToString() } else { Clean $r.RecordData.HostNameAlias }
        $rows += [pscustomobject]@{ zone = $z; name = $r.HostName.ToLower(); type = [string]$r.RecordType; value = $v;
                                    dynamic = ($null -ne $r.Timestamp) }
      }
    }
    Send @{ ok = $true; records = $rows; missing_zones = $missing }
  } elseif ($req.action -eq 'apply') {
    foreach ($op in @($req.ops)) {
      try { Remove-Name $op.zone $op.name $op.fqdn }
      catch { throw "Couldn't remove the old $($op.fqdn): $($_.Exception.Message)" }
      if ($op.op -ne 'set') { continue }
      try {
        if ($op.type -eq 'A') {
          $ptr = $op.ptr -and ($reverse -contains (PtrZone $op.value))
          if ($ptr) { Add-DnsServerResourceRecordA -ZoneName $op.zone -Name $op.name -IPv4Address $op.value -CreatePtr }
          else { Add-DnsServerResourceRecordA -ZoneName $op.zone -Name $op.name -IPv4Address $op.value }
        } else {
          Add-DnsServerResourceRecordCName -ZoneName $op.zone -Name $op.name -HostNameAlias ($op.value + '.')
        }
      } catch { throw "Couldn't add $($op.fqdn): $($_.Exception.Message)" }
    }
    Send @{ ok = $true }
  } else { Send @{ ok = $false; error = 'unknown request' } }
} catch {
  $m = $_.Exception.Message
  if ($m -match 'CIM server') { $m = "homelabmgr can't reach the DNS server's management (WMI) over SSH. Run the commands shown in Settings, Integrations (Windows DNS server) on this server. ($m)" }
  elseif ($m -match 'Access (is )?denied|permission') { $m = "homelabmgr isn't allowed to change DNS on this server (add it to the DnsAdmins group). $m" }
  if ($m -match 'DnsServer' -and $m -match 'not loaded|module') { $m = "This server isn't a Windows DNS server (no DnsServer PowerShell module). $m" }
  Send @{ ok = $false; error = $m }
}
"""


def run(host, req, timeout=60):
    """Run one request on the DNS server and return its JSON answer (RuntimeError on failure)."""
    script = SCRIPT.replace("__REQ__", base64.b64encode(json.dumps(req).encode()).decode())
    try:
        p = subprocess.run(collect.ssh_to(host, connect_timeout=8) + [collect.WIN_BOOT],
                           input=collect.win_input(script), capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{host['host']} didn't answer in time")
    for line in reversed(p.stdout.splitlines()):
        if line.startswith(MARK):
            got = json.loads(line[len(MARK):])
            if not got.get("ok"):
                raise RuntimeError(got.get("error") or "the DNS server refused")
            return got
    err = (p.stderr or p.stdout).strip().splitlines()
    raise RuntimeError(f"couldn't run PowerShell on {host['host']} over SSH" + (f": {err[-1]}" if err else ""))


def _skip(name):
    """Records Windows keeps for Active Directory itself: never compared or changed."""
    return any(part.startswith("_") for part in name.split(".")) or name.split(".")[-1] in ("domaindnszones", "forestdnszones") \
        or name in ("domaindnszones", "forestdnszones")


class DC:
    def __init__(self, host):
        self.host = host

    def zones(self):
        return run(self.host, {"action": "zones"})["zones"]

    def list(self, zones):
        if not zones:
            return {"records": [], "dynamic": []}
        got = run(self.host, {"action": "list", "zones": zones})
        recs, dyn = [], []
        for r in got.get("records") or []:
            if _skip(r["name"]):
                continue
            r = {"zone": r["zone"], "name": r["name"], "type": "CNAME" if r["type"].upper() == "CNAME" else "A",
                 "value": r["value"], "fqdn": f"{r['name']}.{r['zone']}", "dynamic": bool(r.get("dynamic"))}
            (dyn if r["dynamic"] else recs).append(r)
        return {"records": recs, "dynamic": dyn, "missing_zones": got.get("missing_zones") or []}

    def apply(self, ops):
        run(self.host, {"action": "apply", "ops": ops}, timeout=120)
