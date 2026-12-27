/* HomeLab Manager: the Servers tab's data and actions. Loads status, jobs and the 24-hour
   history; draws a VM's card (Linux or Windows, Docker, updates, graphs), a vCenter-only VM's card
   and the ESXi host tiles; runs updates, reboots and setup; VM settings. servers.js lays out the
   page (the lists, Health, the right side) from these. Registers itself with the shell in core.js. */
"use strict";
let statusTimer = null, tickTimer = null;

const STATUS_REFRESH_MS = 60_000;
const STALE_AFTER_S = 2 * 3600;
const ACTION_LABEL = {
  "upgrade": "Update packages", "upgrade-reboot": "Update + reboot if needed",
  "refresh": "Refresh package lists", "reboot": "Reboot",
  "setup": "Add VM", "docker-update": "Update containers", "docker-restart": "Restart containers",
  "apply-defaults": "Apply default settings",
};
let data = null, jobs = [], collecting = false, prevActive = new Set(), apiOk = true;
const justDone = new Map();     // job id -> when this page saw it finish (for the green fade)
const OK_SHOW_MS = 7000;        // how long a success strip stays before fading out
const FAIL_SHOW_S = 6 * 3600;   // failed jobs stay on the card (until dismissed) for this long
let dismissed = new Set();
try { dismissed = new Set(JSON.parse(localStorage.getItem("homelabmgr-dismissed") || "[]")); } catch {}
function dismiss(id) {
  dismissed.add(id);
  try { localStorage.setItem("homelabmgr-dismissed", JSON.stringify([...dismissed].slice(-200))); } catch {}
  render();
}
let modalJob = null, modalOffset = 0, modalTimer = null;
const openSections = new Map();   // remembers which lists (packages, containers) are open across redraws
// Any <details data-key> anywhere (Servers tab, phone pages, Monitoring…) records its state the moment it's
// opened or closed, so a redraw from any code path draws it the same way (toggle doesn't bubble: capture it)
document.addEventListener("toggle", e => {
  const d = e.target;
  if (d instanceof HTMLDetailsElement && d.dataset.key && d.isConnected) openSections.set(d.dataset.key, d.open);
}, true);

const isActive = j => j.phase === "running" || j.phase === "waiting";
const runningJob = host => jobs.find(j => j.host === host && isActive(j));
/* The job whose progress/result the card should show, if any. */
function stripJob(host) {
  const now = Date.now() / 1000;
  for (const j of jobs.filter(j => j.host === host)) {           // newest first
    if (isActive(j)) return j;
    if (dismissed.has(j.id)) return null;
    if (j.status === "failed" && now - (j.finished || j.started) < FAIL_SHOW_S) return j;
    if (j.status === "ok" && justDone.has(j.id) && Date.now() - justDone.get(j.id) < OK_SHOW_MS) return j;
    return null;   // only ever look at the newest job for a host
  }
  return null;
}
const RUN_TITLE = {
  "upgrade": "Updating packages", "upgrade-reboot": "Updating packages", "refresh": "Refreshing package lists",
  "reboot": "Rebooting", "setup": "Setting up", "docker-update": "Updating", "docker-restart": "Restarting",
  "apply-defaults": "Applying default settings",
};
function strip(j) {
  if (!j) return "";
  const id = esc(j.id);
  const cs = j.containers ? " " + (j.containers.length === 1 ? j.containers[0] : `${j.containers.length} containers`) : "";
  const log = `<button class="ghost" data-job="${id}">Log</button>`;
  if (j.phase === "running")
    return `<div class="strip s-run"><span class="ic"><span class="spin"></span></span>
      <span class="txt"><span class="t1">${esc(RUN_TITLE[j.action] || j.action)}${esc(cs)}…</span>
      <span class="t2">${esc(j.last_line || "")}</span></span><span class="acts">${log}</span></div>`;
  if (j.phase === "waiting")
    return `<div class="strip s-wait"><span class="ic"><span class="spin"></span></span>
      <span class="txt"><span class="t1">Rebooting · waiting for ${esc(dn(j.host))} to come back…</span>
      <span class="t2">checking every few seconds</span></span><span class="acts">${log}</span></div>`;
  if (j.status === "ok") {
    const age = (Date.now() - (justDone.get(j.id) || Date.now())) / 1000;
    return `<div class="strip s-ok" style="animation-delay:-${age.toFixed(2)}s"><span class="ic">✓</span>
      <span class="txt"><span class="t1">${esc(j.summary || "Done")}</span></span><span class="acts">${log}</span></div>`;
  }
  return `<div class="strip s-fail"><span class="ic">✕</span>
    <span class="txt"><span class="t1">${esc(RUN_TITLE[j.action] || j.action)}${esc(cs)} failed</span>
    <span class="t2" title="${esc(j.summary || "")}">${esc(j.summary || "")}</span></span>
    <span class="acts">${log}<button class="ghost" data-dismiss="${id}" title="Dismiss">✕</button></span></div>`;
}
/* ---------- derived health ---------- */
function health(h) {
  const d = h.docker || {};
  const cs = d.containers || [];
  const memPct = h.mem?.total ? 100 * (1 - h.mem.available / h.mem.total) : 0;
  const worstDisk = Math.max(0, ...(h.disks || []).filter(x => !x.net).map(x => x.pct));   // shares: the NAS warns about its own space
  const contUpdates = cs.filter(c => c.update_status === "update" || (c.update_status === "recreate" && c.compose_project));
  const stopped = cs.filter(c => c.state !== "running" && c.state !== "created");
  const unhealthy = cs.filter(c => c.health === "unhealthy");
  return { memPct, worstDisk, contUpdates, stopped, unhealthy, cs, d,
           loadPct: h.cpus ? 100 * (h.load?.[0] || 0) / h.cpus : 0 };
}
function score(h) {
  if (vsOff(h) || booting(h)) return 10;   // powered off on purpose, or starting: not urgent
  if (!h.ok) return 1e7;
  const x = health(h);
  return (h.failed_units?.length ? 5e5 : 0) + (x.worstDisk >= 90 ? 4e5 : x.worstDisk >= 80 ? 1e5 : 0)
       + h.security * 1000 + (h.reboot_required ? 600 : 0) + x.contUpdates.length * 50
       + x.unhealthy.length * 300 + h.total;
}
const level = (pct, w = 80, b = 90) => pct >= b ? "bad" : pct >= w ? "warn" : "";

async function startJob(path, body, { confirm } = {}) {
  if (confirm && !(await ask(confirm))) return null;
  try {
    const { job } = await api(path, body);
    jobs.unshift(job); render();
    pollJobs();
    return job;
  } catch (e) { toast(`${body.host || ""}: ${e.message}`, true); return null; }
}
const hostData = host => (data?.hosts || []).find(h => h.host === host) || {};
function aptConfirm(host, action) {
  const h = hostData(host), H = `<b>${esc(dn(host))}</b>`;
  const selfNote = isSelf(host)
    ? `<p class="c-warn">This is the VM the dashboard runs on, so this page will be unavailable for a minute or two while it restarts.</p>` : "";
  const pk = h.total ? `${plural(h.total, "package update")}${h.security ? ` (${h.security} security)` : ""}` : "any available updates";
  switch (action) {
    case "refresh": return null;   // harmless: just apt update
    case "upgrade": return { title: `Update Packages on ${dn(host)}?`, ok: "Update",
      html: `<p>Installs ${pk} on ${H}. Services may restart, but the VM won't reboot.</p>` };
    case "upgrade-reboot": return { title: `Update and Reboot ${dn(host)}?`, ok: "Update + reboot",
      html: `<p>Installs ${pk} on ${H}, then reboots it if an update needs that (for example a new kernel).</p>${selfNote}` };
    case "reboot": return { title: `Reboot ${dn(host)}?`, ok: "Reboot", danger: true,
      html: `<p>${H} restarts in about 10 seconds. Anything running on it will be unavailable until it's back up.</p>${selfNote}` };
  }
}
const aptAction = (host, action, confirmFirst = true) =>
  startJob("/api/action", { host, action }, { confirm: confirmFirst && aptConfirm(host, action) });

