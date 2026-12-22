/* HomeLab Manager: the Sites section of the Network tab. Reverse proxies: an address (example.home.lan)
   that nginx forwards to a server on the LAN, with HTTPS from the app's certificate authority.
   The API saves the list; a root service writes nginx's config, tests it and reloads. */
"use strict";
(() => {
  let st = null, timer = null, editing = null, httpsTouched = false, detectSeq = 0;

  async function load() {
    clearTimeout(timer);
    try { st = await api("/api/sites"); render(); }
    catch (e) { $("st-main").innerHTML = `<div class="empty-state">Couldn't load sites (${esc(e.message)})</div>`; }
    const busy = ["queued", "running"].includes(st?.apply?.state);
    if (App.isSection("sites")) timer = setTimeout(load, busy ? 1000 : 30000);
  }

  const appName = () => st?.app?.names?.[0] || "";
  const domainText = () => (st?.domains || []).map(d => "." + d).join(" or ");

  function banner() {
    const a = st.apply || {};
    if (!st.can_change) return `<div class="st-banner warn">Changes from the web page are turned off, so sites can't be changed here.
      Run <code>sudo ./install.sh --reconfigure</code> on the app's VM and allow them.</div>`;
    if (a.state === "queued" || a.state === "running") return `<div class="st-banner"><span class="spin"></span> Applying your changes to nginx…</div>`;
    if (a.state === "failed") return `<div class="st-banner bad"><span>nginx didn't accept the last change, so the sites
      are still as they were before it.</span> <button data-st-apply>Try again</button>
      <details data-key="st-log"${detailsOpen("st-log", false)}><summary>What nginx Said</summary><pre>${esc(a.log || a.error || "")}</pre></details></div>`;
    if (st.pending) return `<div class="st-banner warn"><span>Some changes haven't reached nginx yet.</span> <button data-st-apply>Apply now</button></div>`;
    return "";
  }

  function row(s) {
    const active = (st.apply?.active || []).includes(s.name);
    const dot = !s.enabled ? "off" : s.up ? "up" : "down";
    const status = !s.enabled ? `<span class="sub">off</span>`
      : !s.up ? `<span class="bad-t">${esc(s.host)}:${s.port} isn't answering</span>`
      : !active && st.apply?.state === "done" ? `<span class="warn-t">not active yet</span>` : `<span class="good">working</span>`;
    const dns = !s.enabled || s.dns_ok ? ""
      : s.alias ? `<div class="st-dns">Network → DNS added the alias <b>${esc(s.alias)}</b> → <b>${esc(appName())}</b>.
          It can take a minute or two (or a DNS cache flush) to work.</div>`
      : `<div class="st-dns">Add a DNS record so <b>${esc(s.name)}</b> leads here:
        a CNAME to <b>${esc(appName())}</b>${st.vm?.ip ? ` (or an A record to <b>${esc(st.vm.ip)}</b>)` : ""}.
        Or add its zone in Settings → DNS zones, and Network → DNS adds it for you.</div>`;
    const dis = st.can_change ? "" : " disabled";
    return `<article class="st-row${s.enabled ? "" : " is-off"}">
      <span class="st-ic ${dot}" title="${dot === "up" ? "The server is answering" : dot === "down" ? "The server isn't answering" : "Turned off"}">${GLOBE}<span class="st-dot ${dot}"></span></span>
      <div class="st-main">
        <div class="st-name">${s.enabled ? `<a href="https://${esc(s.name)}/" target="_blank" rel="noopener">${esc(s.name)}</a>` : esc(s.name)}
          <span class="st-arrow">→</span> <span class="mono">${s.https ? "https" : "http"}://${esc(s.host)}:${s.port}</span></div>
        <div class="st-sub">${status}${s.lan_only ? "" : ` · <span class="warn-t">open to any network</span>`}</div>
        ${dns}
      </div>
      <div class="st-actions">
        <button class="ghost sm" data-st-toggle="${esc(s.id)}"${dis}>${s.enabled ? "Turn off" : "Turn on"}</button>
        <button class="ghost sm" data-st-edit="${esc(s.id)}"${dis}>Edit</button>
        <button class="ghost sm danger" data-st-del="${esc(s.id)}"${dis}>Delete</button>
      </div>
    </article>`;
  }

  /* phones: a list of site names; tapping one opens a page for it */
  let detail = null;     // a site's id, or "app" for this app's own address
  const CHEV = `<svg class="m-chev" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>`;
  function phoneRow(s) {
    const dot = !s.enabled ? "off" : s.up ? "ok" : "bad";
    const sub = !s.enabled ? "off" : !s.up ? "not answering" : `${s.https ? "https" : "http"}://${s.host}:${s.port}`;
    const ic = dot === "ok" ? "up" : dot === "bad" ? "down" : "off";
    return `<div class="m-row" data-st-open="${esc(s.id)}" role="button" tabindex="0"><span class="st-ic sm ${ic}">${GLOBE}<span class="st-dot ${ic}"></span></span>
      <span class="m-row-t"><b>${esc(s.name)}</b><span>${esc(sub)}</span></span>${CHEV}</div>`;
  }
  function render() {
    if (!st) return;
    $("st-banner").innerHTML = banner();
    if (App.isPhone()) {
      const site = detail && detail !== "app" ? st.sites.find(s => s.id === detail) : null;
      if (detail && !site && detail !== "app") detail = null;
      $("sites-view").classList.toggle("m-detail", !!detail);
      if (detail) {
        $("mob-title").textContent = site ? site.name : "This app";
        $("st-main").innerHTML = `<button type="button" class="m-back" data-st-back>‹ Sites</button>
          <div class="st-list m-st-detail">${site ? row(site) : appRow()}</div>`;
        return;
      }
      if (App.isSection("sites")) $("mob-title").textContent = "Network";
      const list = [...st.sites].sort((a, b) => (b.enabled - a.enabled) || a.name.localeCompare(b.name));
      $("st-main").innerHTML = `<div class="m-list"><div class="m-row" data-st-open="app" role="button" tabindex="0"><span class="st-ic sm app">${HOME_IC}<span class="st-dot up"></span></span>
          <span class="m-row-t"><b>${esc((st.app.names || [])[0] || "This app")}</b><span>this app · built in</span></span>${CHEV}</div>
          ${list.map(phoneRow).join("")}</div>`
        + (list.length ? "" : `<div class="empty-state" style="padding:30px 16px"><h3>No Sites Yet</h3><p>Tap + to give a server on your network an address of its own.</p></div>`);
      return;
    }
    $("sites-view").classList.remove("m-detail");
    $("st-add").disabled = !st.can_change;
    const list = [...st.sites].sort((a, b) => (b.enabled - a.enabled) || a.name.localeCompare(b.name));
    const builtIn = appRow();
    $("st-main").innerHTML = `<div class="st-list">${builtIn}${list.map(row).join("")}</div>`
      + (list.length ? "" : `<div class="empty-state" style="padding:40px 24px"><h3>No Sites Yet</h3>
          <p>Add one to give a server on your network an address of its own, with HTTPS.</p></div>`);
  }
  const GLOBE = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c2.5 2.7 3.8 5.7 3.8 9s-1.3 6.3-3.8 9c-2.5-2.7-3.8-5.7-3.8-9S9.5 5.7 12 3z"/></svg>`;
  const HOME_IC = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 11l9-7 9 7M5 10v10h14V10"/></svg>`;
  function appRow() {
    return `<article class="st-row builtin">
        <span class="st-ic app" title="This app">${HOME_IC}<span class="st-dot up"></span></span>
        <div class="st-main"><div class="st-name">${esc((st.app.names || []).join(", "))} <span class="st-arrow">→</span> <span class="sub">this app</span></div>
          <div class="st-sub"><span class="badge b-info">Built in</span> <span class="sub">Change its address in Settings → Web address &amp; HTTPS</span></div></div>
      </article>`;
  }

  /* ---------- add / edit ---------- */
  function openSite(s = null) {
    editing = s; httpsTouched = !!s;
    $("st-title").textContent = s ? `Edit ${s.name}` : "Add a Site";
    $("st-save").textContent = s ? "Save" : "Add site";
    $("st-name").value = s?.name || ""; $("st-host").value = s?.host || ""; $("st-port").value = s?.port || "";
    $("st-https").checked = !!s?.https; $("st-lan").checked = s ? s.lan_only !== false : true;
    $("st-more").open = !!s && (s.https || s.lan_only === false);
    $("st-name-hint").textContent = st?.domains?.length ? `Has to end in ${domainText()}` : "";
    $("st-name").placeholder = "example" + (domainText().split(" ")[0] || ".home.lan");   // in your own domain
    $("st-detect").innerHTML = "";
    openModal("site-modal");
    setTimeout(() => $("st-name").focus(), 0);
    if (s) detect();
  }

  /* "http://192.168.1.50:8080/" pasted into Forward to: split it into host, port and scheme */
  function splitUrl() {
    const v = $("st-host").value.trim();
    const m = v.match(/^(https?):\/\/([^/:\s]+)(?::(\d+))?/i) || v.match(/^()([^/:\s]+):(\d+)$/);
    if (!m) return;
    $("st-host").value = m[2];
    if (m[3]) $("st-port").value = m[3];
    else if (m[1]) $("st-port").value = m[1].toLowerCase() === "https" ? 443 : 80;
    if (m[1]) { $("st-https").checked = m[1].toLowerCase() === "https"; httpsTouched = true; }
  }

  async function detect() {
    const host = $("st-host").value.trim(), port = $("st-port").value.trim();
    if (!host || !port) { $("st-detect").innerHTML = ""; return; }
    const seq = ++detectSeq;
    $("st-detect").innerHTML = `<span class="sub"><span class="spin"></span> Checking ${esc(host)}:${esc(port)}…</span>`;
    try {
      const r = await api("/api/sites/detect", { host, port });
      if (seq !== detectSeq) return;
      if (r.reachable) {
        if (!httpsTouched) $("st-https").checked = r.https;
        $("st-detect").innerHTML = `<span class="good">✓ Found it: it answers over ${r.https ? "HTTPS (with its own certificate, which is fine)" : "HTTP"}.</span>`;
      } else {
        $("st-detect").innerHTML = `<span class="warn-t">${esc(r.error || "Nothing answered there")}. You can still save it.</span>`;
      }
    } catch (e) { if (seq === detectSeq) $("st-detect").innerHTML = ""; }
  }
  let detectTimer = null;
  const detectSoon = () => { clearTimeout(detectTimer); detectTimer = setTimeout(detect, 600); };

  async function save(ev) {
    ev.preventDefault();
    splitUrl();
    let name = $("st-name").value.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/\/.*$/, "");
    const home = appName().includes(".") ? appName().slice(appName().indexOf(".") + 1) : st?.domains?.[0];
    if (name && !name.includes(".") && home) name += "." + home;     // "example" → example.<the app's own domain>
    $("st-name").value = name;
    const site = { id: editing?.id, name, host: $("st-host").value.trim(), port: $("st-port").value.trim(),
                   https: $("st-https").checked, lan_only: $("st-lan").checked, enabled: editing ? editing.enabled : true };
    $("st-save").disabled = true;
    try {
      await change("/api/sites/save", { site });
      closeModalId("site-modal");
      toast(editing ? `Saved ${name}.` : `Added ${name}.`);
    } catch (e) { toast(e.message, true); }
    finally { $("st-save").disabled = false; }
  }

  /* any change: the API saves it and asks for nginx to be updated; 409 = saved, not applied yet */
  async function change(path, body) {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Homelabmgr": "1" },
                                  body: JSON.stringify(body) });
    const j = await r.json().catch(() => ({}));
    if (r.status === 401) { showLogin(); throw new Error("Signed out"); }
    if (r.status === 409) toast(j.error || "Saved; nginx will be updated shortly.", true);
    else if (!r.ok) throw new Error(j.error || `${r.status} ${r.statusText}`);
    load();
  }

  document.addEventListener("click", async e => {
    const t = e.target;
    if (!(t instanceof Element) || !t.closest("#sites-view")) return;
    const find = id => st?.sites.find(s => s.id === id);
    const op = t.closest("[data-st-open]");
    if (op) { const id = op.dataset.stOpen; return App.detail.open(() => { detail = null; render(); }, () => { detail = id; render(); }); }
    if (t.closest("[data-st-back]")) return App.detail.back();
    const ed = t.closest("[data-st-edit]"); if (ed) return openSite(find(ed.dataset.stEdit));
    const tg = t.closest("[data-st-toggle]");
    if (tg) { const s = find(tg.dataset.stToggle); if (s) change("/api/sites/enable", { id: s.id, enabled: !s.enabled }).catch(err => toast(err.message, true)); return; }
    const dl = t.closest("[data-st-del]");
    if (dl) {
      const s = find(dl.dataset.stDel); if (!s) return;
      if (await ask({ title: `Delete ${s.name}?`, ok: "Delete", danger: true,
          html: `<p>nginx stops answering for <b>${esc(s.name)}</b>. The server it forwards to isn't touched.</p>` }))
        change("/api/sites/delete", { id: s.id }).catch(err => toast(err.message, true));
      return;
    }
    if (t.closest("[data-st-apply]")) change("/api/sites/apply", {}).catch(err => toast(err.message, true));
  });
  $("st-add").addEventListener("click", () => openSite());
  $("st-main").addEventListener("keydown", e => {
    const op = e.target.closest?.("[data-st-open]");
    if (op && e.target === op && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); op.click(); }
  });
  $("site-form").addEventListener("submit", save);
  $("st-host").addEventListener("change", () => { splitUrl(); detectSoon(); });
  $("st-host").addEventListener("input", detectSoon);
  $("st-port").addEventListener("input", detectSoon);
  $("st-https").addEventListener("change", () => { httpsTouched = true; });

  App.registerSection({
    parent: "network", id: "sites", label: "Sites", view: "sites-view",
    start() {}, stop() { clearTimeout(timer); }, reset() { st = null; },
    refresh() { if (App.isSection("sites")) load(); },
    render, onShow: load,
  });
})();
