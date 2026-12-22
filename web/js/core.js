/* HomeLab Manager: the shared shell. Sign-in, top bar and tabs, Settings, About and web
   upgrades, and small helpers every tab uses. Each tab is its own file (js/<tab>.js) that
   registers itself with App.registerTab() and its settings with App.registerSettings().
   Scripts are plain (not modules), loaded in order: core.js first, then the tabs. */
"use strict";
const App = {
  tabs: [],                 // { id, label, view (element id), start(), stop(), reset(), refresh(), render(), onShow(),
                            //   first (put it first: the tab that opens by default), aliases (old ids that still open it) }
  settingsGroups: [],       // { title, items: [[id, label]...], onOpen() }
  /* new data from the server (status, UPS, TrueNAS…): views that show several kinds redraw on it */
  changed(what) { document.dispatchEvent(new CustomEvent("hlm:data", { detail: what })); },
  registerTab(t) { if (t.first) this.tabs.unshift(t); else this.tabs.push(t); },
  /* tabs hidden in Settings → Appearance → Tabs (ids). A hidden tab is off the bar and not started; its address
     opens the first tab. Until /api/brand says otherwise the Rack is hidden, so it doesn't flash up. */
  hidden: new Set(["rack"]),
  shown() { return this.tabs.filter(t => !this.hidden.has(t.id)); },
  /* a section of a tab that holds several (Network holds DNS and Sites): { parent, id, label, view, start(), stop(),
     reset(), refresh(), render(), onShow() }. The parent tab shows one at a time; see network.js */
  sections: {},
  registerSection(s) { (this.sections[s.parent] ||= []).push(s); },
  // is this section the one on screen? (its tab open, and it picked)
  isSection(id) { const c = this.current(); return c.page === "tab" && !!c.tab?.section && c.tab.section() === id; },
  registerSettings(g) { this.settingsGroups.push(g); },
  each(fn) { for (const t of this.tabs) { try { fn(t); } catch (e) { console.error(t.id, e); } } },
  current() {               // which page the address points at
    const h = location.hash.replace(/^#\/?/, "");
    if (h.startsWith("settings")) return { page: "settings", sub: h.split("/")[1] || "" };
    const id = h.split("/")[0];
    let t = this.tabs.find(x => x.id === id) || this.tabs.find(x => x.aliases?.includes(id)) || this.tabs[0];
    if (this.hidden.has(t.id)) t = this.tabs[0];
    return { page: "tab", tab: t };
  },
};
let settings = { timezone: "", ntp_servers: [], dns_primary: "", dns_secondary: "" }, creds = [], timezones = [];
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

function ago(ts) {
  if (!ts) return "never";
  const s = Math.max(0, Math.floor(Date.now() / 1000 - ts));
  if (s < 90) return `${s}s ago`;
  if (s < 5400) return `${Math.round(s / 60)}m ago`;
  if (s < 172800) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
}
function dur(s) {
  s = Math.max(0, Math.floor(s));
  if (s < 60) return `${s}s`;
  const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
}
function bytes(n) {
  if (!n && n !== 0) return "";
  const u = ["B", "KB", "MB", "GB", "TB", "PB"]; let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n >= 100 || i === 0 ? n.toFixed(0) : n.toFixed(1)} ${u[i]}`;
}
function toast(msg, isError = false) {
  const t = $("toast"); t.textContent = msg; t.className = "toast show" + (isError ? " error" : "");
  clearTimeout(t._h); t._h = setTimeout(() => t.className = "toast", 4500);
}
const openModal = id => $(id).classList.add("open");
const closeModalId = id => {
  $(id).classList.remove("open");
  if (id === "log-modal") { clearTimeout(modalTimer); modalJob = null; }
  if (id === "confirm-modal" && confirmResolve) { confirmResolve(false); confirmResolve = null; }
};

/* In-page confirm dialog. Returns a Promise<boolean>.
   html: trusted markup built by this page (always esc() anything from data).
   ok: null for no OK button (the html's own buttons call answer(value) instead). */
let confirmResolve = null;
function ask({ title, html = "", ok = "OK", danger = false }) {
  if (confirmResolve) confirmResolve(false);
  $("c-title").textContent = title;
  $("c-ic").className = "sv-ic mh-ic " + (danger ? "reset" : "attn");     // red when it can't be undone
  $("c-msg").innerHTML = html;
  $("c-ok").hidden = ok === null;
  $("c-ok").textContent = ok ?? "";
  $("c-ok").className = danger ? "danger-solid" : "primary";
  openModal("confirm-modal");
  setTimeout(() => (ok === null ? $("c-cancel") : $("c-ok")).focus(), 0);
  return new Promise(res => { confirmResolve = res; });
}
// buttons inside a dialog's html answer it with their data-answer (no inline handlers: the page's
// Content-Security-Policy doesn't allow them)
document.addEventListener("click", e => {
  const a = e.target.closest("#c-msg [data-answer]");
  if (a && !a.disabled) return answer(a.dataset.answer);
  if (e.target.closest("[data-open-add]:not([disabled])")) openAdd();
});
function answer(v) {
  const r = confirmResolve; confirmResolve = null;
  $("confirm-modal").classList.remove("open");
  if (r) r(v);
}

/* ---------- API ---------- */
async function api(path, body) {
  // GETs revalidate: most answers aren't cacheable (no-store), but /api/status can come back 304
  const opts = body === undefined ? { cache: "no-cache" } : {
    method: "POST", headers: { "Content-Type": "application/json", "X-Homelabmgr": "1" }, body: JSON.stringify(body) };
  const r = await fetch(path, opts);
  let j = {}; try { j = await r.json(); } catch {}
  if (r.status === 401 && path !== "/api/login") { showLogin(); throw new Error("Signed out"); }
  if (!r.ok) throw new Error(j.error || `${r.status} ${r.statusText}`);
  return j;
}

/* ---------- sign in ---------- */
let started = false;
function showLogin(msg) {
  started = false;
  App.each(t => t.stop?.());
  document.querySelectorAll(".modal.open").forEach(m => closeModalId(m.id));
  $("app").hidden = true; $("login-view").hidden = false;
  $("l-err").textContent = msg || ""; $("l-pass").value = "";
  ($("l-user").value ? $("l-pass") : $("l-user")).focus();
}
function startApp(user) {
  $("login-view").hidden = true; $("app").hidden = false;
  $("whoami").textContent = user || "";
  buildNav();
  if (App.current().page === "settings") openSettings(); else showView();
  if (started) return;
  started = true;
  loadSettings();
  fetch("/api/brand").then(r => r.ok ? r.json() : null).then(b => { if (b) { applyBrand(b); makeAppIcons(); } }).catch(() => {});
  App.each(t => !App.hidden.has(t.id) && t.start?.());
  const rel = () => api("/api/releases").then(markUpdate).catch(() => {});   // the server looks every 6 hours
  rel(); setInterval(rel, 30 * 60_000);
}
async function login(ev) {
  ev.preventDefault();
  $("l-submit").disabled = true; $("l-err").textContent = "";
  try {
    const { user } = await api("/api/login", { username: $("l-user").value.trim(), password: $("l-pass").value });
    $("l-pass").value = "";
    startApp(user);
  } catch (e) { $("l-err").textContent = e.message; $("l-pass").select(); }
  finally { $("l-submit").disabled = false; }
}
async function logout() {
  try { await api("/api/logout", {}); } catch {}
  App.each(t => t.reset?.()); PLEX.reset(); QS.reset(); showLogin();
}
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

async function loadSettings() {
  try {
    const r = await api("/api/settings");
    timezones = r.timezones || [];
    settings = { timezone: r.timezone, ntp_servers: r.ntp_servers, dns_primary: r.dns_primary,
                 dns_secondary: r.dns_secondary,
                 server_names: r.server_names || [], web_admin: !!r.web_admin, https: r.https || {} };
    creds = (await api("/api/credentials")).credentials;
    App.each(t => t.render?.());
  } catch {}
}

/* ---------- pages: one per tab, plus Settings ---------- */
function settingsItems() { return App.settingsGroups.flatMap(g => g.items.map(i => i[0])); }
/* Phones get their own layout (css: max-width 760px): a tab bar along the bottom, the page's name
   in a slim top bar, pop-ups as sheets, and Settings as a list you tap into. Desktop is unchanged. */
const phone = matchMedia("(max-width: 760px)");
App.isPhone = () => phone.matches;
/* Phones: pages slide. `dir` is "forward" (deeper: a server's page, Settings), "back", or "left"/"right"
   between tabs. fn changes the page right away; the browser animates from the old look to the new
   one (View Transitions). Without that support, or with reduced motion, it just changes. */
const calm = matchMedia("(prefers-reduced-motion: reduce)");
App.vt = (dir, fn) => {
  if (!phone.matches || calm.matches || !document.startViewTransition) return fn();
  document.documentElement.dataset.vt = dir;
  const t = document.startViewTransition(() => { fn(); });
  t.finished.finally(() => { if (document.documentElement.dataset.vt === dir) delete document.documentElement.dataset.vt; });
};
/* a page of its own for one item on a phone (a server, a site): the phone's Back button closes it */
App.detail = {
  open(onClose, render) { this._close = onClose; history.pushState({ mDetail: 1 }, ""); App.vt("forward", () => { render(); window.scrollTo(0, 0); }); },
  back() { if (history.state?.mDetail) history.back(); else this.close(); },
  close(animate = true) { const f = this._close; this._close = null; if (f) animate ? App.vt("back", f) : f(); },
};
window.addEventListener("popstate", () => App.detail.close());
phone.addEventListener("change", () => { showView(); App.each(t => t.render?.()); });
function buildNav() {
  $("tabnav").innerHTML = App.shown().map(t => `<button data-apptab="${esc(t.id)}" role="tab">${t.icon
      ? `<svg class="tab-ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${t.icon}"/></svg>` : ""}<span>${esc(t.label)}</span></button>`).join("");
  $("snav").innerHTML = App.settingsGroups.map(g => `<div class="snav-group"><div class="snav-title">${esc(g.title)}</div>
      ${g.items.map(([id, label]) => `<button role="tab" data-stab="${esc(id)}">${esc(label)}</button>`).join("")}</div>`).join("")
    + `<div class="snav-group m-only"><div class="snav-title">Signed In As <span id="m-who"></span></div>
      <button type="button" data-m-about>About &amp; Updates <span class="sub">v${esc(document.querySelector(".ver")?.textContent.replace(/^v/, "") || "")}</span></button>
      <button type="button" data-m-logout class="m-danger">Sign out</button></div>`;
}
function showView() {
  const cur = App.current(), signedIn = !$("app").hidden;
  const inSettings = cur.page === "settings" && signedIn;
  $("settings-view").hidden = !inSettings;
  for (const t of App.tabs) $(t.view).hidden = inSettings || cur.tab !== t;
  $("settings-btn").classList.toggle("on", inSettings);
  document.body.classList.toggle("in-settings", inSettings);
  $("mob-title").textContent = inSettings ? "Settings" : cur.tab?.label || "";
  document.querySelectorAll("[data-apptab]").forEach(b => b.classList.toggle("on", !inSettings && cur.tab?.id === b.dataset.apptab));
  if (!inSettings) { cur.tab?.onShow?.(); return; }
  const items = settingsItems();
  // on a phone, Settings opens as a list of its pages; one is shown only once you tap it
  const list = phone.matches && !items.includes(cur.sub), sub = items.includes(cur.sub) ? cur.sub : list ? "" : items[0];
  $("settings-view").classList.toggle("m-list", list);
  $("settings-back").textContent = phone.matches && !list ? "‹ Settings" : phone.matches ? `‹ ${App.tabs.find(t => t.id === lastTab)?.label || App.tabs[0]?.label || "Back"}` : "← Back";
  $("sp-title").textContent = phone.matches && !list ? (App.settingsGroups.flatMap(g => g.items).find(i => i[0] === sub)?.[1] || "Settings") : "Settings";
  if ($("m-who")) $("m-who").textContent = $("whoami").textContent || "";
  document.querySelectorAll("[data-stab]").forEach(b => { b.classList.toggle("on", b.dataset.stab === sub); b.setAttribute("aria-selected", b.dataset.stab === sub); });
  document.querySelectorAll(".settings-page .settings > section").forEach(x => x.classList.toggle("on", x.dataset.tab === sub));
}
function openSettingsPage(sub) {
  location.hash = "settings" + (sub ? "/" + sub : "");
}
let lastTab = "";
function showTab(id) {
  lastTab = id;      // where Settings' Back returns to (Home has no hash, so hashchange can't tell)
  const target = id === App.tabs[0]?.id ? "" : id;
  if (location.hash.replace(/^#\/?/, "") === target) return showView();
  if (target) location.hash = target;
  else { history.pushState(null, "", location.pathname + location.search); showView(); }
}
function showDashboard() {   // leave Settings for the tab you were on
  if (App.current().page === "settings") showTab(lastTab || App.tabs[0]?.id);
  else showView();
}
window.addEventListener("hashchange", () => {
  const cur = App.current();
  if (cur.page === "tab") lastTab = cur.tab?.id || "";
  showView(); if (cur.page === "settings") openSettings();
});
window.addEventListener("popstate", () => showView());
async function openSettings() {
  showView();
  await loadSettings();
  $("s-names").value = (settings.server_names || []).join(" "); $("s-np").value = "";
  $("s-names").disabled = $("s-names-save").disabled = !settings.web_admin;
  if (!settings.web_admin) $("s-names-msg").textContent = "Changes from the web page are turned off. Run sudo ./install.sh --reconfigure on the dashboard's VM to turn them on.";
  renderHttps();
  for (const g of App.settingsGroups) { try { g.onOpen?.(); } catch (e) { console.error(g.title, e); } }
}
function backupInputs() {
  const pass = $("b-pass").value, pw = $("b-pw").value;
  if (pass.length < 8) { $("b-pass").focus(); toast("Enter a backup passphrase of at least 8 characters.", true); return null; }
  if (!pw) { $("b-pw").focus(); toast("Enter your dashboard password to confirm.", true); return null; }
  return { pass, pw };
}
async function downloadBackup() {
  const v = backupInputs(); if (!v) return;
  try {
    const r = await fetch("/api/backup", { method: "POST", body: JSON.stringify({ passphrase: v.pass }),
      headers: { "X-Homelabmgr": "1", "Content-Type": "application/json", "X-Confirm-Password": encodeURIComponent(v.pw) } });
    if (!r.ok) { let j = {}; try { j = await r.json(); } catch {} throw new Error(j.error || r.statusText); }
    const blob = await r.blob();
    const name = (r.headers.get("Content-Disposition") || "").match(/filename="([^"]+)"/)?.[1] || "homelabmgr-backup.bin";
    const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    $("b-pw").value = "";
    toast("Backup downloaded.");
  } catch (e) { toast(e.message, true); }
}
async function restoreBackup(file) {
  const v = backupInputs(); if (!v) return;
  if (!(await ask({ title: "Restore from This Backup?", ok: "Restore", danger: true,
        html: `<p>Replaces this dashboard's VM list, default settings, saved credentials and SSH key with the ones in
               <b>${esc(file.name)}</b>. Your dashboard password stays the same.</p>` }))) return;
  try {
    const r = await fetch("/api/restore", { method: "POST", body: await file.arrayBuffer(),
      headers: { "X-Homelabmgr": "1", "Content-Type": "application/octet-stream",
                 "X-Confirm-Password": encodeURIComponent(v.pw), "X-Backup-Passphrase": encodeURIComponent(v.pass) } });
    let j = {}; try { j = await r.json(); } catch {}
    if (!r.ok) throw new Error(j.error || r.statusText);
    $("b-pw").value = ""; $("b-pass").value = "";
    showDashboard();
    await loadSettings();
    toast(`Restored ${plural(j.vms, "VM")} and ${plural(j.credentials, "saved credential")}. Checking every VM now…`);
    App.each(t => t.refresh?.());
  } catch (e) { toast(e.message, true); }
}
function renderHttps(msg) {
  const h = settings.https || {}, host = location.hostname;
  const hb = $("s-https-state");
  hb.textContent = h.own_cert ? "On · Own Certificate" : h.on ? "On" : "Off";
  hb.className = `badge ${h.on || h.own_cert ? "b-ok" : "b-muted"}`;
  $("s-https-btn").textContent = h.on ? "Turn off HTTPS" : "Turn on HTTPS";
  $("s-https-btn").disabled = !settings.web_admin || !!h.own_cert;
  $("s-trust").hidden = !h.ca && !h.on;
  $("s-ca-link").href = `http://${host}/homelabmgr-ca.crt`;
  document.querySelectorAll(".ca-url").forEach(e => e.textContent = `http://${host}/homelabmgr-ca.crt`);
  $("s-https-msg").innerHTML = msg || (h.own_cert ? "Set by CERT_FILE and KEY_FILE in /etc/homelabmgr.conf."
    : h.on && location.protocol !== "https:" ? `You're on the plain-HTTP address. Open <a href="https://${esc(host)}/">https://${esc(host)}/</a>.`
    : h.on ? "" : "Encrypts your sign-in and saved credentials on the network. Confirm with your dashboard password above.");
}
async function toggleHttps() {
  const on = !(settings.https || {}).on, pw = $("s-np").value, host = location.hostname;
  if (!pw) { $("s-np").focus(); return toast("Enter your dashboard password to confirm.", true); }
  if (!(await ask({ title: on ? "Turn On HTTPS?" : "Turn Off HTTPS?", ok: on ? "Turn on" : "Turn off", danger: !on,
        html: on ? `<p>The dashboard makes its own certificate authority and moves to <b>https://${esc(host)}/</b>. Plain
                    <i>http://</i> links will redirect there.</p><p>Until you trust the certificate authority on this PC, the browser
                    shows a warning; the steps are under <i>Trusting the dashboard's certificate</i>.</p>`
                 : `<p>The dashboard goes back to plain <b>http://${esc(host)}/</b>, and your sign-in and credentials cross the network unencrypted.</p>` }))) return;
  try {
    const r = await fetch("/api/https", { method: "POST", body: JSON.stringify({ on }),
      headers: { "X-Homelabmgr": "1", "Content-Type": "application/json", "X-Confirm-Password": encodeURIComponent(pw) } });
    let j = {}; try { j = await r.json(); } catch {}
    if (!r.ok) throw new Error(j.error || r.statusText);
    $("s-np").value = ""; $("s-https-msg").textContent = "Applying…"; $("s-https-btn").disabled = true;
    // once nginx switches, this page's address stops answering the old way, so stop waiting after a few tries
    let st = {}, lost = 0;
    for (let i = 0; i < 30; i++) {
      await new Promise(res => setTimeout(res, 1000));
      try { st = (await api("/api/upgrade")).status || {}; lost = 0; } catch { if (++lost > 3) break; continue; }
      if (st.id === j.id && (st.state === "done" || st.state === "failed")) break;
    }
    if (st.id === j.id && st.state === "failed") throw new Error("The change failed; nothing was changed. See the log under About.");
    // lost contact = nginx switched under this page, which means it worked
    if (!(st.id === j.id && st.state === "done") && lost <= 3) {
      $("s-https-btn").disabled = false;
      return renderHttps("Still applying. Reopen Settings in a moment to check.");
    }
    settings.https = { ...(settings.https || {}), on, ca: on || (settings.https || {}).ca };
    const url = `${on ? "https" : "http"}://${host}/`;
    renderHttps(on
      ? `HTTPS is on. First trust the certificate authority (steps below; <a href="http://${esc(host)}/homelabmgr-ca.crt" download>download it</a>), then open <a href="${esc(url)}">${esc(url)}</a> and sign in again.`
      : `HTTPS is off. Open <a href="${esc(url)}">${esc(url)}</a> and sign in again.`);
    if (on) $("s-trust").open = true;
    toast(on ? "HTTPS is on." : "HTTPS is off.");
  } catch (e) { renderHttps(esc(e.message)); toast(e.message, true); }
}
async function changeServerName() {
  const names = $("s-names").value.trim(), pw = $("s-np").value;
  if (!names) return toast("Enter at least one web address.", true);
  if (!pw) { $("s-np").focus(); return toast("Enter your dashboard password to confirm.", true); }
  const list = names.split(/[\s,]+/).filter(Boolean);
  const keepsCurrent = list.includes(location.hostname);
  if (!(await ask({ title: "Change the Dashboard's Web Address?", ok: "Change", danger: !keepsCurrent,
        html: `<p>nginx will answer on <b>${esc(list.join(", "))}</b>.</p>` + (keepsCurrent ? "" :
          `<p class="c-warn">${esc(location.hostname)} isn't in the list, so this page will stop working here. Make sure DNS for the new name points at this VM first.</p>`)
          + ((settings.https || {}).on && !(settings.https || {}).own_cert ? `<p class="sub">The HTTPS certificate is reissued for the new names. A name in a different domain also needs a new certificate authority, which you'd trust again on your PCs.</p>` : "") }))) return;
  try {
    const r = await fetch("/api/server-name", { method: "POST", body: JSON.stringify({ names }),
      headers: { "X-Homelabmgr": "1", "Content-Type": "application/json", "X-Confirm-Password": encodeURIComponent(pw) } });
    let j = {}; try { j = await r.json(); } catch {}
    if (!r.ok) throw new Error(j.error || r.statusText);
    $("s-np").value = ""; $("s-names-msg").textContent = "Applying…";
    for (let i = 0; i < 30; i++) {
      await new Promise(res => setTimeout(res, 1000));
      let st = {};
      try { st = (await api("/api/upgrade")).status || {}; } catch { continue; }
      if (st.id !== j.id) continue;
      if (st.state === "done") {
        settings.server_names = j.names;
        $("s-names-msg").innerHTML = `Done. The dashboard now answers on ${j.names.map(n => `<a href="${location.protocol}//${esc(n)}/">${esc(n)}</a>`).join(", ")}.`;
        return toast("Web address changed.");
      }
      if (st.state === "failed") throw new Error(st.error || "The change failed; the old address is still in place.");
    }
    $("s-names-msg").textContent = "Still waiting for the change to finish. Check again in a moment.";
  } catch (e) { $("s-names-msg").textContent = e.message; toast(e.message, true); }
}
/* navigator.clipboard only works on secure (HTTPS) pages; when the app is opened over plain HTTP,
   copy from a hidden text box instead */