function dockerConfirm(host, action, names) {
  const cs = (hostData(host).docker?.containers || []).filter(c => names.includes(c.name));
  const one = names.length === 1;
  const what = one ? `<b>${esc(names[0])}</b>` : plural(names.length, "container");
  const list = one ? "" : `<ul>${names.map(n => `<li>${esc(n)}</li>`).join("")}</ul>`;
  if (action === "restart")
    return { title: `Restart ${one ? names[0] : plural(names.length, "container")}?`, ok: "Restart",
             html: `<p>Restarts ${what} on <b>${esc(dn(host))}</b>. It'll be down for a few seconds.</p>${list}` };
  const standalone = cs.filter(c => !c.compose_project).map(c => c.name);
  return { title: `Update ${one ? names[0] : plural(names.length, "container")}?`, ok: "Update",
    html: `<p>Pulls the newest image and recreates ${what} on <b>${esc(dn(host))}</b>. Expect a short interruption.</p>${list}`
      + (standalone.length ? `<p class="c-warn">${esc(standalone.join(", "))} ${standalone.length === 1 ? "was" : "were"} started with plain
         <i>docker run</i>, so the new image will only be downloaded. Recreate ${standalone.length === 1 ? "it" : "them"} yourself to use it.</p>` : "") };
}
const dockerAction = (host, action, containers, confirmFirst = true) =>
  startJob("/api/docker", { host, action, containers }, { confirm: confirmFirst && dockerConfirm(host, action, containers) });

async function updateAll() {
  const targets = (data?.hosts || []).filter(h => h.ok && h.total > 0 && !isWin(h) && !runningJob(h.host));
  if (!targets.length) return toast("No Linux VMs have pending package updates.");
  const ok = await ask({ title: `Update Packages on ${plural(targets.length, "VM")}?`, ok: "Update all",
    html: `<ul>${targets.map(h => `<li><b>${esc(dn(h.host))}</b> · ${plural(h.total, "update")}${h.security ? ` <span class="c-warn">(${h.security} security)</span>` : ""}</li>`).join("")}</ul>
           <p>Nothing will be rebooted. Use <i>Update + reboot</i> on a VM's page when it needs it.</p>` });
  if (!ok) return;
  for (const h of targets) await startJob("/api/action", { host: h.host, action: "upgrade" });
  toast(`Started package updates on ${targets.length} VM${targets.length === 1 ? "" : "s"}.`);
}
async function recheck(host) {
  try {
    await api("/api/recheck", host ? { host } : {});
    if (!host) collecting = true;
    toast(host ? `Rechecking ${host}…` : "Rechecking all VMs…");
    setTimeout(loadStatus, host ? 5000 : 10000);
    setTimeout(pollJobs, 1000); render();
  } catch (e) { toast(e.message, true); }
}
/* ---------- names, defaults, credentials ---------- */
const dnsDefaults = () => [settings.dns_primary, settings.dns_secondary].filter(Boolean);
const dn = host => hostData(host).name || host;               // what to call a VM in messages
const isWin = h => h?.os_family === "windows";
/* OS logos (images you supplied, embedded so they need no extra files) */
const OS_ICONS = {
  windows: `<img alt="" src="data:image/png;base64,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">`,
  linux: `<img alt="" src="data:image/png;base64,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">`,
};
const osOf = h => isWin(h) ? "windows" : "linux";
const osIcon = os => `<span class="os-ico os-${os}" title="${os === "windows" ? "Windows" : "Linux"}">${OS_ICONS[os]}</span>`;
document.querySelectorAll("[data-osi]").forEach(e => { e.innerHTML = OS_ICONS[e.dataset.osi]; e.classList.add("os-" + e.dataset.osi); });
const credLabel = c => (c.os === "windows" && c.domain ? `${c.username}@${c.domain}` : c.username);
/* Windows names its timezones differently; map the common IANA ones so they can be compared */
const WIN_TZ = {
  "America/New_York": "Eastern Standard Time", "America/Detroit": "Eastern Standard Time",
  "America/Indiana/Indianapolis": "US Eastern Standard Time", "America/Chicago": "Central Standard Time",
  "America/Denver": "Mountain Standard Time", "America/Phoenix": "US Mountain Standard Time",
  "America/Los_Angeles": "Pacific Standard Time", "America/Anchorage": "Alaskan Standard Time",
  "Pacific/Honolulu": "Hawaiian Standard Time", "America/Halifax": "Atlantic Standard Time",
  "America/Toronto": "Eastern Standard Time", "America/Vancouver": "Pacific Standard Time",
  "Etc/UTC": "UTC", "UTC": "UTC", "Europe/London": "GMT Standard Time", "Europe/Dublin": "GMT Standard Time",
  "Europe/Berlin": "W. Europe Standard Time", "Europe/Amsterdam": "W. Europe Standard Time",
  "Europe/Paris": "Romance Standard Time", "Europe/Madrid": "Romance Standard Time",
  "Australia/Sydney": "AUS Eastern Standard Time", "Asia/Tokyo": "Tokyo Standard Time",
};
/* Same NTP servers (any order), counting a name and an address it resolves to as the same server
   (mirrors store.same_servers; the collector resolves the names into status.json's "names") */
function sameServers(have, want) {
  const ids = x => new Set([x.toLowerCase(), ...(data?.names?.[x.toLowerCase()] || [])]);
  const meets = (a, b) => [...ids(a)].some(i => ids(b).has(i));
  return have.every(a => want.some(b => meets(a, b))) && want.every(b => have.some(a => meets(a, b)));
}
function timeDiffs(h) {                                         // mirrors store.differs()
  const out = [], win = isWin(h);
  if (settings.timezone && h.timezone) {
    const want = win ? WIN_TZ[settings.timezone] : settings.timezone;
    if (want && h.timezone !== want) out.push("timezone");
  }
  if (settings.ntp_servers.length && !h.container && !sameServers(h.ntp_servers || [], settings.ntp_servers)
      && !(win && h.ntp_source === "domain")) out.push("ntp");   // domain members sync from the DC; a container uses its host's clock
  if (dnsDefaults().length && !(win && h.is_dc) &&
      (h.dns_servers || []).join(" ") !== dnsDefaults().join(" ")) out.push("dns");   // order matters
  return out;
}
const hasDefaults = () => !!(settings.timezone || settings.ntp_servers.length || dnsDefaults().length);
const DIFF_WORD = { timezone: "timezone", ntp: "NTP server", dns: "DNS servers" };
/* "timezone America/New_York, NTP 192.168.1.1 and DNS 192.168.1.1 192.168.1.2" */
function defaultsHtml(only) {
  const parts = [];
  if (settings.timezone && (!only || only.includes("timezone"))) parts.push(`timezone <b>${esc(settings.timezone)}</b>`);
  if (settings.ntp_servers.length && (!only || only.includes("ntp"))) parts.push(`NTP <b>${esc(settings.ntp_servers.join(" "))}</b>`);
  if (dnsDefaults().length && (!only || only.includes("dns"))) parts.push(`DNS <b>${esc(dnsDefaults().join(", "))}</b>`);
  return parts.length > 1 ? parts.slice(0, -1).join(", ") + " and " + parts[parts.length - 1] : parts[0] || "";
}
/* Can the dashboard apply these differences, or does the VM need Re-run setup first? */
function applyability(h) {
  const d = timeDiffs(h);
  if (isWin(h)) return { d, can: false, needSetup: false, windows: true };
  return { d, can: d.length > 0 && !h.setup_outdated, needSetup: d.length > 0 && !!h.setup_outdated };
}
function openVmSettings() {
  $("s-tz").value = settings.timezone; $("s-ntp").value = settings.ntp_servers.join(" ");
  $("s-dns1").value = settings.dns_primary; $("s-dns2").value = settings.dns_secondary; $("s-taskfolder").value = settings.win_task_folder || "\\Custom\\";
  if (!$("tz-list").childElementCount) $("tz-list").innerHTML = timezones.map(z => `<option value="${esc(z)}">`).join("");
  renderSettingsExtras();
}
function renderSettingsExtras() {
  loadVcenter(); UPS.loadConf(); TN.loadConf(); BMC.loadConf(); MAIL.load(); PLEX.loadConf(); PVE.loadConf(); VEEAM.loadConf(); integHeads();
  toggleCredOs();
  const hosts = (data?.hosts || []).filter(h => h.ok);
  const diff = hosts.filter(h => timeDiffs(h).length);
  $("s-differ").textContent = !hasDefaults() ? "No defaults set yet."
    : diff.length ? `${plural(diff.length, "VM")} differ${diff.length === 1 ? "s" : ""}: ${diff.map(h => dn(h.host)).join(", ")}`
    : "All VMs match these defaults.";
  $("s-apply-all").disabled = !diff.length;
  [$("s-differ-b").textContent, $("s-differ-b").className] = !hasDefaults() ? ["Not Set", "badge b-muted"]
    : diff.length ? [`${diff.length} Differ${diff.length === 1 ? "s" : ""}`, "badge b-warn"] : ["All Match", "badge b-ok"];
  $("c-count").textContent = creds.length ? `${creds.length} Saved` : "";
  $("c-list").innerHTML = creds.length ? creds.map(c => `<li><span>${osIcon(c.os || "linux")}<b>${esc(c.name)}</b> <span class="sub">· ${esc(credLabel(c))}${c.separate_sudo ? " · separate sudo password" : ""}</span></span>
      <button class="ghost sm danger" data-delcred="${esc(c.id)}">Delete</button></li>`).join("")
    : `<li class="empty">No saved credentials yet.</li>`;
}
async function saveSettings() {
  try {
    const r = await api("/api/settings", { timezone: $("s-tz").value.trim(), ntp_servers: $("s-ntp").value,
                                           dns_primary: $("s-dns1").value.trim(), dns_secondary: $("s-dns2").value.trim(), win_task_folder: $("s-taskfolder").value.trim(),
 });
    settings = r; toast("Default settings saved."); renderSettingsExtras(); render();
  } catch (e) { toast(e.message, true); }
}
async function applyAll() {
  const diff = (data?.hosts || []).filter(h => h.ok && timeDiffs(h).length && !runningJob(h.host));
  const ready = diff.filter(h => applyability(h).can), old = diff.filter(h => applyability(h).needSetup);
  if (!ready.length) return toast(old.length ? "Those VMs need Re-run setup first (on their pages)." : "Nothing to apply.", true);
  const ok = await ask({ title: `Apply Default Settings to ${plural(ready.length, "VM")}?`, ok: "Apply",
    html: `<p>Sets whichever of ${defaultsHtml()} differ on:</p>
      <ul>${ready.map(h => `<li>${esc(dn(h.host))} <span class="sub">· ${esc(applyability(h).d.map(x => DIFF_WORD[x]).join(", "))}</span></li>`).join("")}</ul>
      ${old.length ? `<p class="c-warn">Skipping ${esc(old.map(h => dn(h.host)).join(", "))}: re-run setup on ${old.length === 1 ? "it" : "them"} first.</p>` : ""}` });
  if (!ok) return;
  showDashboard();
  for (const h of ready) await startJob("/api/apply-defaults", { host: h.host });
}
let vconf = {};
/* Settings → Integrations: each integration's icon, and its "Connected" / "Not set up" badge, which
   follows its form (a Disconnect button shows once it's set up; TrueNAS counts its servers) */
