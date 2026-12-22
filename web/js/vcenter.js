/* vCenter: its hosts, clusters and VMs drawn with the shared card templates (cards.js), and power and
   snapshots through vCenter. Loaded after cards.js, before vms.js. */

/* ---------- Power (through vCenter) ---------- */
const PW = {
  restart:  { label: "Restart", sub: "Asks the OS to restart (VMware Tools)", tools: true },
  shutdown: { label: "Shut Down", sub: "Asks the OS to shut down (VMware Tools)", tools: true },
  reset:    { label: "Reset", sub: "Hard reset, like the reset button: unsaved work is lost", hard: true },
  off:      { label: "Power Off", sub: "Cuts the power at once: unsaved work is lost", hard: true },
  on:       { label: "Power On", sub: "Starts the VM" },
};
let powerBusy = false;
async function powerMenu(id) {
  const m = vs()?.vms?.find(v => v.id === id);
  if (!m || powerBusy) return;
  const host = [...vsMap].find(([, v]) => v.id === id)?.[0];
  const name = host ? dn(host) : m.name;
  // what vCenter says right now (the page's copy can be a few minutes old)
  let blocked = {}, now = null, nowErr = "";
  try { const r = await api(`/api/vsphere/power?id=${encodeURIComponent(id)}`); blocked = r.blocked || {}; now = r.now; nowErr = r.now_error || ""; } catch (e) { nowErr = e.message; }
  const power = now?.power || m.power, toolsNow = now ? now.tools : m.tools;
  const on = power === "poweredOn", tools = toolsNow === "guestToolsRunning";
  const why = a => blocked[a] || (PW[a].tools && !tools ? "VMware Tools isn't running, so the OS can't be asked: use Reset or Power Off" : "");
  const rows = (on ? ["restart", "shutdown", "reset", "off"] : ["on"]).map(a => {
    const w = why(a);
    return `<button type="button" class="pw-opt${PW[a].hard ? " hard" : ""}" data-answer="${esc(a)}"${w ? ` disabled title="${esc(w)}"` : ""}>
      <b>${PW[a].label}</b><span>${esc(w || PW[a].sub)}</span></button>`;
  }).join("");
  const state = [POWER[power] || power, on ? `VMware Tools ${TOOLS[toolsNow] || "not running"}` : "", m.host ? `on ${shortName(m.host)}` : ""].filter(Boolean).join(" · ");
  // the page is behind vCenter: have it read again, then catch up
  if (now && now.power !== m.power) api("/api/vsphere/recheck", {}).then(loadStatus).catch(() => {});
  const job = host && runningJob(host);
  const action = await ask({ title: `Power: ${name}`, ok: null, html: `<p class="sub" style="margin-top:0">${esc(state)}</p>
    ${nowErr ? `<p class="warn-t">Couldn't ask vCenter just now (${esc(nowErr)}), so this is as of the last check.</p>` : ""}
    ${job ? `<p class="warn-t">A job is running on it (${esc(RUN_TITLE[job.action] || job.action)}): restarting or turning it off now interrupts it.</p>` : ""}
    <div class="pw-list">${rows}</div>` });
  if (!action || !PW[action]) return;
  if (action !== "on") {
    const self = host && isSelf(host);
    const ok = await ask({ title: `${PW[action].label} ${name}?`, ok: PW[action].label, danger: !!PW[action].hard || action === "shutdown",
      html: `<p>${esc(PW[action].sub)}.</p>${self ? `<p class="warn-t">This is the VM the dashboard runs on: the page stops answering until it's back.</p>` : ""}
        ${action === "shutdown" ? `<p>It stays off until it's powered on again (here, with Power On).</p>` : ""}` });
    if (!ok) return;
  }
  powerBusy = true;
  toast(`${PW[action].label}: ${name}…`);
  try {
    const r = await api("/api/vsphere/power", { id, action });
    toast(r.message);
    pwPending.set(id, { action, at: Date.now() / 1000 });
    render(); pwWatch();
  } catch (e) { toast(e.message, true); }
  finally { powerBusy = false; }
}

/* After a Power action: a badge on the VM, and the page checks every 10 seconds until vCenter shows the
   change (the server watches vCenter and refreshes the moment a shutdown or restart has happened) */
const pwPending = new Map();          // vCenter VM id -> {action, at}
const PW_BADGE = { shutdown: "Shutting Down", off: "Powering Off", restart: "Restarting", reset: "Restarting", on: "Starting" };
let pwTimer = null;
function pwDone(id, p) {
  const m = vs()?.vms?.find(v => v.id === id), checked = vs()?.checked || 0;
  if (!m || Date.now() / 1000 - p.at > 16 * 60) return true;
  // a dashboard VM that's starting: done once it has answered a check made after the action
  const h = (data?.hosts || []).find(x => vsMap.get(x.host)?.id === id);
  if (h && ["on", "reset", "restart"].includes(p.action))
    return (h.ok && h.checked > p.at) || Date.now() / 1000 - p.at > 10 * 60;
  if (checked < p.at - 2) return false;      // only what vCenter said after the action counts
  if (p.action === "shutdown" || p.action === "off") return m.power !== "poweredOn";
  if (p.action === "on") return m.power === "poweredOn";
  // restart and reset keep it powered on: done once vCenter has been read again after it came back
  return checked >= p.at + (p.action === "restart" ? 10 : -2);
}
/* on in vCenter, but the dashboard hasn't reached it since it started: a Power action still waiting for
   it to answer, or its last (failed) check is from before vCenter booted it. Not an error (yet). */
function booting(h) {
  const m = vsMap.get(h.host);
  if (!m || m.power !== "poweredOn" || h.ok) return false;
  const p = pwPending.get(m.id);
  if (p && ["on", "reset", "restart"].includes(p.action) && !pwDone(m.id, p)) return true;
  const v = vs();
  return m.uptime != null && !!v?.checked && (h.checked || 0) < v.checked - m.uptime;
}
function pwBadge(id) {
  const p = pwPending.get(id);
  return p && !pwDone(id, p) ? `<span class="badge b-info pw-badge"><span class="spin"></span>${PW_BADGE[p.action]}</span>` : "";
}
function pwWatch() {
  clearTimeout(pwTimer);
  pwTimer = setTimeout(async () => {
    await loadStatus().catch(() => {});
    for (const [id, p] of pwPending) if (pwDone(id, p)) pwPending.delete(id);
    render();
    if (pwPending.size) pwWatch();
  }, 10_000);
}

/* ---------- Snapshots (through vCenter) ---------- */
const snapBusy = new Map();       // vCenter VM id -> {action, name}: a snapshot task the server is still following
function snapBadge(id) {
  const b = snapBusy.get(id);
  return b ? `<span class="badge b-info pw-badge"><span class="spin"></span>${b.action === "take" ? "Taking Snapshot" : "Deleting Snapshot"}</span>` : "";
}
const snapStamp = () => { const d = new Date(), p = n => String(n).padStart(2, "0");
  return `Snapshot ${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; };
async function snapMenu(id) {
  const m = vs()?.vms?.find(v => v.id === id);
  if (!m) return;
  const host = [...vsMap].find(([, v]) => v.id === id)?.[0];
  const name = host ? dn(host) : m.name;
  let st = { busy: null, error: null };
  try { st = await api(`/api/vsphere/snapshot?id=${encodeURIComponent(id)}`); } catch {}
  const busy = st.busy, snaps = [...(m.snapshots || [])].reverse();          // newest first
  const rows = snaps.length ? snaps.map(sn => `<div class="snap-row"><span class="mo-col"><b>${esc(sn.name)}</b>
      <span class="sub">${esc(ago(sn.created))}${sn.description ? " · " + esc(sn.description) : ""}</span></span>
      <button type="button" class="ghost sm danger" data-answer="del:${esc(sn.id)}"${busy || !sn.id ? " disabled" : ""}>Delete</button></div>`).join("")
    : `<p class="sub" style="margin:0">No snapshots.</p>`;
  const action = await ask({ title: `Snapshots: ${name}`, ok: null, html: `
    ${busy ? `<p class="warn-t">${busy.action === "take" ? "Taking" : "Deleting"} snapshot “${esc(busy.name)}”: vCenter is still working on it.</p>` : ""}
    ${st.error ? `<p class="bad-t">${st.error.action === "take" ? "Taking" : "Deleting"} “${esc(st.error.name)}” failed: ${esc(st.error.error)}</p>` : ""}
    <div class="snap-list">${rows}</div>
    <div class="snap-take">
      <div class="field"><label for="snap-name">New Snapshot</label><input id="snap-name" maxlength="80" spellcheck="false" value="${esc(snapStamp())}"></div>
      <div class="field"><label for="snap-note">Note <span class="sub">(optional)</span></label><input id="snap-note" maxlength="200" placeholder="what it's for"></div>
      <p class="sub">Disks only, without the VM's memory.</p>
      <button type="button" class="primary" data-answer="take"${busy ? " disabled" : ""}>Take Snapshot</button>
    </div>` });
  if (!action) return;
  let body;
  if (action === "take") {
    body = { id, action: "take", name: $("snap-name").value, note: $("snap-note").value };
  } else if (action.startsWith("del:")) {
    const sn = snaps.find(x => x.id === action.slice(4));
    if (!sn) return;
    const ok = await ask({ title: `Delete “${sn.name}”?`, ok: "Delete", danger: true,
      html: `<p>Its changes are merged into ${esc(name)}'s disks. A big snapshot can take a while; the VM keeps running.</p>` });
    if (!ok) return;
    body = { id, action: "delete", snapshot: sn.id };
  } else return;
  toast(body.action === "take" ? `Taking a snapshot of ${name}…` : `Deleting a snapshot of ${name}…`);
  snapBusy.set(id, { action: body.action }); render();          // the badge from the start (vCenter can take a while)
  try {
    const r = await api("/api/vsphere/snapshot", body);
    toast(r.message);
    if (r.pending) return snapWatch(id);
    setTimeout(loadStatus, 2000);
  } catch (e) { toast(e.message, true); }
  snapBusy.delete(id); render();
}
/* a slow snapshot task: ask every 10 seconds until the server says it's done, then show the result */
function snapWatch(id) {
  setTimeout(async () => {
    let st;
    try { st = await api(`/api/vsphere/snapshot?id=${encodeURIComponent(id)}`); } catch { return snapWatch(id); }
    if (st.busy) return snapWatch(id);
    snapBusy.delete(id);
    if (st.error) toast(`Snapshot: ${st.error.error}`, true);
    await loadStatus().catch(() => {});
    render();
  }, 10_000);
}

async function removeHost(host) {
  const ok = await ask(isSelf(host)
    ? { title: `Remove ${dn(host)}?`, ok: "Remove", danger: true,
        html: `<p>This is the VM the dashboard runs on. It'll disappear from the dashboard, but nothing changes on it.</p>
               <p>Re-running <i>install.sh</i> will ask whether to add it back.</p>` }
    : isWin(hostData(host)) ? { title: `Remove ${dn(host)}?`, ok: "Remove", danger: true,
        html: `<p>It'll disappear from the dashboard. Nothing changes on the VM itself.</p>
               <p>To also remove the dashboard's pieces from it, run this in an admin PowerShell on the VM:</p>
               <code>Unregister-ScheduledTask homelabmgr-update-check -Confirm:$false
Unregister-ScheduledTask homelabmgr-status -Confirm:$false
Unregister-ScheduledTask homelabmgr-tasks -Confirm:$false
Remove-Item C:\\ProgramData\\homelabmgr -Recurse -Force
Remove-Item C:\\ProgramData\\ssh\\homelabmgr_authorized_keys
net user homelabmgr /delete
net localgroup homelabmgr-ssh /delete</code>
               <p>Then in <i>C:\\ProgramData\\ssh\\sshd_config</i>, delete the <i>Match User homelabmgr</i> block at the end
               (and <i>homelabmgr-ssh</i> from AllowGroups, if setup added it) and run <i>Restart-Service sshd</i>.
               The last command just errors if setup never made that group.</p>` }
    : { title: `Remove ${dn(host)}?`, ok: "Remove", danger: true,
        html: `<p>It'll disappear from the dashboard. Nothing changes on the VM itself.</p>
               <p>To also remove the dashboard's user and scripts from it, run this on the VM:</p>
               <code>sudo systemctl disable --now homelabmgr-autoupdate.timer 2>/dev/null
sudo rm -f /etc/systemd/system/homelabmgr-autoupdate.* /etc/homelabmgr/autoupdate.conf
sudo userdel -r homelabmgr
sudo rm /etc/sudoers.d/homelabmgr /usr/local/sbin/homelabmgr-upgrade /usr/local/sbin/homelabmgr-docker /usr/local/sbin/homelabmgr-config</code>` });
  if (!ok) return;
  try { await api("/api/hosts/remove", { host }); toast(`Removed ${host}.`); loadStatus(); }
  catch (e) { toast(e.message, true); }
}


/* ---------- vSphere (read-only, from vCenter) ---------- */
let vsMap = new Map(), vsShowHidden = false;
const vs = () => data?.vsphere || null;
const vsOff = h => { const m = vsMap.get(h.host); return !!m && m.power !== "poweredOn"; };
const shortName = s => (s || "").toLowerCase().split(".")[0];
/* match dashboard VMs to vCenter VMs: guest hostname, then IP, then VM name */
function vsLinks() {
  const v = vs(), map = new Map();
  if (!v?.ok) return map;
  const used = new Set(), free = m => !used.has(m.id);
  const hosts = data.hosts || [];
  const rules = [
    (h, m) => m.hostname && (m.hostname.toLowerCase() === h.host.toLowerCase() || shortName(m.hostname) === shortName(h.host)),
    (h, m) => (m.ips || []).some(ip => (h.ips || []).includes(ip)),
    (h, m) => [shortName(h.host), h.host.toLowerCase(), (h.name || "").toLowerCase()].filter(Boolean).includes(m.name.toLowerCase()),
  ];
  for (const rule of rules)
    for (const h of hosts) {
      if (map.has(h.host)) continue;
      const m = v.vms.find(m => free(m) && rule(h, m));
      if (m) { map.set(h.host, m); used.add(m.id); }
    }
  return map;
}
const snapDays = m => m.snapshots?.length && m.snapshots[0].created ? (Date.now() / 1000 - m.snapshots[0].created) / 86400 : null;
const oldSnap = m => { const d = snapDays(m); return d !== null && d >= (vs()?.snapshot_days || 7); };
const TOOLS = { guestToolsRunning: "running", guestToolsNotRunning: "not running", guestToolsExecutingScripts: "starting" };
const POWER = { poweredOn: "On", poweredOff: "Off", suspended: "Suspended" };
function snapText(m) {
  if (!m.snapshots?.length) return "none";
  const d = snapDays(m);
  return `${m.snapshots.length} · oldest ${d === null ? "?" : d < 1 ? "today" : Math.floor(d) + "d"} (“${esc(m.snapshots[0].name)}”)`;
}
function alarmText(list) { return list.map(a => `<span class="${a.status === "red" ? "bad-t" : "warn-t"}">${esc(a.name)}</span>`).join(", "); }
/* extra facts on a dashboard VM's card */
function vsFacts(h) {
  const m = vsMap.get(h.host);
  if (!m) return "";
  const tools = TOOLS[m.tools] || m.tools || "unknown";
  return `<dt>vSphere</dt><dd>${esc(m.name)} on <b>${esc(shortName(m.host))}</b> · tools <span class="${m.tools === "guestToolsRunning" ? "" : "warn-t"}">${esc(tools)}</span></dd>
    <dt>Snapshots</dt><dd${oldSnap(m) ? ' class="warn-t"' : ""}>${snapText(m)}</dd>
    ${m.alarms?.length ? `<dt>vSphere alarms</dt><dd style="grid-column: span 3">${alarmText(m.alarms)}</dd>` : ""}`;
}
function vsBadges(h) {
  const m = vsMap.get(h.host), out = [];
  if (!m) return out;
  if (pwBadge(m.id)) out.push(pwBadge(m.id));
  if (snapBadge(m.id)) out.push(snapBadge(m.id));
  if (oldSnap(m)) out.push(`<span class="badge b-warn" title="${esc(snapText(m))}">Old snapshot</span>`);
  if (m.alarms?.some(a => a.status === "red")) out.push(`<span class="badge b-bad" title="${esc(m.alarms.map(a => a.name).join(", "))}">vSphere alarm</span>`);
  return out;
}
/* where a datastore belongs: one host -> that host; hosts all in one cluster -> the cluster; else shared */
function dsScope(d, v) {
  if (d.hosts.length <= 1) return { kind: "host", name: d.hosts[0] || "" };
  const cl = v.clusters?.find(c => d.hosts.every(h => c.hosts.includes(h)));
  return cl ? { kind: "cluster", name: cl.name } : { kind: "shared" };
}

/* ---------- vCenter's data in those shapes ---------- */
const vcStore = d => ({ name: d.name, type: d.type, ok: d.accessible, bad: "not accessible", pct: d.pct, free: d.free, cap: d.capacity });
function hostFacts(x) {
  if (x.mgmt_ip === undefined) return "";
  const svcState = sv => !sv ? `<span class="sub">unknown</span>` : sv.running ? "running" : `<span class="warn-t">stopped</span>`;
  // green when it matches your defaults, orange when it doesn't, plain when you haven't set one
  const vs_ = (diff, set, want) => !set ? "" : diff ? ` class="warn-t" title="Your default: ${esc(want)}"` : ` class="good" title="Matches your default"`;
  const ntpDiff = !sameServers(x.ntp_servers || [], settings.ntp_servers || []);
  const dnsDiff = (x.dns || []).join(" ") !== dnsDefaults().join(" ");
  const ntp = x.ntp_servers?.length
    ? `<span${vs_(ntpDiff, settings.ntp_servers?.length, settings.ntp_servers.join(", "))}>${esc(x.ntp_servers.join(", "))}</span> · ${svcState(x.ntp)}`
    : `<span class="warn-t">none set</span>${x.ntp?.running ? " · running" : ""}`;
  const dns = x.dns?.length ? `<span${vs_(dnsDiff, dnsDefaults().length, dnsDefaults().join(", "))}>${esc(x.dns.join(", "))}</span>` : `<span class="warn-t">none</span>`;
  const ssh = !x.ssh ? `<span class="sub">unknown</span>`
    : x.ssh.running ? `<span class="warn-t" title="SSH is running on this host${x.ssh.policy === "on" ? " and starts with it" : ""}">on${x.ssh.policy === "on" ? " · starts with host" : ""}</span>`
    : `off${x.ssh.policy === "on" ? " <span class='sub'>· set to start with host</span>" : ""}`;
  return hostFactsT({ uptime: x.uptime ? esc(dur(x.uptime)) : "—", ip: esc(x.mgmt_ip || "—"), ntp, dns, ssh });
}
function hostTile(x, v) {
  const issues = [
    ...x.sensors.map(s => `<span class="${s.status === "red" ? "bad-t" : "warn-t"}">⚠ ${esc(s.name)}</span>`),
    ...x.alarms.map(a => `<span class="${a.status === "red" ? "bad-t" : "warn-t"}">⚠ ${esc(a.name)}</span>`),
  ];
  const lvl = x.connection !== "connected" || x.sensors.some(s => s.status === "red") || x.alarms.some(a => a.status === "red") ? "bad"
    : issues.length ? "warn" : "";
  const st = x.connection !== "connected" ? `<span class="badge b-bad">${esc(x.connection || "disconnected")}</span>`
    : x.maintenance ? `<span class="badge b-info">Maintenance</span>` : "";
  const local = v.datastores.filter(d => dsScope(d, v).kind === "host" && d.hosts[0] === x.name);
  const vms = v.vms.filter(m => m.host === x.name && !(v.hidden || []).includes(m.id));
  const on = vms.filter(m => m.power === "poweredOn").length;
  return hostTileT({ lvl, attrs: `data-vs-host="${esc(x.name)}"`, name: shortName(x.name), nameTitle: x.name, dot: x.status,
    count: `${plural(vms.length, "VM")}${vms.length ? ` · ${on} on` : ""}`, badge: st,
    cpu: x.cpu_pct, mem: x.mem_pct, memTotal: x.mem_total, stores: local.map(vcStore), facts: hostFacts(x),
    series: { cpu: { pts: vcSeries(x.id)?.cpu || [] }, mem: { pts: vcSeries(x.id)?.mem || [] }, net: { pts: vcSeries(x.id)?.net || [] } }, src: SRC_ESXI,
    nics: nicRowsOf(x),
    lines: [[[x.model, x.cpu_model ? (x.sockets > 1 ? x.sockets + "× " : "") + x.cpu_model : "", x.cores ? x.cores + " cores" : ""].filter(Boolean).join(" · "), x.cpu_model || ""],
            [(x.version || "").replace(/^VMware /, ""), x.version]],
    issues });
}
/* ---------- an ESXi host's and a cluster's own page, in the server-card style ---------- */
const hostIssues = x => [...x.sensors, ...x.alarms];
function hostLevel(x) {
  return x.connection !== "connected" || hostIssues(x).some(i => i.status === "red") ? "bad" : hostIssues(x).length ? "warn" : "";
}
const SERVER_IC = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/></svg>`;
const CLUSTER_IC = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="4" width="9" height="7" rx="1.5"/><rect x="13" y="4" width="9" height="7" rx="1.5"/><rect x="7.5" y="13" width="9" height="7" rx="1.5"/></svg>`;
function vc2Head(icon, title, sub, badges, right) {
  return `<div class="card-head vc2-head"><div class="vc2-hl"><span class="vc2-chip">${icon}</span><div style="min-width:0"><div class="host">${title}</div>
    <div class="ch-sub" title="${esc(sub)}">${esc(sub)}</div></div></div><div class="ch-right"><div class="badges">${badges}</div>${right}</div></div>`;
}
function vmLines(items, page) {
  return `<div class="sv-box">${items.map(it => `<button type="button" class="sv-line pick" data-sv="${esc(it.key)}"${page ? ` data-m-open="${esc(it.key)}"` : ""}><span class="sdot ${it.level}"></span><b>${esc(it.name)}</b><span class="sp"></span><span class="sv-note ${it.level}">${esc(it.note || "")}</span><span class="sv-chev">›</span></button>`).join("")}</div>`;
}
function hostCard(x, v, on, page, right) {
  const lvl = hostLevel(x), ser = vcSeries(x.id) || {};
  const sr = { cpu: { pts: ser.cpu || [] }, mem: { pts: ser.mem || [] }, net: { pts: ser.net || [] } };
  const b = [];
  if (x.connection !== "connected") b.push(`<span class="badge b-bad">${esc(x.connection || "disconnected")}</span>`);
  else if (x.maintenance) b.push(`<span class="badge b-info">Maintenance</span>`);
  for (const i of hostIssues(x)) b.push(`<span class="badge ${i.status === "red" ? "b-bad" : "b-warn"}">${esc(i.name)}</span>`);
  const local = v.datastores.filter(d => dsScope(d, v).kind === "host" && d.hosts[0] === x.name);
  const vms = v.vms.filter(m => m.host === x.name && !(v.hidden || []).includes(m.id));
  const netNow = lastOf(sr.net);
  const sub = [x.cluster ? `cluster ${x.cluster}` : "standalone", (x.version || "").replace(/^VMware /, ""), `${plural(vms.length, "VM")} · ${vms.filter(m => m.power === "poweredOn").length} on`].filter(Boolean).join(" · ");
  const hw = [x.model, x.cpu_model ? (x.sockets > 1 ? x.sockets + "× " : "") + x.cpu_model : "", x.cores ? x.cores + " cores" : ""].filter(Boolean).join(" · ");
  return hostPage({ lvl, icon: SERVER_IC, title: esc(shortName(x.name)), sub, badges: b.join(""), right,
    nums: [
      x.cpu_pct != null ? { k: "cpu", v: fmtPct(x.cpu_pct), sub: `CPU${x.cores ? ` · ${x.cores} cores` : ""}`, lv: level(x.cpu_pct, 80, 95) } : null,
      x.mem_pct != null ? { k: "mem", v: fmtPct(x.mem_pct), sub: `Memory · ${bytes(x.mem_total)}`, lv: level(x.mem_pct, 85, 95) } : null,
      netNow != null ? { k: "net", v: fmtNet(netNow), sub: "Network" } : null], series: sr, src: SRC_ESXI,
    storeLabel: "Datastores", stores: local.map(vcStore), storeNone: "Only shared storage", facts: hostFacts(x), hw,
    sections: `${BMC.section(x.name)}
    ${nicSection(nicRowsOf(x))}
    ${on.length ? `<div class="section"><div class="section-head">${secTitle("vm", `VMs on This Host <span class="sub">${on.length}</span>`)}</div>${vmLines(on, page)}</div>` : ""}` });
}
/* a cluster: its hosts' load together (CPU and memory averaged, network added up) */
function clusterSeries(hs) {
  const out = { cpu: new Map(), mem: new Map(), net: new Map() };
  for (const h of hs) {
    const s = vcSeries(h.id) || {};
    for (const k of ["cpu", "mem", "net"]) for (const [ts, v] of s[k] || []) { const e = out[k].get(ts) || [0, 0]; out[k].set(ts, [e[0] + v, e[1] + 1]); }
  }
  const pts = (k, avg) => [...out[k].entries()].sort((a, b) => a[0] - b[0]).map(([ts, [sum, n]]) => [ts, avg ? sum / n : sum]);
  return { cpu: { pts: pts("cpu", true) }, mem: { pts: pts("mem", true) }, net: { pts: pts("net", false) } };
}
function clusterCard(c, hs, ds, vmsIn, v, lvl, right) {
  const sr = clusterSeries(hs.filter(h => h.connection === "connected"));
  const live = hs.filter(h => h.cpu_pct != null);
  const avg = k => live.length ? live.reduce((a, h) => a + h[k], 0) / live.length : null;
  const memTot = hs.reduce((a, h) => a + (h.mem_total || 0), 0), cores = hs.reduce((a, h) => a + (h.cores || 0), 0);
  const cpuNow = avg("cpu_pct"), memNow = avg("mem_pct"), netNow = lastOf(sr.net);
  const issues = hs.reduce((n, h) => n + hostIssues(h).length + (h.connection !== "connected" ? 1 : 0), 0);
  const b = issues ? `<span class="badge ${lvl === "bad" ? "b-bad" : "b-warn"}">${plural(issues, "issue")}</span>` : "";
  return clusterPage({ lvl, title: esc(c.name), sub: `vSphere cluster · ${plural(hs.length, "host")} · ${plural(vmsIn.length, "VM")}`, badges: b, right,
    nums: [
      cpuNow != null ? { k: "cpu", v: fmtPct(cpuNow), sub: `CPU${cores ? ` · ${cores} cores` : ""}`, lv: level(cpuNow, 80, 95) } : null,
      memNow != null ? { k: "mem", v: fmtPct(memNow), sub: `Memory · ${bytes(memTot)}`, lv: level(memNow, 85, 95) } : null,
      netNow != null ? { k: "net", v: fmtNet(netNow), sub: "Network, all hosts" } : null], series: sr, src: SRC_ESXI,
    tilesLabel: "Hosts", tiles: hs.map(x => hostTile(x, v)), shared: ds.map(d => ({ ...vcStore(d),
      others: d.hosts.length < c.hosts.length ? ` · ${esc(d.hosts.map(shortName).join(", "))}` : "", title: `${d.name} · ${d.type} · on ${d.hosts.map(shortName).join(", ")}` })) });
}

/* each physical network card of a host: link speed, what it carries, and its last 24 hours */
const fmtSpeed = mb => mb >= 1000 ? `${mb % 1000 ? (mb / 1000).toFixed(1) : mb / 1000} GbE` : `${mb} Mb`;
function nicRowsOf(x) {
  const nics = x.nics || [];
  const ser = vcSeries(x.id) || {};
  return nics.map(n => {
    const pts = ser["nic:" + n.name] || [], down = !n.speed;
    const last = pts.length ? pts[pts.length - 1][1] : null, peak = pts.length ? Math.max(...pts.map(p => p[1])) : null;
    const pct = last != null && n.speed ? last / n.speed * 100 : null;
    const hot = peak != null && n.speed && peak / n.speed >= .8;
    const use = [n.switch, n.portgroups?.length ? n.portgroups.join(", ") : ""].filter(Boolean).join(" · ");
    let spark = "";
    if (pts.length > 1) {
      // a day once there is one; until then, the time collected so far (at least an hour)
      const now = Date.now() / 1000, since = Math.min(now - 3600, Math.max(hist?.since || now - 86400, pts[0][0])), span = now - since;
      const top = Math.max(peak * 1.1, 0.01);
      const segs = []; let cur = [];
      pts.forEach((p, i) => { if (i && p[0] - pts[i - 1][0] > 900) { segs.push(cur); cur = []; } cur.push(p); });
      segs.push(cur);
      const d = segs.map(sg => "M" + sg.map(p => `${((p[0] - since) / span * 100).toFixed(2)},${(20 - p[1] / top * 18).toFixed(2)}`).join("L")).join("");
      spark = `<svg class="nic-spark${hot ? " hot" : ""}" viewBox="0 0 100 20" preserveAspectRatio="none" aria-hidden="true"><path d="${d}" vector-effect="non-scaling-stroke"/></svg>`;
    } else if (!down) spark = `<span class="nic-spark nic-wait">collecting</span>`;
    const title = [`${n.name}${n.driver ? ` (${n.driver})` : ""}${n.mac ? ` · ${n.mac}` : ""}`,
      down ? "No link" : `Link ${fmtSpeed(n.speed)}`, use ? `Carries: ${use}` : "",
      peak != null ? `Peak in the last ${pts.length && Date.now() / 1000 - pts[0][0] < 82800 ? `${Math.max(1, Math.round((Date.now() / 1000 - pts[0][0]) / 3600))} h (collecting)` : "24 hours"}: ${fmtNet(peak)}${n.speed ? ` (${Math.round(peak / n.speed * 100)}% of the link)` : ""}` : ""].filter(Boolean).join("\n");
    return { name: n.name, down, speed: down ? "down" : fmtSpeed(n.speed), use: use || (down ? "" : "not on a switch"), spark, hot,
      value: `${last != null ? fmtNet(last) : down ? "" : "—"}${pct != null && pct >= 1 ? `<small>${Math.round(pct)}%</small>` : ""}`, title };
  });
}
const CHEV_R = `<svg class="m-chev" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>`;
let phoneDetail = null;     // what a phone shows on its own page: a VM (host, or "vc:<id>"), "ups", "cl:", "esx:" or "tn:" key
function phoneDetailPage(now) {
  const key = phoneDetail, vc = key.startsWith("vc:");
  const svp = svPhonePage(key);           // UPS, clusters, ESXi hosts, TrueNAS
  if (svp !== undefined) return svp;
  const h = vc ? null : (data?.hosts || []).find(x => x.host === key);
  const m = vc ? (vs()?.vms || []).find(x => "vc:" + x.id === key) : null;
  if (!h && !m) return null;
  const html = h ? card(h, "", now) : vcCard(m, (vs()?.hidden || []).includes(m.id));
  $("mob-title").textContent = h ? (h.name || h.host) : m.name;
  return `<button type="button" class="m-back" data-m-back>‹ Servers</button><div class="grid m-open-card m-detail-card">${html}</div>`;
}
function vcOnly() {
  const v = vs();
  if (!v?.ok) return [];
  const linked = new Set([...vsMap.values()].map(m => m.id));
  return v.vms.filter(m => !linked.has(m.id));
}
/* a VM known only from vCenter: what vCenter knows, and a button to connect its OS */
/* dash: a VM set up on the dashboard that vCenter says is off, drawn the same way, with its own name and
   footer ({h, name, foot, strip}) */
function vcCard(m, hidden, dash) {
  const b = [];
  if (snapBadge(m.id)) b.push(snapBadge(m.id));
  if (pwBadge(m.id)) b.push(pwBadge(m.id));
  else if (m.power !== "poweredOn") b.push(`<span class="badge ${m.power === "suspended" ? "b-info" : "b-muted"}">${esc(POWER[m.power] || m.power)}</span>`);
  if (oldSnap(m)) b.push(`<span class="badge b-warn" title="${esc(snapText(m))}">Old snapshot</span>`);
  else if (m.snapshots?.length) b.push(`<span class="badge b-muted" title="${esc(snapText(m))}">${plural(m.snapshots.length, "snapshot")}</span>`);
  if (m.power === "poweredOn" && m.tools !== "guestToolsRunning") b.push(`<span class="badge b-warn">Tools ${esc(TOOLS[m.tools] || "not running")}</span>`);
  for (const a of m.alarms || []) b.push(`<span class="badge ${a.status === "red" ? "b-bad" : "b-warn"}">${esc(a.name)}</span>`);
  const sub = [m.hostname || (m.ips || [])[0], m.guest_os, "on " + shortName(m.host), m.uptime ? "up " + dur(m.uptime) : ""].filter(Boolean);
  const cls = m.alarms?.some(a => a.status === "red") ? "down"
    : oldSnap(m) || m.alarms?.length || (m.power === "poweredOn" && m.tools !== "guestToolsRunning") ? "attention"
    : m.power !== "poweredOn" ? "vc-off" : "";
  const TOOLV = { guestToolsCurrent: "current", guestToolsSupportedOld: "older, still supported", guestToolsNeedUpgrade: "upgrade available",
                  guestToolsUnmanaged: "OS-managed (open-vm-tools)", guestToolsNotInstalled: "not installed", guestToolsTooOld: "too old", guestToolsBlacklisted: "blocked" };
  const sr = dash ? histFor(dash.h) : histForVm(m), on = m.power === "poweredOn", netNow = lastOf(sr.net);
  return vmPage({ cls: cls + (hidden ? " is-hidden" : ""), dot: m.power, dotTitle: `${POWER[m.power] || m.power} in vCenter`, name: dash ? dash.name : esc(m.name),
    sub: sub.join(" · "), badges: b.join(""), strip: dash ? dash.strip : "", series: sr, src: SRC_ESXI,
    buttons: `<button class="ghost sm" data-power="${esc(m.id)}"${apiOk ? "" : " disabled"} title="Power on, restart, shut down, reset or power off, through vCenter">Power</button>
        <button class="ghost sm" data-snaps="${esc(m.id)}"${apiOk ? "" : " disabled"} title="Take or delete snapshots, through vCenter">Snapshots</button>
        ${dash ? "" : `<button class="sm" data-vs-connect="${esc(m.id)}"${m.power === "poweredOn" && apiOk ? "" : " disabled"}
          title="${m.power === "poweredOn" ? "Set it up on the dashboard (Add VM, filled in from vCenter) for updates, health and more" : "Power it on first"}">Connect OS</button>
        <button class="ghost sm" data-vs-hide="${esc(m.id)}" data-hidden="${hidden ? 0 : 1}" title="${hidden ? "Show it again" : "Don't show this VM"}">${hidden ? "Unhide" : "Hide"}</button>`}`,
    nums: on ? [
      m.cpu_pct != null ? { k: "cpu", v: fmtPct(m.cpu_pct), sub: `CPU · ${m.cpus} vCPU`, lv: level(m.cpu_pct, 80, 95) } : null,
      (m.mem_pct ?? lastOf(sr.mem)) != null ? { k: "mem", v: fmtPct(m.mem_pct ?? lastOf(sr.mem)), sub: `Memory · ${bytes((m.mem_mb || 0) * 1048576)}`, lv: level(m.mem_pct ?? lastOf(sr.mem), 85, 95) } : null,
      netNow != null ? { k: "net", v: fmtNet(netNow), sub: "Network" } : null] : null,
    facts: `<dl class="facts">
      <dt>Power</dt><dd>${esc(POWER[m.power] || m.power)}${m.uptime ? " · up " + esc(dur(m.uptime)) : ""}</dd>
      <dt>Host</dt><dd>${esc(shortName(m.host))}</dd>
      <dt>Guest OS</dt><dd>${esc(m.guest_os || "—")}</dd>
      <dt>Hostname</dt><dd>${esc(m.hostname || "—")}</dd>
      <dt>IP</dt><dd>${esc((m.ips || []).join(", ") || "—")}</dd>
      <dt>Size</dt><dd>${m.cpus} vCPU · ${bytes((m.mem_mb || 0) * 1048576)} RAM${m.storage ? " · " + bytes(m.storage) + " on disk" : ""}</dd>
      <dt>VMware Tools</dt><dd>${esc(TOOLS[m.tools] || m.tools || "—")}${m.tools_version ? " · " + esc(TOOLV[m.tools_version] || m.tools_version) : ""}</dd>
      <dt>Snapshots</dt><dd${oldSnap(m) ? ' class="warn-t"' : ""}>${m.snapshots?.length ? m.snapshots.map(sn => `${esc(sn.name)} <span class="sub">(${esc(ago(sn.created))})</span>`).join(", ") : "none"}</dd>
      ${m.alarms?.length ? `<dt>Alarms</dt><dd>${alarmText(m.alarms)}</dd>` : ""}
      ${VEEAM.vmFact([m.name, shortName(m.hostname)])}
    </dl>`,
    after: (px => px ? `<div class="card-body vc2-body">${px}</div>` : "")(PLEX.vmSection(["vc:" + m.id], secTitle)),
    foot: dash ? dash.foot : "" });
}