async function copyText(text, near) {
  try {
    if (navigator.clipboard && window.isSecureContext) { await navigator.clipboard.writeText(text); return toast("Copied."); }
  } catch {}
  const ta = document.createElement("textarea");
  ta.value = text; ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;top:0;left:0;width:1px;height:1px;opacity:0";
  (near?.closest(".modal") || document.body).appendChild(ta);
  ta.select(); ta.setSelectionRange(0, text.length);
  let ok = false;
  try { ok = document.execCommand("copy"); } catch {}
  ta.remove(); near?.focus();
  toast(ok ? "Copied." : "Select the text and copy it instead.", !ok);
}
/* ---------- about & web upgrades ---------- */
let upFile = null, upSig = null, upTimer = null, upWatch = null;
const UP_HINT = `Drop the release's <b>.tar.gz</b> and its <b>.tar.gz.sig</b> here, or click to choose both`;   // upWatch: {id, to, sawDown}
function mdLite(text) {   // tiny markdown: "- " bullets (with wrapped lines), paragraphs, `code`
  const out = []; let list = null;
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    const fmt = t => esc(t).replace(/`([^`]+)`/g, "<code>$1</code>");
    if (/^\s*- /.test(line)) { if (!list) { list = []; out.push(list); } list.push(fmt(line.replace(/^\s*- /, ""))); }
    else if (list && /^\s+\S/.test(line)) list[list.length - 1] += " " + fmt(line.trim());
    else { list = null; if (line.trim()) out.push(`<p>${fmt(line)}</p>`); }
  }
  return out.map(x => Array.isArray(x) ? `<ul>${x.map(li => `<li>${li}</li>`).join("")}</ul>` : x).join("");
}
async function openAbout() {
  openModal("about-modal");
  await refreshAbout();
}
async function refreshAbout() {
  let r;
  try { r = await api("/api/upgrade"); } catch (e) { $("ab-upgrade").innerHTML = `<div class="err">${esc(e.message)}</div>`; return; }
  $("ab-ver").textContent = r.version;
  $("ab-stage").textContent = /-rc\.\d+$/.test(r.version) ? " · release candidate" : /^0\./.test(r.version) ? " · beta" : "";
  $("ab-runs").textContent = !r.runs_in ? "" : r.runs_in === "bare metal" ? " · runs on bare metal"
    : ` · runs in ${/^([aeiou]|LXC)/i.test(r.runs_in) ? "an" : "a"} ${r.runs_in}`;
  $("ab-changes").innerHTML = mdLite(r.changelog || "") || `<p>No release notes.</p>`;
  const st = r.status || {};
  if (upWatch || st.state === "queued" || st.state === "running") {
    if (!upWatch) upWatch = { id: st.id, to: st.to, sawDown: false };
    renderUpProgress(r);
    return pollUpgrade();
  }
  if (!r.enabled) {
    $("ab-upgrade").innerHTML = `<div class="note">Installing from this page is turned off. To turn it on, run
      <code>sudo ./install.sh --reconfigure</code> on the dashboard's VM.</div>`;
    return;
  }
  const lastFail = st.state === "failed" ? `<div class="up-progress fail" style="margin-bottom:12px"><span>✕</span><div>
      <div class="t1">The last upgrade${st.to ? ` to ${esc(st.to)}` : ""} failed</div>
      <div class="t2">${esc(st.error || "See the log below")}</div></div></div>
      <details data-key="up-log"${detailsOpen("up-log", false)}><summary>Show Log</summary><div class="up-log">${esc(r.log || "")}</div></details><br>` : "";
  $("ab-upgrade").innerHTML = `${lastFail}<div id="ab-gh"><div class="sub"><span class="spin"></span> Looking for new versions…</div></div>
    <details class="ab-more" id="ab-file-box"><summary>Install from a File Instead</summary>
    <label class="dropzone" id="ab-drop">
      <input type="file" id="ab-file" accept=".gz,.tgz,.sig,application/gzip" multiple hidden>
      <span id="ab-file-label">${UP_HINT}</span>
    </label>
    <div class="field" style="margin-top:12px"><label for="ab-pass">Your dashboard password, to confirm</label>
      <input id="ab-pass" type="password" autocomplete="current-password"></div>
    <div class="form-actions"><button class="primary" id="ab-install" disabled>Install</button></div>
    <div class="sub" style="font-size:12px;margin-top:6px">Your settings, VMs and sign-in are kept. The dashboard restarts during the upgrade, for about a minute.</div></details>`;
  upFile = upSig = null;
  // the release's .tar.gz and its .tar.gz.sig, picked or dropped together (the dashboard installs only signed releases)
  const pick = files => {
    for (const f of files || []) {
      if (/\.sig$/i.test(f.name)) upSig = f;
      else if (/\.(tar\.gz|tgz)$/i.test(f.name)) upFile = f;
    }
    $("ab-file-label").innerHTML = upFile
      ? `<b>${esc(upFile.name)}</b> · ${esc(bytes(upFile.size))}<br>${upSig ? `<b>${esc(upSig.name)}</b> (signature)` : `<span class="warn-t">Add its .tar.gz.sig too</span>`} <span class="sub">(click to change)</span>`
      : upSig ? `<b>${esc(upSig.name)}</b> (signature) · now add the .tar.gz` : UP_HINT;
    $("ab-install").disabled = !upFile;
  };
  $("ab-file").addEventListener("change", e => { upFile = upSig = null; pick(e.target.files); });
  const dz = $("ab-drop");
  dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("over"); });
  dz.addEventListener("dragleave", () => dz.classList.remove("over"));
  dz.addEventListener("drop", e => { e.preventDefault(); dz.classList.remove("over"); pick(e.dataTransfer.files); });
  $("ab-install").addEventListener("click", installUpgrade);
  $("ab-pass").addEventListener("keydown", e => { if (e.key === "Enter" && upFile) installUpgrade(); });
  try {
    let rel = await api("/api/releases");
    if (rel.conf?.repo && !rel.checked) { renderReleases(rel); rel = await api("/api/releases/check", {}); }   // just restarted: look now
    renderReleases(rel);
  }
  catch (e) { $("ab-gh").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
}
/* new versions from GitHub: what's there, Install, and where they come from */
let relState = null;
function renderReleases(rel) {
  relState = rel; markUpdate(rel);
  const box = $("ab-gh");
  if (!box) return;
  const c = rel.conf || {}, av = rel.available;
  const when = rel.checked ? `checked ${ago(rel.checked)}` : "not checked yet";
  const day = t => t ? new Date(t).toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" }) : "";
  let top;
  if (!c.repo) top = `<div class="ab-st"><span class="ab-dot"></span><div><b>Not connected to GitHub</b><div class="sub">Set the repository below to get new versions here.</div></div></div>`;
  else if (av) top = `<div class="ab-new">
      <div class="ab-new-h"><b>Version ${esc(av.version)} is available</b><span class="sub">${esc(day(av.published))}${rel.newer.length > 1 ? ` · ${rel.newer.length} versions since yours` : ""}</span></div>
      <div class="changes">${rel.newer.map(n => `${rel.newer.length > 1 ? `<div class="ab-vh">${esc(n.version)}</div>` : ""}${mdLite(n.notes || "") || "<p>No release notes.</p>"}`).join("")}</div>
      <div class="ab-new-f"><button class="primary" id="ab-ginstall">Install ${esc(av.version)}</button></div>
      <div class="sub" style="font-size:12px">Downloaded from GitHub and checked against the release signature first. Your settings are kept; the dashboard restarts for about a minute.</div></div>`;
  else if (rel.error) top = `<div class="ab-st warn"><span class="ab-dot"></span><div><b>Couldn't check GitHub</b><div class="sub">${esc(rel.error)}</div></div><span class="sp"></span><button class="sm" id="ab-check">Check now</button></div>`;
  else top = `<div class="ab-st ok"><span class="ab-dot"></span><div><b>${rel.checked ? "You're up to date" : "Checking GitHub…"}</b><div class="sub">${rel.latest ? `newest on GitHub: ${esc(rel.latest.version)} · ` : rel.checked ? "no releases on GitHub yet · " : ""}${rel.checked ? esc(when) : ""}</div></div><span class="sp"></span><button class="sm" id="ab-check">Check now</button></div>`;
  box.innerHTML = `${top}
    <details class="ab-more"${c.repo ? "" : " open"}><summary>Where Updates Come From${c.repo ? ` <span class="sub">· ${esc(c.repo)}</span>` : ""}</summary>
      <div class="field"><label for="ab-repo">GitHub repository</label><input id="ab-repo" value="${esc(c.repo || "")}" placeholder="owner/name" autocomplete="off" spellcheck="false"></div>
      <div class="field"><label for="ab-token">Access token <span class="sub">· only for a private repository</span></label>
        <input id="ab-token" type="password" autocomplete="off" placeholder="${c.has_token ? "saved · type to replace" : "none"}"></div>
      <div class="sub" style="font-size:12px;margin:-4px 0 10px">A fine-grained token with <b>Contents: Read</b> on just this repository (GitHub → Settings → Developer settings → Fine-grained tokens).</div>
      <label class="check"><input type="checkbox" id="ab-auto"${c.check !== false ? " checked" : ""}> Look for new versions every 6 hours</label>
      <label class="check"><input type="checkbox" id="ab-rc"${c.rc ? " checked" : ""}> Offer release candidates <span class="sub">· test versions before a release</span></label>
      <div class="form-actions">${c.has_token ? `<button id="ab-tokdel">Remove token</button>` : ""}<button class="primary" id="ab-rsave">Save</button></div>
    </details>`;
  $("ab-check")?.addEventListener("click", async e => {
    e.target.disabled = true; e.target.innerHTML = `<span class="spin"></span> Checking`;
    try { renderReleases(await api("/api/releases/check", {})); } catch (err) { toast(err.message, true); e.target.disabled = false; e.target.textContent = "Check now"; }
  });
  const save = async extra => {
    try {
      renderReleases(await api("/api/releases/settings", { repo: $("ab-repo").value, token: $("ab-token").value, check: $("ab-auto").checked, rc: $("ab-rc").checked, ...extra }));
      toast("Saved.");
    } catch (err) { toast(err.message, true); }
  };
  $("ab-rsave").addEventListener("click", () => save());
  $("ab-tokdel")?.addEventListener("click", () => save({ token: "", clear_token: true }));
  $("ab-ginstall")?.addEventListener("click", installRelease);
}
function markUpdate(rel) {        // a dot on the version in the top bar while a new one waits
  const v = rel?.available?.version;
  document.querySelectorAll(".ver, [data-m-about]").forEach(b => { b.classList.toggle("has-update", !!v); b.title = v ? `Version ${v} is available` : "About & Updates"; });
}
async function installRelease() {
  const av = relState?.available; if (!av) return;
  const b = $("ab-ginstall"); b.disabled = true; b.innerHTML = `<span class="spin"></span> Downloading`;
  try {
    const r = await fetch("/api/releases/install", { method: "POST", body: JSON.stringify({ version: av.version }),
      headers: { "X-Homelabmgr": "1", "Content-Type": "application/json" } });
    let j = {}; try { j = await r.json(); } catch {}
    if (r.status === 401) return showLogin();
    if (!r.ok) throw new Error(j.error || `${r.status} ${r.statusText}`);
    upWatch = { id: j.id, to: j.to, sawDown: false };
    lastUpLog = ""; $("ab-upgrade").innerHTML = "";
    renderUpProgress({ status: { state: "queued", to: j.to } });
    pollUpgrade();
  } catch (e) {
    toast(e.message, true);
    b.disabled = false; b.textContent = `Install ${av.version}`;
  }
}
async function installUpgrade() {
  if (!upFile) return;
  if (!/\.(tar\.gz|tgz)$/i.test(upFile.name)) return toast("Choose the release's .tar.gz file.", true);
  const pw = $("ab-pass").value;
  let sig = "";
  if (upSig) {
    if (upSig.size > 512) return toast("That .sig file isn't a release signature.", true);
    sig = btoa(String.fromCharCode(...new Uint8Array(await upSig.arrayBuffer())));
  }
  if (!pw) { $("ab-pass").focus(); return toast("Enter your dashboard password to confirm.", true); }
  $("ab-install").disabled = true; $("ab-install").textContent = "Uploading…";
  try {
    const r = await fetch("/api/upgrade", { method: "POST", body: upFile,
      headers: { "X-Homelabmgr": "1", "Content-Type": "application/gzip", "X-Confirm-Password": encodeURIComponent(pw),
                 ...(sig ? { "X-Upgrade-Signature": sig } : {}) } });
    let j = {}; try { j = await r.json(); } catch {}
    if (r.status === 401) return showLogin();
    if (!r.ok) throw new Error(j.error || `${r.status} ${r.statusText}`);
    upWatch = { id: j.id, to: j.to, sawDown: false };
    lastUpLog = ""; $("ab-upgrade").innerHTML = "";
    renderUpProgress({ status: { state: "queued", to: j.to } });
    pollUpgrade();
  } catch (e) {
    toast(e.message, true);
    $("ab-install").disabled = false; $("ab-install").textContent = "Install";
  }
}
let lastUpLog = "";
/* Built once, then updated in place, so an opened "Show log" stays open and
   keeps its scroll position while the upgrade runs. */