let integWatch = null;
function integHeads() {
  if (integWatch) return;
  document.querySelectorAll(".integ [data-svi]").forEach(e => { e.innerHTML = svIcon(e.dataset.svi, 16); });
  const sec = document.querySelector('.settings section[data-tab="integrations"]');
  const mark = () => {
    const set = (k, on, txt) => {      // only when it changes: writing it is itself a change the observer sees
      const b = $("integ-st-" + k), cls = `badge integ-st ${on ? "b-ok" : "b-muted"}`, t = on ? txt || "Connected" : "Not set up";
      if (b.className !== cls) b.className = cls;
      if (b.textContent !== t) b.textContent = t;
    };
    for (const [k, btn] of [["vcenter", "v-remove"], ["dc", "di-dc-remove"], ["unifi", "di-u-remove"], ["ups", "ups-remove"], ["veeam", "vb-remove"]]) set(k, !$(btn).hidden);
    const n = $("tn-list").querySelectorAll(".tn-conf").length;
    set("truenas", n > 0, plural(n, "server"));
    const nb = $("bmc-list").querySelectorAll(".tn-conf").length;
    set("bmc", nb > 0, plural(nb, "server"));
  };
  integWatch = new MutationObserver(mark);
  integWatch.observe(sec, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden"] });
  mark();
}

async function loadVcenter() {
  try { vconf = await api("/api/vsphere"); } catch { vconf = {}; }
  $("v-url").value = vconf.url || ""; $("v-user").value = vconf.username || ""; $("v-pass").value = "";
  $("v-pass").placeholder = vconf.has_password ? "(saved; leave blank to keep)" : "";
  $("v-verify").checked = vconf.verify !== false; $("v-days").value = vconf.snapshot_days || 7;
  $("v-ca").value = ""; $("v-ca").placeholder = vconf.has_ca ? "(a CA certificate is saved; paste a new one to replace it)" : "-----BEGIN CERTIFICATE-----";
  $("v-ca-state").textContent = vconf.has_ca ? "· saved" : "";
  $("v-remove").hidden = !vconf.configured;
  $("v-msg").textContent = vconf.configured ? "" : "Not connected.";
}
function vcenterBody() {
  const b = { url: $("v-url").value.trim(), username: $("v-user").value.trim(), password: $("v-pass").value,
              verify: $("v-verify").checked, snapshot_days: +$("v-days").value || 7 };
  if ($("v-ca").value.trim()) b.ca_pem = $("v-ca").value.trim();
  return b;
}
async function vcenterSave(testOnly) {
  const btn = $(testOnly ? "v-test" : "v-save");
  btn.disabled = true; $("v-msg").textContent = testOnly ? "Testing…" : "Connecting…";
  try {
    const r = await api(testOnly ? "/api/vsphere/test" : "/api/vsphere/config", vcenterBody());
    const what = `${esc(r.vcenter || "vCenter")}: ${plural(r.hosts, "host")}, ${plural(r.vms, "VM")}`;
    if (testOnly) { $("v-msg").innerHTML = `<span class="good">✓ Connected.</span> ${what}`; return; }
    $("v-msg").innerHTML = `<span class="good">✓ Saved.</span> ${what}. Loading it onto the dashboard…`;
    await loadVcenter(); $("v-msg").innerHTML = `<span class="good">✓ Saved.</span> ${what}.`;
    setTimeout(loadStatus, 4000); setTimeout(loadStatus, 12000);
  } catch (e) { $("v-msg").innerHTML = `<span class="bad-t">${esc(e.message)}</span>`; }
  finally { btn.disabled = false; }
}
async function vcenterRemove() {
  if (!(await ask({ title: "Disconnect vCenter?", ok: "Disconnect", danger: true,
        html: "<p>The ESXi hosts, clusters and vCenter-only VMs disappear from the Servers tab, and the saved vCenter login is deleted. Nothing changes in vCenter.</p>" }))) return;
  try { await api("/api/vsphere/remove", {}); await loadVcenter(); loadStatus(); toast("vCenter disconnected."); }
  catch (e) { toast(e.message, true); }
}
async function vsRecheck(btn) {
  btn.disabled = true; btn.textContent = "Checking…";
  try { const r = await api("/api/vsphere/recheck", {}); if (!r.ok) toast(r.error || "vCenter check failed", true); }
  catch (e) { toast(e.message, true); }
  await loadStatus();
}
async function vsHide(id, hide) {
  try {
    const r = await api("/api/vsphere/hide", { id, hidden: hide });
    if (data?.vsphere) data.vsphere.hidden = r.hidden;
    render();
    toast(hide ? "Hidden. “Show hidden” brings it back." : "Shown again.");
  } catch (e) { toast(e.message, true); }
}
async function addCred() {
  try {
    const win = credOs() === "windows";
    const r = await api("/api/credentials", { name: $("c-name").value, username: $("c-user").value.trim(),
                                              password: $("c-pass").value, sudo_password: win ? "" : $("c-sudo").value,
                                              os: credOs(), domain: win ? $("c-domain").value.trim() : "" });
    creds = r.credentials; ["c-name", "c-user", "c-pass", "c-sudo", "c-domain"].forEach(id => $(id).value = "");
    toast("Credentials saved."); renderSettingsExtras();
  } catch (e) { toast(e.message, true); }
}
const credOs = () => document.querySelector('input[name="c-os"]:checked').value;
function toggleCredOs() {
  const win = credOs() === "windows";
  $("c-domain-row").hidden = !win; $("c-sudo-row").hidden = win;
}
async function delCred(id) {
  const c = creds.find(x => x.id === id);
  if (!(await ask({ title: `Delete "${c?.name}"?`, ok: "Delete", danger: true,
        html: "<p>VMs you've already added keep working. You'd just need to type the login again next time.</p>" }))) return;
  try { creds = (await api("/api/credentials/delete", { id })).credentials; renderSettingsExtras(); }
  catch (e) { toast(e.message, true); }
}

let renameHost = null;
function openRename(host) {
  renameHost = host;
  $("r-title").textContent = `Rename ${host}`;
  $("r-name").value = hostData(host).name || "";
  openModal("rename-modal"); setTimeout(() => $("r-name").select(), 0);
}
async function submitRename(ev) {
  ev.preventDefault();
  try {
    await api("/api/hosts/rename", { host: renameHost, name: $("r-name").value.trim() });
    const h = hostData(renameHost); h.name = $("r-name").value.trim();
    closeModalId("rename-modal"); render();
  } catch (e) { toast(e.message, true); }
}

/* ---------- add VM / re-run setup (same dialog) ---------- */
let addMode = "add", setupHost = null;
const addOs = () => addMode === "setup" ? osOf(hostData(setupHost))
  : document.querySelector('input[name="f-os"]:checked').value;
function fillCredSelect() {
  const os = addOs();
  $("f-cred").innerHTML = creds.filter(c => (c.os || "linux") === os)
      .map(c => `<option value="${esc(c.id)}">${esc(c.name)} (${esc(credLabel(c))})</option>`).join("")
    + `<option value="">Type a username and password…</option>`;
  toggleCred();
}
function updateAddOs() {
  const win = addOs() === "windows", host = addMode === "setup" ? setupHost : null;
  $("f-domain-row").hidden = !win; $("f-sudo-row").hidden = win;
  $("f-user-label").textContent = win ? "Username" : "SSH username on that VM";
  $("note-linux").hidden = win; $("note-win").hidden = !win;
  $("windows-prep").hidden = !win || !!host; $("manual-setup").hidden = win;
  $("f-skip-row").hidden = win; if (win) $("f-skip").checked = false;
  $("f-host").placeholder = "server.example.lan";
  $("f-name").placeholder = "Example server";
  fillCredSelect(); toggleSkip();
}
function toggleCred() { $("cred-new").hidden = !!$("f-cred").value; }
async function openAdd(host = null, pre = null) {
  addMode = host ? "setup" : "add"; setupHost = host;
  const base = location.origin + location.pathname.replace(/[^/]*$/, "");
  $("setup-cmd").textContent = "…";
  api("/api/setup-link").then(({ path }) => {
    $("setup-cmd").textContent = `curl -fsSL "${base}${path}" -o homelabmgr-setup.sh && sudo bash homelabmgr-setup.sh`;
    $("see-setup").href = base + path;
  }).catch(() => { $("setup-cmd").textContent = "Couldn't get a setup link."; });
  $("add-form").reset(); $("f-port").value = 22;
  await loadSettings();
  $("add-title").textContent = host ? `Re-run Setup on ${dn(host)}` : "Add a VM";
  $("add-only").hidden = !!host;
  if (pre) {    // "Connect OS" on a VM found in vCenter
    $("f-host").value = pre.host || ""; $("f-name").value = pre.name || "";
    document.querySelector(`input[name="f-os"][value="${pre.os === "windows" ? "windows" : "linux"}"]`).checked = true;
  }
  updateAddOs();
  openModal("add-modal");
  (host ? $("f-cred") : pre?.host ? ($("f-cred").value ? $("f-submit") : $("f-user")) : $("f-host")).focus();
}
/* Add VM, filled in from what vCenter knows about the VM */
function connectOs(id) {
  const m = (vs()?.vms || []).find(x => x.id === id);
  if (!m) return;
  const self = (data?.hosts || []).find(h => h.self)?.host || "";
  const domain = self.includes(".") ? self.slice(self.indexOf(".") + 1) : "";
  const hn = (m.hostname || "").toLowerCase();
  const host = hn.includes(".") ? hn : hn && domain ? `${hn}.${domain}` : (m.ips || [])[0] || hn;
  openAdd(null, { host, name: m.name, os: /windows/i.test(m.guest_os) ? "windows" : "linux" });
}
function toggleSkip() {
  const skip = addMode === "add" && $("f-skip").checked;
  $("cred-fields").hidden = skip;
  $("f-submit").textContent = addMode === "setup" ? "Re-run setup" : skip ? "Add" : "Add and set up";
}
async function submitAdd(ev) {
  ev.preventDefault();
  const useSaved = !!$("f-cred").value;
  const win = addOs() === "windows";
  const body = { credential_id: $("f-cred").value || undefined, os: addOs() };
  if (!useSaved) {
    Object.assign(body, { username: $("f-user").value.trim(), password: $("f-pass").value,
                          sudo_password: win ? "" : $("f-sudo").value, domain: win ? $("f-domain").value.trim() : "" });
    if ($("f-save").checked) body.save_as = $("f-save-name").value.trim();
  }
  if (addMode === "add") {
    Object.assign(body, { host: $("f-host").value.trim(), port: Number($("f-port").value) || 22,
                          name: $("f-name").value.trim(), skip_setup: $("f-skip").checked });
    if (!body.host) return toast("Enter a hostname or IP.", true);
  } else body.host = setupHost;
  const needCreds = !(addMode === "add" && body.skip_setup);
  if (needCreds && !useSaved && (!body.username || !body.password)) return toast("Enter your SSH username and password.", true);
  $("f-submit").disabled = true;
  try {
    const { job } = await api(addMode === "add" ? "/api/hosts" : "/api/hosts/setup", body);
    $("f-pass").value = $("f-sudo").value = "";
    closeModalId("add-modal");
    if (body.save_as !== undefined) loadSettings();
    jobs.unshift(job); render(); pollJobs();
  } catch (e) { toast(e.message, true); }
  finally { $("f-submit").disabled = false; }
}

/* ---------- polling ---------- */
let statusText = "";
async function loadStatus() {
  if (document.hidden && data) return;            // the tab isn't visible; catch up when it is
  try {
    const d = await api("/api/status"), txt = JSON.stringify(d);
    if (txt === statusText) return;                // unchanged: nothing to redraw
    statusText = txt; data = d; render(); App.changed("status");
  } catch (e) { if (started) $("generated").innerHTML = `<span class="stale">Couldn't load status (${esc(e.message)})</span>`; }
}
let jobsTimer = null;
const jobsSig = () => JSON.stringify([jobs, collecting, apiOk]);
async function pollJobs() {
  clearTimeout(jobsTimer);
  if (!started) return;
  if (document.hidden && !jobs.some(j => j.phase !== "done")) { jobsTimer = setTimeout(pollJobs, 20000); return; }
  const before = jobsSig();
  try {
    const r = await api("/api/jobs");
    apiOk = true; jobs = r.jobs;
    const was = collecting; collecting = r.collecting;
    const nowActive = new Set(jobs.filter(isActive).map(j => j.id));
    for (const j of jobs.filter(j => prevActive.has(j.id) && !nowActive.has(j.id))) {
      justDone.set(j.id, Date.now());
      setTimeout(render, OK_SHOW_MS + 100);           // drop the faded strip
      loadStatus(); setTimeout(loadStatus, j.action.startsWith("docker") ? 6000 : 3000);
    }
    // a reboot moving from "running" to "waiting" also changes the card
    if (jobs.some(j => j.phase === "waiting" && prevActive.has(j.id))) loadStatus();
    if (was && !collecting) loadStatus();
    prevActive = nowActive;
  } catch (e) { if (!started) return; apiOk = false; }
  if (jobsSig() !== before) render();       // nothing new: no redraw (running jobs' progress lines change, so they redraw)
  const busy = collecting || jobs.some(isActive);
  jobsTimer = setTimeout(pollJobs, busy ? 2500 : 20000);
}

/* ---------- log modal ---------- */
function openLog_(job) {
  modalJob = job; modalOffset = 0;
  $("m-title").textContent = `${ACTION_LABEL[job.action] || job.action} · ${job.host}`;
  $("m-status").textContent = ""; $("m-log").textContent = "";
  openModal("log-modal"); pollLog();
}
async function pollLog() {
  if (!modalJob) return;
  const id = modalJob.id;
  try {
    const r = await api(`/api/jobs/${encodeURIComponent(id)}?offset=${modalOffset}`);
    if (!modalJob || modalJob.id !== id) return;
    const pre = $("m-log");
    const atBottom = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 30;
    pre.textContent += r.text; modalOffset = r.offset;
    if (atBottom) pre.scrollTop = pre.scrollHeight;
    const st = r.job?.status || "finished";
    $("m-status").innerHTML = `<span class="st-${esc(st)}">${esc(st)}</span>` + (r.job?.started ? ` · started ${esc(ago(r.job.started))}` : "");
    if (st === "running" || r.text.length >= 256 * 1024) modalTimer = setTimeout(pollLog, 1200);
  } catch (e) { $("m-status").textContent = e.message; }
}

/* ---------- render ---------- */
/* What the Servers tab lists (also the Dashboard's): VMs set up here and vCenter-only ones in one list,
   and physical machines apart. q: the filter box (names, packages, containers); showHidden: hidden vCenter VMs too. */
function svItems(q = "", showHidden = false) {
  const hosts = data?.hosts || [];
  const list = hosts.filter(h => !q || h.host.toLowerCase().includes(q) || (h.name || "").toLowerCase().includes(q)
    || (h.packages || []).some(p => p.name.toLowerCase().includes(q))
    || (h.docker?.containers || []).some(c => (c.name + " " + c.image).toLowerCase().includes(q)));
  const hiddenIds = new Set(vs()?.hidden || []), vcAll = vcOnly();
  const nHidden = vcAll.filter(m => hiddenIds.has(m.id)).length;
  let vcList = vcAll.filter(m => showHidden || !hiddenIds.has(m.id));
  if (q) vcList = vcList.filter(m => [m.name, m.hostname, m.guest_os, m.host, ...(m.ips || [])].join(" ").toLowerCase().includes(q));
  // physical machines: no hypervisor detected and not in vCenter
  const physical = h => (h.virt || "").toLowerCase() === "none" && !vsMap.has(h.host);
  const items = list.filter(h => !physical(h)).map(h => ({ h })).concat(vcList.map(m => ({ m })));
  const phys = list.filter(physical).sort((a, b) => score(b) - score(a) || (a.name || a.host).localeCompare(b.name || b.host)).map(h => ({ h }));
  return { items, phys, nHidden };
}

let svDirty = false, mainHtml = "";
/* A timed redraw (quiet) replaces the page only when it changed: the same content again would just lose
   hover, a text selection or a half-typed edit. Any other redraw always replaces it. */
let quietRender = false;
function setMain(html) {
  const el = $("main");
  if (quietRender && html === mainHtml && el.childElementCount) return;
  mainHtml = html; el.innerHTML = html;
}
function renderQuiet() { quietRender = true; try { render(); } finally { quietRender = false; } }
function render() {
  if (!data) return;
  // another tab (or Settings) is showing: draw it when the Servers tab is opened again, not now
  if ($("dash-view").hidden) { svDirty = true; return; }
  if (document.activeElement?.closest?.(".sch-edit") && document.activeElement.tagName === "INPUT") return;   // not while typing a time
  svDirty = false;
  chartData.clear(); chartSeq = 0;
  const q = $("filter").value.trim().toLowerCase();
  const now = Date.now() / 1000;
  const hosts = data.hosts || [];

  $("generated").innerHTML = (hosts.length ? `Last full check ${esc(ago(data.generated))}` : "No VMs yet")
    + (collecting ? ` · <span class="st-running">rechecking…</span>` : "")
    + (!apiOk ? ` · <span class="stale">API unreachable, actions disabled</span>` : "");
  $("generated").className = "sub" + (hosts.length && now - data.generated > STALE_AFTER_S ? " stale" : "");
  $("recheck-all").disabled = collecting || !hosts.length || !apiOk;
  $("update-all").disabled = !hosts.some(h => h.ok && h.total) || !apiOk;
  $("add-vm").disabled = !apiOk;

  vsMap = vsLinks();
  const detail = App.isPhone() && phoneDetail ? phoneDetailPage(now) : null;
  if (phoneDetail && !detail && App.isPhone()) phoneDetail = null;
  $("dash-view").classList.toggle("m-detail", !!detail);
  if (detail) { setMain(detail); return; }
  if (App.isPhone() && App.current().tab?.id === "servers") $("mob-title").textContent = "Servers";

  // keep opened lists (packages, containers, network cards) open across redraws
  document.querySelectorAll("details[data-key]").forEach(d => openSections.set(d.dataset.key, d.open));

  const known = new Set(hosts.map(h => h.host));
  const pending = jobs.filter(j => j.action === "setup" && !known.has(j.host) && stripJob(j.host) === j);
  const pendingCards = pending.map(j => `<article class="card pending${j.status === "failed" ? " failed" : ""}">
      <div class="card-head"><div><div class="host">${esc(j.host)}</div>
      <div class="os">${j.status === "failed" ? "Couldn't add this VM" : "Adding to the dashboard"}</div></div></div>
      ${strip(j)}</article>`).join("");

  if (!hosts.length && !pending.length && !vs() && !TN.has() && !UPS.get()?.configured) {
    setMain(`<div class="empty-state"><h3>No VMs on the Dashboard Yet</h3>
      <p>Add your first Ubuntu VM. You'll enter its hostname and your login once, and the dashboard sets it up.</p>
      <button class="primary" data-open-add${apiOk ? "" : " disabled"}>+ Add VM</button></div>`);
  } else {
    const { items, phys, nHidden } = svItems(q, vsShowHidden);
    // the page: everything on the left, the pick (or Health) on the right; on a phone Health and the lists
    const sideTop = document.querySelector(".sv-side")?.scrollTop || 0;   // keep the left list where it was
    setMain(svRender({ items, phys, pendingCards, q, now, nHidden }));
    if (sideTop) { const side = document.querySelector(".sv-side"); if (side) side.scrollTop = sideTop; }
  }
}

/* ---------- scheduled updates: a Linux VM's timer, a Windows VM's tasks ---------- */
const WEEK = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
let schEdit = null;               // the form being edited: {host, kind: "auto"|"task", ...}
const hhmm = t => { if (!t) return "?"; const [H, M] = t.split(":").map(Number); return new Date(2000, 0, 1, H, M).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); };
const daysText = days => { const d = (days || []).filter(x => WEEK.includes(x)); return !d.length || d.length === 7 ? "Every day" : d.length === 5 && !d.includes("Sat") && !d.includes("Sun") ? "Weekdays" : WEEK.filter(x => d.includes(x)).join(", "); };
const whenNext = t => { if (!t) return ""; const d = new Date(t * 1000), now = new Date();
  const day = d.toDateString() === now.toDateString() ? "today" : d.toDateString() === new Date(now.getTime() + 86400000).toDateString() ? "tomorrow" : d.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
  return `${day} at ${d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`; };