/* the upgrade as plain steps: which one it's on comes from the installer's "==>" lines (or the
   dashboard being down while it restarts) */
const UP_STEPS = [     // [checklist name, what the status line says, the installer lines that mean it's there]
  ["Getting ready", "Getting ready", null],
  ["Checking", "Checking the download", /Signature checked|Not signed by the release key|Archive checked/],
  ["Packages", "Updating system packages", /Installing packages/],
  ["Copying", "Copying the new version", /Creating the homelabmgr service user|Installing files/],
  ["Services", "Setting up the services", /Installing the API service|Web page upgrades|Keeping the web page up|Tailscale:|Scheduling the checks/],
  ["Finishing", "Finishing up", /Adding this VM|welcome page|Writing the nginx site/],
  ["Reloading", "Reloading the page", null],
];
function upStep(lines, down, state) {
  // the installer restarts the dashboard while it sets up the services, so being unreachable is that step;
  // and the bar only ever moves forward (a reply after the restart can carry an older log line)
  let n = 0;
  for (const l of lines) UP_STEPS.forEach(([, , re], i) => { if (re && re.test(l) && i > n) n = i; });
  if (down) n = Math.max(n, 4);
  if (upWatch) n = upWatch.step = Math.max(n, upWatch.step || 0);
  return n;
}
function renderUpProgress(r, down = false) {
  const st = r.status || {}, to = esc(upWatch?.to || st.to || "");
  const mine = !upWatch?.id || st.id === upWatch.id;
  if (r.log && mine && st.state && st.state !== "queued") lastUpLog = r.log;   // not the previous upgrade's log
  const lines = lastUpLog.split("\n").map(l => l.trim()).filter(l => l && !l.startsWith("###"));
  const last = (lines[lines.length - 1] || "").replace(/^==> /, "").replace(/^!! /, "");
  const done = st.state === "done", failed = !down && st.state && !["queued", "running", "done"].includes(st.state);
  const step = done ? UP_STEPS.length : upStep(lines, down, st.state);
  const pct = done ? 100 : Math.round((step + .5) / UP_STEPS.length * 100);
  const cls = done ? "ok" : failed ? "fail" : "";
  const t1 = done ? `Updated to ${to}` : failed ? `The upgrade to ${to} didn't finish` : `Updating to ${to}`;
  const t2 = done ? "All done. Reloading the page…" : failed ? (st.error && st.error !== "see the log" ? st.error : last || "Nothing was changed. The log below says why.")
    : down ? "The dashboard is restarting with the new version. This page comes back on its own." : `${UP_STEPS[step][1]}…`;

  const box = $("ab-upgrade");
  if (!box.querySelector(".up-live")) {
    box.innerHTML = `<div class="up-live up-card">
        <div class="up-top"><span class="up-ic"></span><div style="min-width:0"><div class="t1"></div><div class="t2"></div></div><span class="up-pct"></span></div>
        <div class="up-bar"><i></i></div>
        <ol class="up-steps">${UP_STEPS.map(([t]) => `<li>${esc(t)}</li>`).join("")}</ol>
        <div class="sub up-note">It takes about a minute. You can leave this page; the upgrade keeps going.</div></div>
      <details class="uplog" hidden><summary>Show Details</summary><div class="up-log"></div></details>
      <div class="form-actions up-retry" style="margin-top:12px" hidden><button id="ab-retry">Try again</button></div>`;
    $("ab-retry").addEventListener("click", () => { upWatch = null; lastUpLog = ""; refreshAbout(); });
  }
  const card = box.querySelector(".up-live");
  card.className = `up-live up-card ${cls}`;
  card.querySelector(".up-ic").innerHTML = done ? "✓" : failed ? "✕" : `<span class="spin"></span>`;
  card.querySelector(".t1").textContent = t1.replace(/&amp;/g, "&");
  card.querySelector(".t2").textContent = t2;
  card.querySelector(".up-pct").textContent = failed ? "" : `${pct}%`;
  card.querySelector(".up-bar > i").style.width = `${failed ? Math.max(pct, 8) : pct}%`;
  card.querySelectorAll(".up-steps li").forEach((li, i) => { li.className = i < step || done ? "did" : i === step && !failed ? "now" : i === step ? "stop" : ""; });
  card.querySelector(".up-note").hidden = done || failed;
  const det = box.querySelector(".uplog"), pre = box.querySelector(".up-log");
  det.hidden = !lastUpLog;
  if (pre.textContent !== lastUpLog) {
    const atBottom = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 20;
    pre.textContent = lastUpLog;
    if (atBottom) pre.scrollTop = pre.scrollHeight;     // follow new lines unless you've scrolled up
  }
  box.querySelector(".up-retry").hidden = !failed;
}
async function pollUpgrade() {
  clearTimeout(upTimer);
  if (!upWatch) return;
  let r = null;
  try {
    const resp = await fetch("/api/upgrade", { cache: "no-store" });
    if (resp.status === 401) { upWatch = null; return showLogin(); }
    if (resp.ok) r = await resp.json();
  } catch {}
  if (!r) {                                     // API restarting
    upWatch.sawDown = true;
    renderUpProgress({ status: { state: "running" } }, true);
  } else {
    const st = r.status || {};
    const mine = !upWatch.id || st.id === upWatch.id;
    if (mine && st.state === "done" && r.version === upWatch.to) {
      renderUpProgress(r);
      setTimeout(() => location.reload(), 1500);
      upWatch = null; return;
    }
    if (mine && st.state === "failed") { renderUpProgress(r); upWatch = null; return; }
    renderUpProgress(r);
  }
  upTimer = setTimeout(pollUpgrade, 2000);
}