const dayChips = (sel, attr) => `<span class="sch-days">${WEEK.map(d => `<button type="button" class="sch-day${sel.includes(d) ? " on" : ""}" ${attr}="${d}" aria-pressed="${sel.includes(d)}">${d.slice(0, 2)}</button>`).join("")}</span>`;

function autoSection(h, H, dis) {
  const a = h.autoupdate || { on: false };
  const head = (btn) => `<div class="section-head">${secTitle("cal", "Scheduled Updates")}<div class="actions">${btn}</div></div>`;
  if ((h.agent_version || 0) < 7)
    return `<div class="section">${head("")}<div class="sub" style="font-size:12px">To have this VM update itself on a schedule, use <b>Re-run setup</b> on it once: it installs what runs them.</div></div>`;
  const e = schEdit?.kind === "auto" && schEdit.host === h.host ? schEdit : null;
  const last = a.last ? `<div class="sch-last">${a.last.rc === 0 ? `<span class="badge b-ok">OK</span>` : `<span class="badge b-warn">Failed</span>`}
      <span class="sub">Last ran ${esc(ago(a.last.end || a.last.start))}: ${a.last.rc === 0 ? (a.last.upgraded ? `${plural(a.last.upgraded, "package")} updated` : "nothing to update") : `exit code ${a.last.rc}`}${a.last.reboot ? ", then rebooted" : ""}</span></div>` : "";
  if (!e) {
    const what = a.on ? `<b>${esc(daysText(a.days === "daily" ? [] : String(a.days || "").split(",")))}</b> at <b>${esc(hhmm(a.time))}</b> · ${a.mode === "security" ? "security updates only" : "all updates"}${a.reboot ? " · reboots if an update needs it" : ""}` : `<span class="sub">Off</span>`;
    return `<div class="section">${head(`<button class="sm" data-au-edit="${H}"${dis}>${a.on ? "Change" : "Set up"}</button>`)}
      <div class="sch-line">${what}${a.on && a.next ? `<span class="sub"> · next ${esc(whenNext(a.next))}</span>` : ""}</div>${last}</div>`;
  }
  return `<div class="section sch-edit">${head("")}
    <label class="check"><input type="checkbox" data-au-f="on"${e.on ? " checked" : ""}> Update this VM on a schedule</label>
    ${e.on ? `<div class="sch-form">${dayChips(e.days, "data-au-day")}
      <span>at</span><input type="time" data-au-f="time" value="${esc(e.time)}" aria-label="Time">
      <select data-au-f="mode" aria-label="Which updates"><option value="all"${e.mode !== "security" ? " selected" : ""}>All updates</option><option value="security"${e.mode === "security" ? " selected" : ""}>Security updates only</option></select>
      <label class="check"><input type="checkbox" data-au-f="reboot"${e.reboot ? " checked" : ""}> Reboot if an update needs it</label></div>
      <div class="sub" style="font-size:11.5px">No days picked = every day. Times are the VM's own (${esc(h.timezone || "its timezone")}). It runs on the VM, even with the dashboard off.</div>` : ""}
    <div class="form-actions"><button class="sm" data-sch-cancel>Cancel</button><button class="sm primary" data-au-save="${H}">Save</button></div></div>`;
}

const RESULT = { 0: ["OK", "b-ok"], 267009: ["Running", "b-info"], 267011: ["Never run", "b-muted"], 267014: ["Stopped", "b-warn"] };
function trigText(t) {
  const at = t.time ? ` at ${hhmm(t.time)}` : "";
  return t.kind === "daily" ? `${t.every > 1 ? `Every ${t.every} days` : "Every day"}${at}` : t.kind === "weekly" ? `${daysText(t.days)}${t.every > 1 ? ` (every ${t.every} weeks)` : ""}${at}`
    : t.kind === "once" ? `Once${at}` : t.kind === "boot" ? "At startup" : t.kind === "logon" ? "At log on" : "Other trigger";
}
function taskSection(h, H, dis) {
  const head = sub => `<div class="section-head">${secTitle("cal", "Scheduled Tasks")}<div class="actions"><span class="sub" style="font-size:12px">${sub}</span></div></div>`;
  if (h.task_folder == null)
    return `<div class="section">${head("")}<div class="sub" style="font-size:12px">To see and reschedule the tasks in your tasks folder (Settings → Servers → VM defaults), use <b>Re-run setup</b> on this VM once.</div></div>`;
  const ts = h.sched_tasks || [];
  const rows = ts.map((t, n) => {
    const ti = (t.triggers || []).findIndex(x => x.editable);
    const res = t.state === "Running" ? RESULT[267009] : t.last_result == null ? null : RESULT[t.last_result] || [`Failed (0x${(t.last_result >>> 0).toString(16)})`, "b-warn"];
    const e = schEdit?.kind === "task" && schEdit.host === h.host && schEdit.name === t.name ? schEdit : null;
    const sched = (t.triggers || []).map(trigText).join(" · ") || "No trigger";
    return `<div class="sch-task${t.enabled ? "" : " off"}">
      <div class="sch-t-h"><b>${esc(t.name)}</b>${t.enabled ? "" : `<span class="badge b-muted">Off</span>`}<span class="sp"></span>
        ${res ? `<span class="badge ${res[1]}" title="${t.last_run ? esc("Last run " + new Date(t.last_run * 1000).toLocaleString()) : ""}">${esc(res[0])}</span>` : ""}
        <button class="ghost sm" data-wt="${n}" data-wt-host="${H}" data-wt-do="run"${dis || t.state === "Running" ? " disabled" : ""}>Run now</button>
        <button class="ghost sm" data-wt="${n}" data-wt-host="${H}" data-wt-do="${t.enabled ? "disable" : "enable"}"${dis}>${t.enabled ? "Turn off" : "Turn on"}</button>
        ${ti >= 0 ? `<button class="ghost sm" data-wt="${n}" data-wt-host="${H}" data-wt-do="edit"${dis}>Change</button>` : ""}</div>
      <div class="sub sch-t-s">${esc(sched)}${t.enabled && t.next_run ? ` · next ${esc(whenNext(t.next_run))}` : ""}${t.last_run ? ` · last ${esc(ago(t.last_run))}` : ""}</div>
      ${e ? `<div class="sch-edit sch-form">${dayChips(e.days, "data-wt-day")}<span>at</span><input type="time" data-wt-f="time" value="${esc(e.time)}" aria-label="Time">
        <span class="sp"></span><button class="sm" data-sch-cancel>Cancel</button><button class="sm primary" data-wt="${n}" data-wt-host="${H}" data-wt-do="set">Save</button>
        <div class="sub" style="font-size:11.5px;flex-basis:100%">No days picked = every day. What it runs and who it runs as stay the same.</div></div>`
        : ti < 0 && t.triggers?.length ? `<div class="sub" style="font-size:11px">Its schedule is more than a daily or weekly time: change it in Task Scheduler.</div>` : ""}
    </div>`;
  }).join("");
  return `<div class="section">${head(esc(h.task_folder))}${rows || `<div class="sub" style="font-size:12px">No tasks in ${esc(h.task_folder)} on this VM.</div>`}</div>`;
}

function timeFacts(h, dis) {
  const diffs = timeDiffs(h);
  // orange when it differs from your default, green when it matches, plain when there's no default to compare
  const cls = (what, has, want) => diffs.includes(what) ? ` class="differs" title="Your default: ${esc(want)}"`
    : has ? ` class="good" title="Matches your default"` : "";
  const tzCls = cls("timezone", !!(settings.timezone && h.timezone), isWin(h) ? WIN_TZ[settings.timezone] || settings.timezone : settings.timezone);
  const ntpCls = cls("ntp", settings.ntp_servers.length > 0 && (h.ntp_servers || []).length > 0 && !(isWin(h) && h.ntp_source === "domain"), settings.ntp_servers.join(" "));
  const servers = h.ntp_servers || [];
  const srv = h.container ? `from the host <span class="sub">(a container uses its host's clock)</span>`
    : !h.ntp_service ? `<span class="warn-t">no time-sync service</span>`
    : servers.length ? esc(servers.slice(0, 2).join(", ")) + (servers.length > 2 ? ` +${servers.length - 2}` : "")
      + (h.ntp_source === "fallback" ? ` <span class="sub">(Ubuntu default)</span>` : h.ntp_source === "dhcp" ? ` <span class="sub">(from DHCP)</span>` : "")
    : isWin(h) && h.ntp_source === "domain" ? `domain hierarchy <span class="sub">(syncs from a domain controller)</span>`
    : `<span class="warn-t">none set</span>`;
  const sync = h.container ? "" : h.ntp_synced ? `<span class="good">synced</span>` : `<span class="warn-t">not synced</span>`;
  const usingNow = h.ntp_current && !servers.includes(h.ntp_current) ? ` <span class="sub">· using ${esc(h.ntp_current)}</span>` : "";
  const dnsCls = cls("dns", dnsDefaults().length > 0 && !(isWin(h) && h.is_dc), dnsDefaults().join(", "));
  const dns = h.dns_servers || [];
  const dnsTxt = dns.length ? esc(dns.join(", ")) : `<span class="warn-t">none found</span>`;
  const dnsVia = (h.dns_iface ? ` <span class="sub">· on ${esc(h.dns_iface)}</span>` : "")
    + (h.dns_current && dns.length && h.dns_current !== dns[0] ? ` <span class="sub">· using ${esc(h.dns_current)}</span>` : "");
  let line = "";
  const ap = applyability(h);
  // a Remediate button beside each setting that differs (Linux VMs with current setup)
  const fix = what => ap.can && diffs.includes(what)
    ? ` <button class="ghost sm fix" data-remediate="${esc(h.host)}" data-what="${what}"${dis} title="Set it to your default">Remediate</button>` : "";
  if (diffs.length && !ap.can) {
    const words = diffs.map(d => DIFF_WORD[d]);
    const what = words.length > 1 ? words.slice(0, -1).join(", ") + " and " + words[words.length - 1] : words[0];
    const verb = words.length === 1 && diffs[0] !== "dns" ? "differs" : "differ";
    line = ap.windows
      ? `<div class="timeline"><span>${what[0].toUpperCase() + what.slice(1)} ${verb} from your defaults · change ${words.length > 1 ? "them" : "it"} on the Windows VM (the dashboard only reads Windows settings)</span></div>`
      : `<div class="timeline"><span>${what[0].toUpperCase() + what.slice(1)} ${verb} from your defaults · re-run setup to be able to fix ${words.length > 1 ? "them" : "it"}</span>
          <button data-resetup="${esc(h.host)}"${dis}>Re-run setup</button></div>`;
  }
  return `<dt>Timezone</dt><dd${tzCls}>${esc(h.timezone || "—")}${fix("timezone")}</dd>
    <dt>NTP</dt><dd${ntpCls} style="grid-column: span 3">${srv}${sync ? " · " + sync : ""}${usingNow}${fix("ntp")}</dd>
    <dt>DNS</dt><dd${dnsCls} style="grid-column: span 3">${dnsTxt}${dnsVia}${fix("dns")}</dd>${line}`;
}

const UPD = {
  current: ["b-ok", "up to date"], update: ["b-info", "update available"], recreate: ["b-warn", "recreate pending"],
  local: ["b-dim", "local image"], pinned: ["b-dim", "pinned"], unknown: ["b-dim", "can't check"],
};
function dockerSection(h, x, H, dis, q) {
  const d = x.d;
  if (!d.installed) return "";
  if (d.error || d.daemon === false) return `<div class="section"><div class="section-head">${secTitle("docker", "Docker")}</div>
    <div class="err">${esc(d.error || "Docker daemon isn't running")}</div></div>`;
  const cs = x.cs;
  const upd = x.contUpdates.map(c => c.name);
  const rows = cs.map(c => {
    const [bc, bl] = UPD[c.update_status] || UPD.unknown;
    const compose = c.compose_project ? `<span class="proj">${esc(c.compose_project)}</span>` : `<span class="proj" title="Started with docker run; Update only pulls the new image">standalone</span>`;
    const healthTxt = c.health === "unhealthy" ? ` <span class="badge b-bad">unhealthy</span>` : "";
    // standalone containers can only be pulled, not recreated, so "recreate pending" has nothing to do
    const canUpd = c.update_status === "update" || (c.update_status === "recreate" && c.compose_project);
    const updTip = !c.compose_project && c.update_status === "recreate"
      ? ` title="Image already pulled. Recreate this docker-run container by hand to use it."` : "";
    return `<tr>
      <td class="name"><span class="dot ${esc(c.state)}" title="${esc(c.state)}"></span>${esc(c.name)} ${compose}${healthTxt}</td>
      <td class="img" title="${esc(c.image)}${c.ports?.length ? "\nports: " + esc(c.ports.join(", ")) : ""}">${esc(c.image)}</td>
      <td><span class="badge ${bc}" title="${esc(c.update_note || "")}">${bl}</span></td>
      <td class="act">
        <button class="sm${canUpd ? " primary" : ""}" data-dhost="${H}" data-daction="update" data-cname="${esc(c.name)}"${dis}${canUpd ? "" : " disabled"}${updTip}>Update</button>
        <button class="sm" data-dhost="${H}" data-daction="restart" data-cname="${esc(c.name)}"${dis}>Restart</button>
      </td></tr>`;
  }).join("");
  const running = cs.filter(c => c.state === "running").length;
  const match = q && cs.some(c => (c.name + " " + c.image).toLowerCase().includes(q));
  return `<div class="section">
    <div class="section-head">${secTitle("docker", `Docker <span class="sub">${esc(d.version || "")}</span>`)}
      <div class="actions"><button class="sm primary" data-dhost="${H}" data-daction="update" data-cnames="${esc(upd.join(","))}"${dis}${upd.length ? "" : " disabled"}>Update all${upd.length ? ` (${upd.length})` : ""}</button></div></div>
    ${cs.length ? `<details data-key="dk:${H}"${match ? " open" : detailsOpen("dk:" + h.host, true)}>
      <summary>${cs.length} container${cs.length === 1 ? "" : "s"} · ${running} running${x.stopped.length ? ` · <span class="warn-t">${x.stopped.length} stopped</span>` : ""}</summary>
      <div class="ctable-wrap"><table class="ctable" style="margin-top:6px">${rows}</table></div></details>`
      : `<div class="sub" style="font-size:12px">No containers.</div>`}
  </div>`;
}

/* ---------- events ---------- */
document.addEventListener("keydown", e => {   // rows and host tiles act like buttons
  const b = e.target.closest?.("[data-m-open], [data-vs-host]");
  if (b && e.target === b && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); b.click(); }
});
function schClick(t) {
  const hostOf = x => (data?.hosts || []).find(h => h.host === x);
  if (t.closest("[data-sch-cancel]")) { schEdit = null; render(); return true; }
  const ae = t.closest("[data-au-edit]");
  if (ae && !ae.disabled) {
    const a = hostOf(ae.dataset.auEdit)?.autoupdate || {};
    schEdit = { kind: "auto", host: ae.dataset.auEdit, on: true, days: a.days && a.days !== "daily" ? String(a.days).split(",") : [],
                time: a.time || "03:00", mode: a.mode || "all", reboot: a.on ? !!a.reboot : true };
    render(); return true;
  }
  const dd = t.closest("[data-au-day], [data-wt-day]");
  if (dd && schEdit) { const d = dd.dataset.auDay || dd.dataset.wtDay; schEdit.days = schEdit.days.includes(d) ? schEdit.days.filter(x => x !== d) : [...schEdit.days, d]; render(); return true; }
  const as = t.closest("[data-au-save]");
  if (as && schEdit) {
    const e = schEdit, host = as.dataset.auSave;
    schEdit = null;
    startJob("/api/autoupdate", { host, on: e.on, days: e.days, time: e.time, mode: e.mode, reboot: e.reboot });
    return true;
  }
  const w = t.closest("[data-wt]");
  if (w && !w.disabled) {
    const host = w.dataset.wtHost, task = (hostOf(host)?.sched_tasks || [])[+w.dataset.wt], what = w.dataset.wtDo;
    if (!task) return true;
    if (what === "edit") {
      const ti = task.triggers.findIndex(x => x.editable), tr = task.triggers[ti];
      schEdit = { kind: "task", host, name: task.name, trigger: ti, days: tr.kind === "weekly" ? tr.days : [], time: tr.time || "03:00" };
      render(); return true;
    }
    (async () => {
      if (what === "run" && !(await ask({ title: `Run ${task.name} Now?`, html: `It starts on <b>${esc(dn(host))}</b> right away, as it would at its scheduled time.`, ok: "Run now" }))) return;
      w.disabled = true;
      const body = { host, path: task.path, name: task.name, action: what };
      if (what === "set") Object.assign(body, { time: schEdit.time, days: schEdit.days, trigger: schEdit.trigger });
      try {
        await api("/api/wintask", body);
        if (what === "set") schEdit = null;
        toast({ run: `${task.name} started.`, enable: `${task.name} is on.`, disable: `${task.name} is off.`, set: `${task.name} rescheduled.` }[what]);
        setTimeout(loadStatus, 2500); setTimeout(loadStatus, 9000); render();
      } catch (err) { toast(err.message, true); w.disabled = false; }
    })();
    return true;
  }
  return false;
}
document.addEventListener("change", e => {
  const f = e.target.closest?.("[data-au-f], [data-wt-f]");
  if (!f || !schEdit) return;
  const k = f.dataset.auF || f.dataset.wtF;
  schEdit[k] = f.type === "checkbox" ? f.checked : f.value;
  if (f.type === "checkbox") render();
});
document.addEventListener("click", e => {
  const t = e.target;
  const a = t.closest("[data-action]");
  if (a && !a.disabled) return aptAction(a.dataset.host, a.dataset.action);
  const da = t.closest("[data-daction]");
  if (da && !da.disabled) {
    const names = da.dataset.cnames !== undefined ? da.dataset.cnames.split(",").filter(Boolean) : [da.dataset.cname];
    return dockerAction(da.dataset.dhost, da.dataset.daction, names);
  }
  if (svClick(t)) return;           // the Servers page's lists and Health
  if (TN.click(t)) return;          // TrueNAS cards
  if (BMC.click(t)) return;         // server hardware: power buttons, recheck
  if (PVE.click(t)) return;         // Proxmox: recheck (power and snapshots on its guests)
  const vcn = t.closest("[data-vs-connect]");
  if (vcn && !vcn.disabled) return connectOs(vcn.dataset.vsConnect);
  if (t.closest("[data-vs-showhidden]")) { vsShowHidden = !vsShowHidden; return render(); }
  const vh = t.closest("[data-vs-hide]");
  if (vh) return vsHide(vh.dataset.vsHide, vh.dataset.hidden === "1");
  const vr = t.closest("[data-vs-recheck]");
  if (vr && !vr.disabled) return vsRecheck(vr);
  const mo = t.closest("[data-m-open]");
  if (mo) { const key = mo.dataset.mOpen; return App.detail.open(() => { phoneDetail = null; render(); }, () => { phoneDetail = key; render(); }); }
  if (t.closest("[data-m-back]")) return App.detail.back();
  const px = t.closest("[data-m-proxy]"); if (px) return $(px.dataset.mProxy).click();
  const rn = t.closest("[data-rename]"); if (rn) return openRename(rn.dataset.rename);
  const rs = t.closest("[data-resetup]"); if (rs && !rs.disabled) return openAdd(rs.dataset.resetup);
  const fx = t.closest("[data-remediate]");
  if (fx && !fx.disabled) {
    const host = fx.dataset.remediate, only = [fx.dataset.what];
    return startJob("/api/apply-defaults", { host, only }, { confirm: { title: `Fix the ${DIFF_WORD[only[0]]} on ${dn(host)}?`, ok: "Remediate",
      html: `<p>Sets ${defaultsHtml(only)} on <b>${esc(dn(host))}</b>.</p>`
        + (only[0] === "dns" ? `<p class="sub">DNS changes take effect immediately; the VM's network settings reload a few seconds later without restarting the network.</p>` : "") } });
  }
  if (schClick(t)) return;
  const dc = t.closest("[data-delcred]"); if (dc) return delCred(dc.dataset.delcred);
  const rc = t.closest("[data-recheck]"); if (rc && !rc.disabled) return recheck(rc.dataset.recheck);
  const rm = t.closest("[data-remove]"); if (rm && !rm.disabled) return removeHost(rm.dataset.remove);
  const pw = t.closest("[data-power]"); if (pw && !pw.disabled) return powerMenu(pw.dataset.power);
  const sn = t.closest("[data-snaps]"); if (sn && !sn.disabled) return snapMenu(sn.dataset.snaps);
  const dm = t.closest("[data-dismiss]"); if (dm) return dismiss(dm.dataset.dismiss);
  const jr = t.closest("[data-job]");
  if (jr) { const j = jobs.find(x => x.id === jr.dataset.job); if (j) return openLog_(j); }
});
$("s-save").addEventListener("click", saveSettings);
$("s-apply-all").addEventListener("click", applyAll);
$("c-add").addEventListener("click", addCred);
$("v-save").addEventListener("click", () => vcenterSave(false));
$("v-test").addEventListener("click", () => vcenterSave(true));
$("v-remove").addEventListener("click", vcenterRemove);
$("v-howto-link").addEventListener("click", e => { e.preventDefault(); $("v-howto").hidden = !$("v-howto").hidden; });
$("f-cred").addEventListener("change", toggleCred);
document.querySelectorAll('input[name="f-os"]').forEach(r => r.addEventListener("change", updateAddOs));
document.querySelectorAll('input[name="c-os"]').forEach(r => r.addEventListener("change", toggleCredOs));
$("rename-form").addEventListener("submit", submitRename);
$("filter").addEventListener("input", render);
$("recheck-all").addEventListener("click", () => recheck(null));
$("update-all").addEventListener("click", updateAll);
$("add-vm").addEventListener("click", () => openAdd());
$("f-skip").addEventListener("change", toggleSkip);
$("add-form").addEventListener("submit", submitAdd);

App.registerTab({
  id: "servers", icon: "M3 4h18v6H3zM3 14h18v6H3zM7 7h.01M7 17h.01", label: "Servers", view: "dash-view",
  start() {
    loadStatus(); pollJobs(); loadHistory(); UPS.start(); TN.start(); BMC.start(); PVE.start();
    statusTimer = setInterval(loadStatus, STATUS_REFRESH_MS);
    histTimer = setInterval(loadHistory, 5 * 60_000);
    tickTimer = setInterval(renderQuiet, 30_000);
  },
  stop() { UPS.stop(); TN.stop(); BMC.stop(); PVE.stop(); clearTimeout(jobsTimer); clearInterval(statusTimer); clearInterval(tickTimer); clearInterval(histTimer); },
  reset() { data = null; jobs = []; statusText = ""; },
  refresh() { loadStatus(); pollJobs(); loadHistory(); },
  onShow() { if (svDirty) render(); UPS.refresh(); },
  render() { render(); },
});
/* Settings → Servers → Check intervals (server/schedule.py) */
const IV_ROWS = [
  ["vms", "VMs", "Updates, health, disks and containers on every VM, Linux and Windows alike", "min"],
  ["vcenter", "vCenter", "Hosts, VMs, datastores, sensors and alarms", "min"],
  ["truenas", "TrueNAS", "Pools, disks, alerts and tasks on each server", "min"],
  ["ups", "UPS", "Power, battery and outages; the shutdown plan reacts this fast", "s"],
  ["bmc", "Server Hardware", "Temperatures, fans and power from each server's IPMI or iDRAC", "min"],
  ["proxmox", "Proxmox", "Each connection's nodes, VMs, containers and storage", "min"],
  ["websites", "Websites", "The Apps tab's links (each can be left out in its own settings)", "min"],
];
async function loadIntervals() {
  let r;
  try { r = await api("/api/schedule"); } catch (e) { $("iv-list").innerHTML = `<div class="mo-row"><span class="warn-t">${esc(e.message)}</span></div>`; return; }
  $("iv-list").innerHTML = IV_ROWS.map(([k, name, sub, unit]) => `<div class="mo-row"><span class="mo-col"><b>${name}</b><span class="sub">${sub}</span></span><span class="sp"></span>
    <select id="iv-${k}" aria-label="${name}">${r.choices[k].map(v => `<option value="${v}"${v === r.values[k] ? " selected" : ""}>every ${v} ${unit === "s" ? "seconds" : v === 1 ? "minute" : "minutes"}</option>`).join("")}</select></div>`).join("");
  $("iv-msg").textContent = "";
}
$("iv-save").addEventListener("click", async () => {
  const btn = $("iv-save"), msg = $("iv-msg");
  btn.disabled = true;
  try { await api("/api/schedule", Object.fromEntries(IV_ROWS.map(([k]) => [k, +$("iv-" + k).value]))); toast("Check intervals saved."); msg.textContent = ""; }
  catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; }
  finally { btn.disabled = false; }
});

App.registerSettings({ title: "Servers", onOpen: () => { openVmSettings(); loadIntervals(); },
  items: [["defaults", "VM Defaults"], ["intervals", "Check Intervals"], ["credentials", "Saved Credentials"]] });