document.querySelectorAll(".modal").forEach(m => m.addEventListener("mousedown", e => { if (e.target === m) closeModalId(m.id); }));
$("c-ok").addEventListener("click", () => answer(true));
$("c-cancel").addEventListener("click", () => answer(false));
$("confirm-modal").addEventListener("keydown", e => { if (e.key === "Enter" && e.target.tagName !== "BUTTON") { e.preventDefault(); answer(true); } });
$("about-btn").addEventListener("click", openAbout);
$("settings-btn").addEventListener("click", () => App.current().page === "settings" ? showDashboard()
  : App.vt("forward", () => { openSettingsPage(); showView(); }));
$("settings-back").addEventListener("click", () => App.vt("back", () => {
  const cur = App.current();
  if (phone.matches && cur.page === "settings" && settingsItems().includes(cur.sub)) openSettingsPage();   // back to the list
  else showDashboard();
  showView();
}));
document.addEventListener("click", e => {
  const t = e.target;
  const at = t.closest("[data-apptab]");
  if (at) {
    const ids = App.shown().map(x => x.id), cur = App.current();
    const from = cur.page === "settings" ? -1 : ids.indexOf(cur.tab?.id), to = ids.indexOf(at.dataset.apptab);
    if (from === to && !App.detail._close) return;
    return App.vt(to > from ? "right" : "left", () => { App.detail.close(false); showTab(at.dataset.apptab); showView(); });
  }
  const st = t.closest("[data-stab]"); if (st) return App.vt("forward", () => { openSettingsPage(st.dataset.stab); showView(); });
  if (t.closest("[data-m-about]")) return openAbout();
  if (t.closest("[data-m-logout]")) return logout();
  const cl = t.closest("[data-close]"); if (cl) return closeModalId(cl.dataset.close);
  const cp = t.closest("[data-copy]"); if (cp) return copyText($(cp.dataset.copy).textContent, cp);
});
document.addEventListener("keydown", e => { if (e.key === "Escape") document.querySelectorAll(".modal.open").forEach(m => closeModalId(m.id)); });
$("s-names-save").addEventListener("click", changeServerName);
$("s-https-btn").addEventListener("click", toggleHttps);
/* Settings → Backup → Automatic Backups: the same file, on a schedule, to an SMB share (server/autobackup.py) */
async function loadAutoBackup() {
  try { renderAutoBackup(await api("/api/autobackup")); }
  catch (e) { $("ab-auto-box").innerHTML = `<div class="err">${esc(e.message)}</div>`; }
}
let abTimer = null;
function renderAutoBackup(r, keepForm) {
  const c = r.conf || {}, last = r.last, ok = r.last_ok, box = $("ab-auto-box");
  const when = t => new Date(t * 1000).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const kb = n => n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`;
  const status = r.running ? `<div class="ab-st"><span class="spin"></span><div><b>Backing up…</b><div class="sub">making the file and copying it to the share</div></div></div>`
    : last && !last.ok ? `<div class="ab-st warn"><span class="ab-dot"></span><div><b>The last backup failed</b><div class="sub">${esc(last.error || "")} · ${esc(when(last.at))}${ok ? ` · last good one ${esc(when(ok.at))}` : ""}</div></div><span class="sp"></span><button class="sm" id="ab-now">Back up now</button></div>`
    : last ? `<div class="ab-st ok"><span class="ab-dot"></span><div><b>Last backup ${esc(when(last.at))}</b><div class="sub">${esc(last.file)} · ${kb(last.size)} · ${last.kept} kept on the share${r.next ? ` · next ${esc(when(r.next))}` : ""}</div></div><span class="sp"></span><button class="sm" id="ab-now">Back up now</button></div>`
    : c.enabled ? `<div class="ab-st"><span class="ab-dot"></span><div><b>No backup yet</b><div class="sub">${r.next ? `first one ${esc(when(r.next))}` : ""}</div></div><span class="sp"></span><button class="sm" id="ab-now">Back up now</button></div>`
    : `<div class="ab-st"><span class="ab-dot"></span><div><b>Off</b><div class="sub">Turn it on to copy a backup to a share, like a folder on your NAS, on a schedule.</div></div></div>`;
  const bd = $("ab-badge");
  if (bd) [bd.textContent, bd.className] = r.running ? ["Running", "badge b-info"] : last && !last.ok ? ["Last One Failed", "badge b-warn"]
    : c.enabled ? ["On", "badge b-ok"] : ["Off", "badge b-muted"];
  clearTimeout(abTimer);
  if (r.running) abTimer = setTimeout(loadAutoBackup, 2000);
  if (keepForm && $("ab-form")) { box.querySelector(".ab-status").innerHTML = status; wireNow(); return; }
  const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  box.innerHTML = `<div class="ab-status">${status}</div>
    <div id="ab-form">
      <label class="check" style="margin:14px 0 10px"><input type="checkbox" id="ab-on"${c.enabled ? " checked" : ""}> Back up automatically</label>
      <div class="field"><label for="ab-path">Share and folder</label><input id="ab-path" value="${esc(c.path || "")}" placeholder="//nas.example.lan/backups/homelab" spellcheck="false" autocomplete="off"></div>
      <div class="row2b">
        <div class="field"><label for="ab-user">Username</label><input id="ab-user" value="${esc(c.username || "")}" spellcheck="false" autocomplete="off"></div>
        <div class="field"><label for="ab-pass">Password</label><input id="ab-pass" type="password" autocomplete="new-password" placeholder="${c.has_password ? "saved · type to replace" : ""}"></div>
        <div class="field"><label for="ab-dom">Domain <span class="sub">(usually blank)</span></label><input id="ab-dom" value="${esc(c.domain || "")}" spellcheck="false" autocomplete="off"></div>
        <div class="field"><label for="ab-phrase">Backup passphrase <span class="sub">(8+ characters)</span></label><input id="ab-phrase" type="password" autocomplete="new-password" placeholder="${c.has_passphrase ? "saved · type to replace" : ""}"></div>
      </div>
      <div class="sub" style="font-size:12px;margin:-2px 0 12px">The passphrase is saved on the dashboard's VM so backups can run on their own. Keep a copy somewhere safe too: you need it to restore.</div>
      <div class="row2b">
        <div class="field"><label for="ab-every">How often</label><div class="ab-when">
          <select id="ab-every"><option value="daily"${c.every !== "weekly" ? " selected" : ""}>Every day</option><option value="weekly"${c.every === "weekly" ? " selected" : ""}>Every week on</option></select>
          <select id="ab-day"${c.every === "weekly" ? "" : " hidden"}>${days.map((d, i) => `<option value="${i}"${+c.day === i ? " selected" : ""}>${d}</option>`).join("")}</select>
          <span class="sub">at</span><input id="ab-at" type="time" value="${esc(c.at || "03:15")}"></div></div>
        <div class="field"><label for="ab-keep">Keep the newest</label><div class="ab-when"><input id="ab-keep" type="number" min="1" max="365" value="${+c.keep || 14}" style="width:6em"><span class="sub">backups on the share; older ones are deleted</span></div></div>
      </div>
      <div class="sub" id="ab-msg" style="font-size:12.5px;min-height:18px"></div>
      <div class="form-actions"><button id="ab-test">Test the share</button><button class="primary" id="ab-save">Save</button></div>
    </div>`;
  const body = () => ({ enabled: $("ab-on").checked, path: $("ab-path").value, username: $("ab-user").value, password: $("ab-pass").value,
    domain: $("ab-dom").value, passphrase: $("ab-phrase").value, every: $("ab-every").value, day: +$("ab-day").value, at: $("ab-at").value, keep: +$("ab-keep").value });
  $("ab-every").addEventListener("change", e => { $("ab-day").hidden = e.target.value !== "weekly"; });
  $("ab-test").addEventListener("click", async e => {
    const b = e.target, msg = $("ab-msg");
    b.disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Connecting…`;
    try { const t = await api("/api/autobackup/test", body()); msg.className = "sub c-ok"; msg.textContent = "✓ " + t.text; }
    catch (err) { msg.className = "sub c-warn"; msg.textContent = err.message; }
    b.disabled = false;
  });
  $("ab-save").addEventListener("click", async () => {
    try { renderAutoBackup(await api("/api/autobackup/save", body())); toast("Saved."); }
    catch (err) { $("ab-msg").className = "sub c-warn"; $("ab-msg").textContent = err.message; }
  });
  wireNow();
  function wireNow() {
    $("ab-now")?.addEventListener("click", async e => {
      e.target.disabled = true;
      try { renderAutoBackup(await api("/api/autobackup/run", {}), true); } catch (err) { toast(err.message, true); e.target.disabled = false; }
    });
  }
}
$("b-download").addEventListener("click", downloadBackup);
$("b-restore").addEventListener("click", () => { $("b-file").value = ""; $("b-file").click(); });
$("b-file").addEventListener("change", e => { const f = e.target.files[0]; if (f) restoreBackup(f); });
$("login-form").addEventListener("submit", login);
$("logout").addEventListener("click", logout);
$("whoami").addEventListener("click", () => openSettingsPage("users"));     // your name → your account
$("whoami").title = "Your account";

// a background tab skips its refreshes; catch up as soon as it's looked at again
document.addEventListener("visibilitychange", () => { if (!document.hidden && started) App.each(t => t.refresh?.()); });

// settings this browser kept for layouts that no longer exist (folded cards, Rows/Grid, folded vSphere/TrueNAS)
try { ["homelabmgr-expanded", "homelabmgr-layout", "homelabmgr-vs-open", "homelabmgr-tn-open"].forEach(k => localStorage.removeItem(k)); } catch {}
// boot: already signed in (cookie)? otherwise show the sign-in form
document.addEventListener("DOMContentLoaded", () => fetch("/api/me", { cache: "no-store" })
  .then(r => r.ok ? r.json() : Promise.reject())
  .then(j => j.user ? startApp(j.user) : showLogin())
  .catch(() => showLogin()));


App.registerSettings({ title: "General", items: [["web", "Web Address & HTTPS"], ["appearance", "Appearance"], ["users", "Users"],
                       ["integrations", "Integrations"], ["backup", "Backup"]], onOpen: () => { loadUsers(); loadAutoBackup(); $("br-name").value = brandNow.name; } });

/* ---------- the app's name and logo (Settings → Appearance); public, so the sign-in page shows them ---------- */
let brandNow = { name: "HomeLab Manager", logo: "logo.svg" };
function applyBrand(b) {
  brandNow = b;
  document.title = b.name;
  document.querySelectorAll("[data-brand-name]").forEach(e => e.textContent = b.name);
  document.querySelectorAll("img[data-brand-logo]").forEach(e => e.src = b.logo);
  $("favicon").href = b.logo;
  $("br-reset").disabled = !b.custom_logo;
  try { localStorage.setItem("homelabmgr-brand", JSON.stringify({ name: b.name, logo: b.logo, theme: b.theme, hidden_tabs: b.hidden_tabs })); } catch {}
  if (b.theme) setTheme(b.theme);
  if (Array.isArray(b.hidden_tabs)) setHiddenTabs(b.hidden_tabs);
}
/* Settings → Appearance → Tabs. A tab that's hidden stops; one shown again starts. Nothing in either is touched. */
function setHiddenTabs(list) {
  const next = new Set(list);
  document.querySelectorAll("[data-tab-on]").forEach(c => c.checked = !next.has(c.dataset.tabOn));
  if (next.size === App.hidden.size && [...next].every(x => App.hidden.has(x))) return;
  const was = App.hidden;
  App.hidden = next;
  if (!started) return;
  App.each(t => { if (next.has(t.id) && !was.has(t.id)) t.stop?.(); else if (!next.has(t.id) && was.has(t.id)) t.start?.(); });
  const cur = location.hash.replace(/^#\/?/, "").split("/")[0];
  if (next.has(cur)) history.replaceState(null, "", location.pathname + location.search);
  buildNav(); showView();
  App.each(t => t.id === "dashboard" && t.render?.());
}
function setTheme(t) {
  t = t === "glass" ? "glass" : "default";
  if (t === "default") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = t;
  try { localStorage.setItem("homelabmgr-theme", t); } catch {}
  document.querySelectorAll('input[name="br-theme"]').forEach(r => r.checked = r.value === t);
}
try { const b = JSON.parse(localStorage.getItem("homelabmgr-brand")); if (b?.name) applyBrand(b); } catch {}   // no flash of the default
fetch("/api/brand").then(r => r.ok ? r.json() : null).then(b => b && applyBrand(b)).catch(() => {});
/* The installable app's icons (home screen, app list) come from the logo. The page draws them, since
   the server has no image library, whenever the logo has changed since they were last made. */
let appIconsBusy = false;
async function sendIcon(size, key, c) {
  const blob = await new Promise(r => c.toBlob(r, "image/png"));
  const r = await fetch(`/api/brand/icon?s=${size}&from=${encodeURIComponent(key)}`,
    { method: "POST", headers: { "X-Homelabmgr": "1", "Content-Type": "image/png" }, body: blob });
  if (!r.ok) throw new Error(`app icon ${size}: ${r.status}`);
}
/* The alert's small icon in the phone's status bar: Android shows only its shape, in white. So the
   logo's background is cut away (its transparent parts, or else the colour it has around its edges)
   and what's left becomes a white outline of it. */
function badgeFrom(img, w, h) {
  const px = 96, c = document.createElement("canvas"); c.width = c.height = px;
  const ctx = c.getContext("2d"), box = px * 0.9, k = Math.min(box / w, box / h);
  const x0 = Math.round((px - w * k) / 2), y0 = Math.round((px - h * k) / 2), x1 = px - 1 - x0, y1 = px - 1 - y0;
  ctx.drawImage(img, x0, y0, px - 2 * x0, px - 2 * y0);
  const d = ctx.getImageData(0, 0, px, px), p = d.data, n = px * px;
  const edge = [];                                 // the logo's own edges (just inside them, past any blur)
  for (let x = x0 + 1; x < x1; x++) edge.push((y0 + 1) * px + x, (y1 - 1) * px + x);
  for (let y = y0 + 1; y < y1; y++) edge.push(y * px + x0 + 1, y * px + x1 - 1);
  const opaqueEdge = edge.filter(i => p[i * 4 + 3] > 200);
  const bg = new Uint8Array(n);                    // 1: background
  let dist = null;                                 // how far a pixel's colour is from the background's
  for (let i = 0; i < n; i++) { const x = i % px, y = (i - x) / px; if (x <= x0 || x >= x1 || y <= y0 || y >= y1) bg[i] = 1; }
  if (opaqueEdge.length > edge.length / 2) {       // a picture with its own background: flood it from the edges
    const avg = [0, 1, 2].map(j => opaqueEdge.reduce((t, i) => t + p[i * 4 + j], 0) / opaqueEdge.length);
    dist = i => Math.hypot(p[i * 4] - avg[0], p[i * 4 + 1] - avg[1], p[i * 4 + 2] - avg[2]);
    const near = i => p[i * 4 + 3] < 40 || dist(i) < 60;
    const stack = edge.filter(near);
    stack.forEach(i => { bg[i] = 1; });
    while (stack.length) {
      const i = stack.pop(), x = i % px, y = (i - x) / px;
      for (const j of [x > 0 ? i - 1 : -1, x < px - 1 ? i + 1 : -1, y > 0 ? i - px : -1, y < px - 1 ? i + px : -1])
        if (j >= 0 && !bg[j] && near(j)) { bg[j] = 1; stack.push(j); }
    }
  }
  let on = 0;
  for (let i = 0; i < n; i++) {
    // soft edges: a pixel close to the background's colour (the logo's anti-aliased rim) is partly see-through
    const a = bg[i] ? 0 : dist ? Math.round(p[i * 4 + 3] * Math.min(1, Math.max(0, (dist(i) - 35) / 70))) : p[i * 4 + 3];
    p[i * 4] = p[i * 4 + 1] = p[i * 4 + 2] = 255; p[i * 4 + 3] = a;
    if (a > 128) on++;
  }
  if (on < n * 0.03 || on > n * 0.85) return badgeFrom.fallback(px);   // nothing sensible left: a plain shape
  ctx.putImageData(d, 0, 0);
  return c;
}
badgeFrom.fallback = px => {                       // a simple house, like the default logo
  const c = document.createElement("canvas"); c.width = c.height = px;
  const ctx = c.getContext("2d"); ctx.fillStyle = "#fff";
  ctx.beginPath(); ctx.moveTo(px * .5, px * .1); ctx.lineTo(px * .92, px * .48); ctx.lineTo(px * .8, px * .48); ctx.lineTo(px * .8, px * .9);
  ctx.lineTo(px * .2, px * .9); ctx.lineTo(px * .2, px * .48); ctx.lineTo(px * .08, px * .48); ctx.closePath(); ctx.fill();
  return c;
};
async function makeAppIcons() {
  const key = brandNow.logo_key;
  if (!started || !key || brandNow.icons_from === key || appIconsBusy) return;
  appIconsBusy = true;
  try {
    const img = new Image(); img.src = brandNow.logo; await img.decode();
    const w = img.naturalWidth || 512, h = img.naturalHeight || 512;
    for (const [size, px, margin] of [["192", 192, 0.08], ["512", 512, 0.08], ["m512", 512, 0.18]]) {
      const c = document.createElement("canvas"); c.width = c.height = px;
      const ctx = c.getContext("2d"); ctx.imageSmoothingQuality = "high";
      ctx.fillStyle = "#0e1115"; ctx.fillRect(0, 0, px, px);
      const box = px * (1 - 2 * margin), k = Math.min(box / w, box / h);
      ctx.drawImage(img, (px - w * k) / 2, (px - h * k) / 2, w * k, h * k);
      await sendIcon(size, key, c);
    }
    await sendIcon("badge", key, badgeFrom(img, w, h));

    brandNow.icons_from = key;
  } catch (e) { console.warn("Couldn't make the app icons:", e); }
  finally { appIconsBusy = false; }
}
$("br-save").addEventListener("click", async () => {
  try { applyBrand(await api("/api/brand", { name: $("br-name").value })); $("br-name").value = brandNow.name; toast("Name saved."); }
  catch (e) { toast(e.message, true); }
});
$("br-name").addEventListener("keydown", e => { if (e.key === "Enter") $("br-save").click(); });
document.querySelectorAll('input[name="br-theme"]').forEach(r => r.addEventListener("change", async () => {
  const was = brandNow.theme || "default";
  setTheme(r.value);                          // show it straight away; put it back if saving fails
  try { applyBrand(await api("/api/brand", { theme: r.value })); toast(`Theme: ${r.value === "glass" ? "Frosted Glass" : "Default"}.`); }
  catch (e) { setTheme(was); toast(e.message, true); }
}));
document.querySelectorAll("[data-tab-on]").forEach(c => c.addEventListener("change", async () => {
  const hide = [...document.querySelectorAll("[data-tab-on]")].filter(x => !x.checked).map(x => x.dataset.tabOn);
  const label = App.tabs.find(t => t.id === c.dataset.tabOn)?.label || "Tab";
  try { applyBrand(await api("/api/brand", { hidden_tabs: hide })); toast(`${label} tab ${c.checked ? "shown" : "hidden"}.`); }
  catch (e) { c.checked = !c.checked; toast(e.message, true); }
}));
$("br-upload").addEventListener("click", () => $("br-file").click());
$("br-file").addEventListener("change", async () => {
  const f = $("br-file").files[0]; $("br-file").value = "";
  if (!f) return;
  if (f.size > 1024 * 1024) return toast("Use a picture under 1 MB.", true);
  try {
    const r = await fetch("/api/brand/logo", { method: "POST", headers: { "X-Homelabmgr": "1", "Content-Type": f.type || "application/octet-stream" }, body: f });
    const j = await r.json().catch(() => ({}));
    if (r.status === 413) throw new Error("That picture is too big to upload; use one under 1 MB.");
    if (!r.ok) throw new Error(j.error || `${r.status} ${r.statusText}`);
    applyBrand(j); toast("Logo updated."); makeAppIcons();
  } catch (e) { toast(e.message, true); }
});
$("br-reset").addEventListener("click", async () => {
  try { applyBrand(await api("/api/brand", { reset_logo: true })); toast("Back to the default logo."); makeAppIcons(); } catch (e) { toast(e.message, true); }
});

/* ---------- Settings → Users: every account can use the whole app; super admins also manage accounts ---------- */
let usersInfo = null;
async function loadUsers() {
  try { usersInfo = await api("/api/users"); } catch { return; }
  const u = usersInfo, sup = u.super;
  const uc = $("u-count"); if (uc) uc.textContent = plural(u.users.length, "Account");
  $("u-list").innerHTML = u.users.map(x => `<li><span><b>${esc(x.name)}</b>
      ${x.super ? ` <span class="badge b-info">Super admin</span>` : ""}${x.me ? ` <span class="sub">(you)</span>` : ""}
      <span class="sub"> · ${x.last_login ? `signed in ${esc(ago(x.last_login))}` : "hasn't signed in yet"}</span></span>
      ${x.me ? `<button class="ghost sm" data-u-mypw>Change password</button>` : ""}
      ${sup && !x.me ? `<span style="display:flex;gap:6px">
        <button class="ghost sm" data-u-reset="${esc(x.name)}">Reset password</button>
        <button class="ghost sm" data-u-super="${esc(x.name)}" data-on="${x.super ? 0 : 1}">${x.super ? "Remove super admin" : "Make super admin"}</button>
        <button class="ghost sm danger" data-u-del="${esc(x.name)}">Delete</button></span>` : ""}</li>`).join("");
  $("u-add-btn").hidden = !sup;
}
async function userChange(path, body, done) {
  try { await api(path, body); toast(done); loadUsers(); } catch (e) { toast(e.message, true); }
}
$("u-mine").addEventListener("submit", async ev => {
  ev.preventDefault();
  if ($("u-new").value !== $("u-new2").value) return toast("The new passwords don't match.", true);
  try {
    await api("/api/users/password", { current: $("u-cur").value, password: $("u-new").value });
    $("u-mine").reset(); closeModalId("pw-modal"); toast("Password changed.");
  } catch (e) { toast(e.message, true); }
});
$("u-add").addEventListener("submit", async ev => {
  ev.preventDefault();
  if ($("u-pw").value !== $("u-pw2").value) return toast("The passwords don't match.", true);
  const name = $("u-name").value.trim();
  try {
    await api("/api/users/create", { username: name, password: $("u-pw").value, super: $("u-super").checked });
    $("u-add").reset(); closeModalId("acct-modal"); toast(`Added ${name}.`); loadUsers();
  } catch (e) { toast(e.message, true); }
});
$("u-add-btn").addEventListener("click", () => { $("u-add").reset(); openModal("acct-modal"); setTimeout(() => $("u-name").focus(), 0); });
document.addEventListener("click", async e => {
  const t = e.target; if (!(t instanceof Element)) return;
  if (t.closest("[data-u-mypw]")) { $("u-mine").reset(); openModal("pw-modal"); setTimeout(() => $("u-cur").focus(), 0); return; }
  const rs = t.closest("[data-u-reset]");
  if (rs) {
    const name = rs.dataset.uReset;
    if (!await ask({ title: `Reset ${name}'s Password?`, ok: "Reset",
        html: `<p>They'll be signed out everywhere and need this new password.</p>
          <div class="field"><label for="u-reset-pw">New password for ${esc(name)}</label><input id="u-reset-pw" type="password" autocomplete="new-password"></div>` })) return;
    return userChange("/api/users/password", { username: name, password: $("u-reset-pw").value }, `${name}'s password was reset.`);
  }
  const sp = t.closest("[data-u-super]");
  if (sp) return userChange("/api/users/super", { username: sp.dataset.uSuper, super: sp.dataset.on === "1" },
                            sp.dataset.on === "1" ? `${sp.dataset.uSuper} is now a super admin.` : `${sp.dataset.uSuper} is no longer a super admin.`);
  const dl = t.closest("[data-u-del]");
  if (dl && await ask({ title: `Delete ${dl.dataset.uDel}?`, ok: "Delete", danger: true,
      html: `<p>They're signed out at once and can't sign in again.</p>` }))
    return userChange("/api/users/delete", { username: dl.dataset.uDel }, `Deleted ${dl.dataset.uDel}.`);
});
