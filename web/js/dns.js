/* HomeLab Manager: the DNS section of the Network tab. Subnets and their IP maps, host records (A) and aliases
   (CNAME). The dashboard keeps the list and copies each change to the DNS servers linked in
   Settings → Integrations (a Windows DC and UniFi); differences show with buttons to settle them.
   UniFi's networks, DHCP ranges and devices fill in the IP map. */
"use strict";
(() => {
  let mSearch = false, showHidden = false, st = null, sync = {}, view = "", filter = "all", q = "", pings = {}, timer = null, editing = null, subEditing = null, hist = [];
  const NAMES = { dc: "the DC", unifi: "UniFi" }, TITLES = { dc: "Windows DC", unifi: "UniFi" };
  const ipNum = ip => ip.split(".").reduce((a, o) => a * 256 + +o, 0);
  const numIp = n => [n >>> 24, n >> 16 & 255, n >> 8 & 255, n & 255].join(".");
  const fq = r => `${r.name}.${r.zone}`;
  const val = r => r.type === "A" ? r.ip : r.target;
  const linkedOnes = () => Object.keys(st?.linked || {}).filter(k => st.linked[k]);
  const whereText = () => { const l = linkedOnes().map(k => NAMES[k]); return l.length ? l.join(" and ") : ""; };

  /* ---------- loading ---------- */
  async function load() {
    clearTimeout(timer);
    try { st = await api("/api/dns"); }
    catch (e) { $("dn-main").innerHTML = `<div class="empty-state">Couldn't load DNS (${esc(e.message)})</div>`; return; }
    if (view && !["all", "aliases"].includes(view) && !st.subnets.some(s => s.cidr === view)) view = "";
    if (!view) view = st.subnets.find(s => !s.hidden)?.cidr || "all";
    render();
    loadSync();
    if (st.job?.running) pollJob();
  }
  async function loadSync(fresh = false) {
    clearTimeout(timer);
    if (linkedOnes().length) {
      try { sync = await api("/api/dns/sync" + (fresh ? "?fresh=1" : "")); } catch { sync = {}; }
      renderSync(); render();
      if ($("dn-diff-modal").classList.contains("open")) renderDiff();
    } else { sync = {}; renderSync(); }
    if (App.isSection("dns") && !document.hidden) timer = setTimeout(() => loadSync(), 120000);
  }

  /* which records differ on each linked server: { fqdn: ["not on UniFi", ...] } */
  function flags() {
    const out = {};
    for (const [k, s] of Object.entries(sync)) {
      if (!s.ok) continue;
      for (const m of s.missing || []) (out[m.fqdn] ||= []).push(`not on ${NAMES[k]}`);
      for (const m of s.differs || []) (out[m.fqdn] ||= []).push(`different on ${NAMES[k]}`);
    }
    return out;
  }

  /* ---------- the strip under the toolbar: how each linked server compares ---------- */
  function renderSync() {
    if (!st) return;
    if (!st.zones.length) { $("dn-sync").innerHTML = ""; return; }
    const ls = linkedOnes();
    if (!ls.length) {
      $("dn-sync").innerHTML = `<div class="dn-strip"><span class="sub">Not linked to a DNS server: records are kept here only.
        <a href="#settings/integrations">Link your DC or UniFi</a> to copy every change to them.</span></div>`;
      return;
    }
    const pills = ls.map(k => {
      const s = sync[k];
      if (!s) return `<span class="dn-pill"><span class="spin"></span> ${TITLES[k]}</span>`;
      if (!s.ok) return `<button class="dn-pill bad" data-dn-diff>${TITLES[k]}: can't reach it</button>`;
      const n = s.count + (s.missing_zones?.length || 0);
      return n ? `<button class="dn-pill warn" data-dn-diff>${TITLES[k]}: ${n} difference${n === 1 ? "" : "s"}</button>`
               : `<span class="dn-pill ok">${TITLES[k]}: in sync</span>`;
    }).join("");
    const j = st.job || {};
    const busyLine = j.running ? `<span class="dn-busy"><span class="spin"></span> ${esc(j.text || "Working")}…${j.total ? ` ${j.done} of ${j.total}` : ""}</span>` : "";
    const unifiErr = st.linked.unifi && st.unifi_ok === false ? `<span class="warn-t" style="font-size:12.5px">UniFi's devices couldn't be read: ${esc(st.unifi_error || "")}</span>` : "";
    // nothing in the list yet: offer to bring in what a linked server already has
    const from = !st.records.length && !j.running && ["dc", "unifi"].find(k => sync[k]?.ok && sync[k].extra?.length);
    const n = from ? sync[from].extra.length : 0;
    const prompt = from ? `<div class="dn-import"><div><b>${from === "dc" ? "Your DC" : "UniFi"} has ${n} record${n === 1 ? "" : "s"}.</b>
        <span class="sub">Bring ${n === 1 ? "it" : "them"} into the list, so the dashboard keeps ${n === 1 ? "it" : "them"}${linkedOnes().length > 1 ? ` and copies ${n === 1 ? "it" : "them"} to ${NAMES[from === "dc" ? "unifi" : "dc"]}` : ""}.</span></div>
        <button class="primary" data-dd-all="${from}|adopt" data-noask>Bring ${n === 1 ? "it" : "them"} in</button></div>` : "";
    $("dn-sync").innerHTML = `<div class="dn-strip"><span class="sv-ic dns dn-sic" title="Kept in step with these">${SYNC_IC}</span><span class="dn-slbl">Sync</span>${busyLine || pills}${unifiErr}<span class="sp"></span>
      <button class="ghost sm" data-dn-recheck${j.running ? " disabled" : ""}>Check now</button></div>${prompt}`;
  }

  /* ---------- main view ---------- */
  function render() {
    if (!st) return;
    renderSync();
    document.querySelector("#dns-view .dn-bar").hidden = !st.zones.length;   // nothing to search or add to yet
    if (!st.zones.length) {
      $("dn-tabs").innerHTML = "";
      $("dn-add").disabled = true;
      $("dn-main").innerHTML = `<div class="empty-state dn-setup"><h3>Which Domains Should This Manage?</h3>
        <p>Enter your own zones, like <i>home.lan</i>. Records in them can then be added here, and copied to your
        DC and UniFi once they're linked in <a href="#settings/integrations">Settings → Integrations</a>.</p>
        <form id="dn-zones-first" class="dn-zone-form"><input id="dn-zones-in" spellcheck="false" placeholder="example.lan" aria-label="Zones">
        <button class="primary">Save</button></form></div>`;
      return;
    }
    $("dn-add").disabled = false;
    const nHid = st.subnets.filter(s => s.hidden).length;
    const onTabs = st.subnets.filter(s => !s.hidden || showHidden || s.cidr === view);
    $("dn-tabs").innerHTML = onTabs.map(s => `<button data-dn-view="${esc(s.cidr)}" class="${view === s.cidr && !q ? "on" : ""}${s.hidden ? " hid" : ""}"${s.hidden ? ' title="Hidden from this list"' : ""}>
        <span class="mono">${esc(s.cidr)}</span>${s.name ? ` <span class="sub">${esc(s.name)}</span>` : ""}</button>`).join("")
      + `<button data-dn-view="aliases" class="${view === "aliases" && !q ? "on" : ""}">Aliases</button>
         <button data-dn-view="all" class="${view === "all" || q ? "on" : ""}">All records</button>
         <button data-dn-new-subnet class="ghost" title="Add a subnet">+ Subnet</button>`
      + (nHid ? `<button data-dn-show-hidden class="ghost dn-hidbtn" title="Networks you hid (Settings → DNS)">${showHidden ? "Hide again" : `${nHid} hidden`}</button>` : "");
    const cur = q ? "all" : view;
    const curSub = st.subnets.find(s => s.cidr === cur);
    $("dn-pick").innerHTML = `<span class="dp-cur">${curSub ? `<span class="mono">${esc(curSub.cidr)}</span>${curSub.name ? `<span class="sub">${esc(curSub.name)}</span>` : ""}`
        : `<span>${cur === "aliases" ? "Aliases" : "All records"}</span>`}</span>
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg>`;
    $("dns-view").classList.toggle("m-searching", mSearch || !!q);
    if (q || view === "all") return renderRecords();
    if (view === "aliases") return renderAliases();
    const s = st.subnets.find(x => x.cidr === view);
    if (s) renderSubnet(s);
  }

  function renderRecords() {
    const f = flags(), needle = q.toLowerCase();
    const rows = [...st.records].sort((a, b) => a.zone.localeCompare(b.zone) || a.name.localeCompare(b.name))
      .filter(r => !needle || (fq(r) + " " + val(r) + " " + (r.note || "")).toLowerCase().includes(needle));
    const devs = needle ? st.clients.filter(c => (c.name + " " + c.ip + " " + c.mac).toLowerCase().includes(needle)) : [];
    $("dn-main").innerHTML = `<div class="dn-head"><h3>${q ? `Matching “${esc(q)}”` : "All records"}</h3>
        <span class="sub">${rows.length} of ${st.records.length} record${st.records.length === 1 ? "" : "s"}</span></div>
      <div class="dn-scroll"><table class="dn-table"><thead><tr><th>Name</th><th>Type</th><th>Points to</th><th>Note</th><th></th></tr></thead><tbody>
      ${rows.map(r => `<tr class="dn-row" tabindex="0" data-rec="${esc(r.id)}" title="Change ${esc(fq(r))}"><td><button class="dn-link" data-dn-edit="${esc(r.id)}">${esc(fq(r))}</button></td>
        <td><span class="badge ${r.type === "A" ? "b-info" : ""}">${r.type === "A" ? "Host" : "Alias"}</span></td>
        <td class="mono">${esc(val(r))}</td><td class="sub">${esc(r.note || "")}</td>
        <td>${(f[fq(r)] || []).map(x => `<span class="badge b-warn">${esc(x)}</span>`).join(" ")}</td></tr>`).join("")
        || `<tr><td colspan="5" class="empty">${q ? "No records match." : "No records yet. Add one with + Add record."}</td></tr>`}
      </tbody></table></div>
      ${devs.length ? `<div class="dn-head" style="margin-top:22px"><h3>Devices on UniFi</h3></div>
        <div class="dn-scroll"><table class="dn-table"><tbody>${devs.map(c => `<tr><td class="mono">${esc(c.ip)}</td><td>${devHtml(c)}</td></tr>`).join("")}</tbody></table></div>` : ""}`;
  }

  function renderAliases() {
    const f = flags(), names = new Set(st.records.map(fq));
    const rows = st.records.filter(r => r.type === "CNAME").sort((a, b) => a.zone.localeCompare(b.zone) || a.name.localeCompare(b.name));
    $("dn-main").innerHTML = `<div class="dn-head"><h3>Aliases</h3><span class="sub">${rows.length} alias${rows.length === 1 ? "" : "es"}:
        other names for a host</span><span class="sp"></span><button class="primary" data-dn-new-alias>+ Add alias</button></div>
      <div class="dn-scroll" style="margin-top:10px"><table class="dn-table"><thead><tr><th>Alias</th><th>Points to</th><th>Note</th><th></th></tr></thead><tbody>
      ${rows.map(r => `<tr class="dn-row" tabindex="0" data-rec="${esc(r.id)}" title="Change ${esc(fq(r))}">
        <td><button class="dn-link" data-dn-edit="${esc(r.id)}">${esc(fq(r))}</button></td>
        <td class="mono">${esc(r.target)}${r.site || names.has(r.target) || (st.dynamic || []).some(x => x.fqdn === r.target) || st.zones.every(z => !r.target.endsWith("." + z)) ? "" : ` <span class="badge b-warn" title="No record by that name in the list">not in the list</span>`}</td>
        <td class="sub">${r.site ? `<span class="badge b-info">Site</span>` : esc(r.note || "")}</td>
        <td>${(f[fq(r)] || []).map(x => `<span class="badge b-warn">${esc(x)}</span>`).join(" ")}</td></tr>`).join("")
        || `<tr><td colspan="4" class="empty">No aliases yet. An alias gives a host another name, like <i>files</i> for <i>server</i>.</td></tr>`}
      </tbody></table></div>`;
  }

  function devHtml(c) {
    return `<span class="dn-dev"><span class="dn-dot ${c.online ? "on" : ""}" title="${c.online ? "Online" : "Offline"}"></span>
      ${esc(c.name || "unnamed device")} <span class="sub mono">${esc(c.mac)}</span>
      <span class="sub">${c.fixed ? "fixed IP" : "DHCP"}</span></span>`;
  }

  const SYNC_IC = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 0 1-15.5 6.2L3 16M3 12a9 9 0 0 1 15.5-6.2L21 8"/><path d="M21 3v5h-5M3 21v-5h5"/></svg>`;
  const NET_IC = `<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="2" width="6" height="6" rx="1"/><rect x="2" y="16" width="6" height="6" rx="1"/><rect x="16" y="16" width="6" height="6" rx="1"/><path d="M12 8v4M5 16v-2h14v2"/></svg>`;
  function renderSubnet(s) {
    const [base, bits] = s.cidr.split("/"), size = 2 ** (32 - +bits), first = ipNum(base) + 1, last = ipNum(base) + size - 2;
    const short = ip => +bits >= 24 ? "." + ip.split(".")[3] : "." + ip.split(".").slice(2).join(".");   // phones: ".10"
    const recs = {}, aliases = {}, devs = {}, dyn = {}, f = flags();
    for (const r of st.records) {
      if (r.type === "A") (recs[r.ip] ||= []).push(r);
      else (aliases[r.target] ||= []).push(r);
    }
    for (const c of st.clients) (devs[c.ip] ||= []).push(c);
    const res = Object.fromEntries((st.reserved || []).map(x => [x.ip, x]));
    for (const r of st.dynamic || []) (dyn[r.value] ||= []).push(r);
    const pools = (s.dhcp_ranges || []).map(r => [ipNum(r.start), ipNum(r.end)]);
    const inPool = n => pools.some(([a, b]) => n >= a && n <= b);
    let used = 0, usedInPool = 0, rows = [];
    const showDev = !!st.linked.unifi;          // the Device column only means something with UniFi linked
    const big = last - first > 1100;
    const cand = big ? [...new Set([...Object.keys(recs), ...Object.keys(devs), ...Object.keys(dyn), ...Object.keys(res), s.gateway].filter(Boolean)
                        .map(ipNum).filter(n => n >= first && n <= last))].sort((a, b) => a - b)
                     : Array.from({ length: Math.max(0, last - first + 1) }, (_, i) => first + i);
    for (const n of cand) {
      const ip = numIp(n), r = recs[ip] || [], d = devs[ip] || [], y = dyn[ip] || [], gw = ip === s.gateway, rv = res[ip];
      const isUsed = r.length || d.length || y.length || gw || rv, pool = inPool(n);
      if (isUsed) { used++; if (pool) usedInPool++; }
      const kind = isUsed ? "used" : pool ? "pool" : "free";
      if (filter === "used" && !isUsed || filter === "free" && kind !== "free") continue;
      if (rows.length >= 1100) continue;
      const names = r.map(x => `<button class="dn-link" data-dn-edit="${esc(x.id)}">${esc(fq(x))}</button>`
          + (aliases[fq(x)] || []).map(a => ` <span class="sub">· also <button class="dn-link sub" data-dn-edit="${esc(a.id)}">${esc(fq(a))}</button></span>`).join("")
          + (x.note ? ` <span class="sub">— ${esc(x.note)}</span>` : "")
          + (f[fq(x)] || []).map(t => ` <span class="badge b-warn">${esc(t)}</span>`).join("")).join("<br>")
        + y.map(x => `${r.length ? "<br>" : ""}<span>${esc(x.fqdn)}</span> <span class="sub">(registered itself on the DC)</span>`).join("")
        + (gw ? ` <span class="badge b-info">Gateway</span>` : "")
        + (rv ? `${r.length || y.length ? "<br>" : ""}<span class="badge b-res">Reserved</span> <b>${esc(rv.name)}</b>${rv.note ? ` <span class="sub">— ${esc(rv.note)}</span>` : ""}` : "")
        + (!isUsed ? `<span class="sub dn-pooltxt">${pool ? "DHCP pool" : ""}</span>` : "")
        + (d.length ? `<div class="dn-mob">${d.map(devHtml).join("<br>")}</div>` : "");
      const p = pings[ip];
      // always the same button, so the column lines up; after a ping it shows the result (click to ping again)
      const ping = `<button class="ghost sm dn-ping${p && p !== "…" ? (p.up ? " up" : " down") : ""}" data-dn-ping="${esc(ip)}" title="Ping ${esc(ip)}">${
        p === "…" ? `<span class="spin"></span>` : p ? (p.up ? `${p.ms ?? "<1"} ms` : "no reply") : "Ping"}</button>`;
      const suggest = r.length ? "" : (y[0]?.name || d[0]?.name || "").toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 63);
      rows.push(`<tr class="${kind} dn-row" tabindex="0" data-dn-row="${esc(ip)}" data-rec="${r[0] ? esc(r[0].id) : ""}"${rv && !r.length ? ` data-res="${esc(ip)}"` : ""} data-suggest="${esc(suggest)}"
        title="${r.length ? `Change ${esc(fq(r[0]))}` : rv ? `Reserved: ${esc(rv.name)}` : `Add a name for ${esc(ip)}`}"><td class="ip mono"><span class="ip-full">${esc(ip)}</span><span class="ip-short">${esc(short(ip))}</span></td><td class="dn-names">${names}</td>
        ${showDev ? `<td class="dev">${d.map(devHtml).join("<br>")}</td>` : ""}<td class="ping">${ping}</td></tr>`);
    }
    const bitsN = +bits, mask = numIp(bitsN ? (0xFFFFFFFF << (32 - bitsN)) >>> 0 : 0), total = Math.max(0, last - first + 1);
    const poolSize = pools.reduce((a, [x, y]) => a + Math.max(0, Math.min(y, last) - Math.max(x, first) + 1), 0);
    const inRange = poolSize - usedInPool, free = Math.max(0, total - used - inRange);
    // how the subnet is used: the coloured numbers are the bar's key
    const pc = n => total ? Math.max(n ? 0.6 : 0, 100 * n / total).toFixed(2) : 0;
    const tiles = `<div class="dn-tiles m-only">
        <div><span>Gateway</span><b>${esc(s.gateway || "none")}</b></div>
        <div><span>VLAN</span><b>${esc(String(s.vlan || "none"))}</b></div>
        <div><span>Subnet mask</span><b>${esc(mask)}</b></div></div>
      <div class="dn-muse m-only">
        <div class="dn-nums"><span class="u"><b>${used}</b> used</span>${poolSize ? `<span class="p"><b>${inRange}</b> DHCP</span>` : ""}<span class="f"><b>${free}</b> free</span><span class="sub">of ${total}</span></div>
        <div class="dn-ubar" aria-hidden="true"><i class="u" style="width:${pc(used)}%"></i><i class="p" style="width:${pc(inRange)}%"></i></div></div>`;
    const counts = { all: "", used: ` <span class="m-only">${used}</span>`, free: big ? "" : ` <span class="m-only">${free}</span>` };
    const fact = (label, value) => `<span class="dn-fact"><span>${label}</span> <b class="mono">${esc(value)}</b></span>`;
    $("dn-main").innerHTML = `<section class="dn-card">
        <div class="dn-card-top">
          <span class="sv-ic net dn-ic">${NET_IC}</span>
          <h3><span class="mono">${esc(s.cidr)}</span>${s.name ? ` <span class="dn-sname">${esc(s.name)}</span>` : ""}
            ${s.source !== "manual" ? `<span class="badge b-info">From UniFi</span>` : ""}</h3>
          <span class="sp"></span><button data-dn-edit-subnet>Edit subnet</button></div>
        <div class="dn-facts">${fact("Subnet mask", `${mask} (/${bitsN})`)}${s.gateway ? fact("Default gateway", s.gateway) : ""}
          ${s.vlan ? fact("VLAN", String(s.vlan)) : ""}${(s.dhcp_ranges || []).map(r => fact("DHCP range", `${r.start} – ${r.end}`)).join("")}</div>
        <div class="dn-use">
          <div class="dn-nums"><span class="u"><b>${used}</b> used</span>${poolSize ? `<span class="p"><b>${inRange}</b> in a DHCP range</span>` : ""}<span class="f"><b>${free}</b> free</span>
            <span class="sub">of ${total} addresses${big ? " · only addresses in use are listed (too many to list every one)" : ""}</span></div>
          <div class="dn-ubar" aria-hidden="true"><i class="u" style="width:${pc(used)}%"></i><i class="p" style="width:${pc(inRange)}%"></i></div>
        </div>
      </section>
      ${tiles}
      <div class="dn-head dn-tools">
        <span class="layout-toggle">${["all", "used", "free"].map(k => `<button data-dn-filter="${k}" class="${filter === k ? "on" : ""}">${k[0].toUpperCase() + k.slice(1)}${counts[k]}</button>`).join("")}</span>
        <span class="sp"></span><button data-dn-edit-subnet class="m-only">${s.source === "unifi" ? "Name" : "Edit"}</button><button data-dn-ping-all>Ping<span class="d-only"> used</span></button></div>
      <div class="dn-scroll"><table class="dn-table dn-map"><thead><tr><th>Address</th><th>Name</th>${showDev ? `<th class="dev">Device (UniFi)</th>` : ""}<th>Ping</th></tr></thead>
      <tbody>${rows.join("") || `<tr><td colspan="${showDev ? 4 : 3}" class="empty">Nothing to show.</td></tr>`}</tbody></table></div>`;
  }

  /* ---------- add / change a record ---------- */
  const recType = () => document.querySelector("input[name=dr-type]:checked").value;
  /* One dialog for an address: a new name (Reserve IP Only, or Reserve with DNS), a record to change, or a
     reservation (an address held without DNS: bookkeeping only, nothing goes to the DNS servers or UniFi). */
  let resv = null;           // the reservation open in the dialog, or null
  function openRecord(r = null, preset = {}) {
    editing = r;
    resv = !r && preset.ip ? (st.reserved || []).find(x => x.ip === preset.ip) || null : null;
    $("dr-title").textContent = r ? `Change ${fq(r)}` : resv ? `Reserved: ${resv.ip}` : "Add Record";
    $("dr-types").hidden = !!resv;                    // a reservation is an address: no alias
    const type = resv ? "A" : r?.type || preset.type || "A";
    document.querySelectorAll("input[name=dr-type]").forEach(x => x.checked = x.value === type);
    $("dr-zone").innerHTML = st.zones.map(z => `<option>${esc(z)}</option>`).join("");
    $("dr-zone").value = r?.zone || st.zones[0];
    $("dr-name").value = r?.name || resv?.name || preset.name || ""; $("dr-ip").value = r?.ip || preset.ip || "";
    $("dr-target").value = r?.target || ""; $("dr-note").value = r?.note || resv?.note || "";
    $("dr-ptr").checked = r ? r.ptr !== false : true;
    $("dr-names").innerHTML = st.records.filter(x => x.type === "A").map(x => `<option value="${esc(fq(x))}">`).join("");
    typeChanged(); ipHint();
    const w = whereText();
    $("dr-where").textContent = (r?.site ? "Made for a site in Network → Sites: it follows that site, and goes when the site does. " : "")
      + (w ? `Reserve with DNS saves the record here and copies it to ${w}. ` : "")
      + (r ? "" : resv ? "Save keeps the reservation here only." : "Reserve IP Only keeps it here only.")
      + (resv?.by ? ` Reserved by ${resv.by}${resv.at ? ` · ${new Date(resv.at * 1000).toLocaleDateString()}` : ""}.` : "");
    openModal("dn-rec-modal");
    setTimeout(() => $("dr-name").focus(), 0);
  }
  function typeChanged() {
    const a = recType() === "A";
    $("dr-ip-field").hidden = !a; $("dr-target-field").hidden = a;
    $("dr-ptr-row").hidden = !a || !st.linked.dc;
    // the buttons: a record (Delete record · Save), a reservation (Release · Save · Reserve with DNS),
    // a new address (Reserve IP Only · Reserve with DNS), a new alias (Add alias)
    $("dr-delete").hidden = !editing && !resv;
    $("dr-delete").textContent = resv ? "Release" : "Delete record";
    $("dr-reserve").hidden = !!editing || !a;
    $("dr-reserve").textContent = resv ? "Save" : "Reserve IP Only";
    $("dr-save").textContent = editing ? "Save" : a ? "Reserve with DNS" : "Add alias";
    $("dr-save").disabled = !editing && !st.zones.length;     // no zone yet: only Reserve IP Only works
    nameHint();
  }
  function nameHint() {           // a reservation's name can be anything; a DNS name can't have spaces or symbols
    const n = $("dr-name").value.trim(), ok = !n || /^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?$/.test(n);
    const slug = n.toLowerCase().replace(/[^a-z0-9.-]+/g, "-").replace(/^[-.]+|[-.]+$/g, "").slice(0, 63);
    $("dr-name-hint").innerHTML = ok || editing ? "" : `Fine for Reserve IP Only. For DNS, use letters, numbers and dashes${slug ? `, like <b>${esc(slug)}</b>` : ""}.`;
  }
  function ipHint() {
    const ip = $("dr-ip").value.trim(), h = $("dr-ip-hint");
    if (!/^\d+\.\d+\.\d+\.\d+$/.test(ip)) { h.textContent = ""; return; }
    const other = st.records.filter(r => r.type === "A" && r.ip === ip && r.id !== editing?.id).map(fq);
    const dev = st.clients.find(c => c.ip === ip);
    const dyn = (st.dynamic || []).filter(r => r.value === ip).map(r => r.fqdn);
    const sub = st.subnets.find(s => { const [b, m] = s.cidr.split("/"), n = ipNum(ip), s0 = ipNum(b); return n >= s0 && n < s0 + 2 ** (32 - +m); });
    const pool = sub && (sub.dhcp_ranges || []).some(r => ipNum(ip) >= ipNum(r.start) && ipNum(ip) <= ipNum(r.end));
    h.innerHTML = [other.length ? `<span class="warn-t">Also used by ${esc(other.join(", "))}</span>` : "",
      dyn.length ? `<span class="warn-t">${esc(dyn.join(", "))} registered itself on the DC with this address</span>` : "",
      dev ? `UniFi: ${esc(dev.name || "a device")} (${dev.fixed ? "fixed IP" : "DHCP"})` : "",
      pool ? `<span class="warn-t">Inside the DHCP pool</span>` : "", !sub ? `<span class="sub">Not in any subnet on this page</span>` : "",
      !resv && (st.reserved || []).find(x => x.ip === ip) ? `<span class="warn-t">Reserved for ${esc((st.reserved || []).find(x => x.ip === ip).name)}</span>` : ""].filter(Boolean).join(" · ");
  }
  function pushedMsg(pushed, done) {
    const bad = Object.entries(pushed || {}).filter(([, e]) => e);
    if (bad.length) toast(`${done}, but ${bad.map(([k, e]) => `${NAMES[k]} wasn't updated: ${e}`).join("; ")}`, true);
    else toast(done + (Object.keys(pushed || {}).length ? ` and copied to ${Object.keys(pushed).map(k => NAMES[k]).join(" and ")}.` : "."));
  }
  async function reserveOnly() {
    const btn = $("dr-reserve"), label = btn.textContent, was = resv?.ip;
    btn.disabled = true;
    try {
      const r = await api("/api/dns/reserve", { reservation: { ip: $("dr-ip").value, name: $("dr-name").value, note: $("dr-note").value }, old_ip: was || null });
      closeModalId("dn-rec-modal"); toast(was ? "Saved." : `Reserved ${r.reservation.ip}.`); load();
    } catch (e) { toast(e.message, true); }
    finally { btn.disabled = false; btn.textContent = label; }
  }
  async function releaseReservation() {
    const ip = resv.ip; closeModalId("dn-rec-modal");
    if (!await ask({ title: `Release ${ip}?`, ok: "Release", html: `<p>${esc(ip)} shows as free again.</p>` })) return openRecord(null, { ip });
    try { await api("/api/dns/release", { ip }); toast(`Released ${ip}.`); load(); } catch (e) { toast(e.message, true); }
  }
  async function saveRecord(ev) {
    ev.preventDefault();
    const record = { id: editing?.id, type: recType(), zone: $("dr-zone").value, name: $("dr-name").value,
                     ip: $("dr-ip").value, target: $("dr-target").value, ptr: $("dr-ptr").checked, note: $("dr-note").value };
    const label = $("dr-save").textContent;
    $("dr-save").disabled = true;
    $("dr-save").innerHTML = `<span class="spin"></span> ${linkedOnes().length ? "Saving and copying…" : "Saving…"}`;
    try {
      const r = await api("/api/dns/records/save", { record });
      closeModalId("dn-rec-modal");
      pushedMsg(r.pushed, editing ? `Saved ${fq(r.record)}` : `Added ${fq(r.record)}`);
      load();
    } catch (e) { toast(e.message, true); }
    finally { $("dr-save").disabled = false; $("dr-save").textContent = label; }
  }
  async function deleteRecord() {
    const r = editing; if (!r) return;
    closeModalId("dn-rec-modal");
    const w = whereText();
    if (!await ask({ title: `Delete ${fq(r)}?`, ok: "Delete", danger: true,
        html: `<p><b>${esc(fq(r))}</b> → ${esc(val(r))} is removed from the list${w ? ` and from ${esc(w)}` : ""}. History can undo it.</p>` })) return openRecord(r);
    try { pushedMsg((await api("/api/dns/records/delete", { id: r.id })).pushed, `Deleted ${fq(r)}`); load(); }
    catch (e) { toast(e.message, true); }
  }

  /* ---------- subnets ---------- */
  function openSubnet(s = null) {
    subEditing = s;
    const fromUnifi = s && s.source !== "manual";
    $("ds-title").textContent = s ? `Subnet ${s.cidr}` : "Add Subnet";
    $("ds-save").textContent = s ? "Save" : "Add subnet";
    $("ds-delete").hidden = !s || s.source === "unifi";
    $("ds-delete").textContent = s?.source === "both" ? "Forget my settings" : "Delete subnet";
    $("ds-unifi").hidden = !fromUnifi;
    $("ds-cidr").value = s?.cidr || ""; $("ds-name").value = s?.name || ""; $("ds-gw").value = s?.gateway || "";
    $("ds-vlan").value = s?.vlan || ""; $("ds-dhcp").value = (s?.dhcp_ranges || []).map(r => `${r.start}-${r.end}`).join("\n");
    $("ds-hide").checked = !!s?.hidden;
    for (const id of ["ds-cidr", "ds-gw", "ds-vlan", "ds-dhcp"]) $(id).disabled = fromUnifi || (id === "ds-cidr" && !!s);
    openModal("dn-sub-modal");
    setTimeout(() => $(s ? "ds-name" : "ds-cidr").focus(), 0);
  }
  async function saveSubnet(ev) {
    ev.preventDefault();
    const s = subEditing, fromUnifi = s && s.source !== "manual";
    const subnet = fromUnifi ? { cidr: s.cidr, name: $("ds-name").value }
      : { cidr: $("ds-cidr").value, name: $("ds-name").value, gateway: $("ds-gw").value, vlan: $("ds-vlan").value,
          dhcp_ranges: $("ds-dhcp").value.split(/\n+/).map(l => l.trim()).filter(Boolean).map(l => {
            const [start, end] = l.split(/\s*[-–]\s*|\s+/); return { start, end: end || start }; }) };
    try {
      const r = await api("/api/dns/subnets/save", { subnet, old_cidr: s?.source === "manual" ? s.cidr : null });
      const hide = $("ds-hide").checked;
      if (hide !== !!s?.hidden) await api("/api/dns/subnets/hide", { cidr: r.subnet.cidr, hidden: hide });
      closeModalId("dn-sub-modal");
      if (hide) { view = ""; toast(`Saved ${r.subnet.cidr}. It's hidden from the list up top.`); }
      else { view = r.subnet.cidr; toast(`Saved ${r.subnet.cidr}.`); }
      load();
    } catch (e) { toast(e.message, true); }
  }
  async function deleteSubnet() {
    const s = subEditing; if (!s) return;
    closeModalId("dn-sub-modal");
    if (!await ask({ title: `Delete ${s.cidr}?`, ok: "Delete", danger: true,
        html: `<p>The subnet comes off this page${s.source === "both" ? " (UniFi still lists it)" : ""}. Records with addresses in it stay, under All records.</p>` })) return;
    try { await api("/api/dns/subnets/delete", { cidr: s.cidr }); view = ""; load(); } catch (e) { toast(e.message, true); }
  }

  /* ---------- differences ---------- */
  function renderDiff() {
    const parts = linkedOnes().map(k => {
      const s = sync[k];
      if (!s) return `<section class="dd-sec"><h3>${TITLES[k]}</h3><div class="sub"><span class="spin"></span> Checking…</div></section>`;
      if (!s.ok) return `<section class="dd-sec"><h3>${TITLES[k]}</h3><div class="bad-t">Couldn't reach it: ${esc(s.error || "")}</div></section>`;
      const row = (text, sub, btns) => `<div class="dd-row"><div><div class="mono">${text}</div><div class="sub">${sub}</div></div><div class="dd-btns">${btns}</div></div>`;
      const b = (action, f, label, danger) => `<button class="sm${danger ? " ghost danger" : ""}" data-dd="${k}|${action}|${esc(f)}">${label}</button>`;
      const items = [
        ...(s.missing_zones || []).map(z => `<div class="dd-row"><div class="warn-t">${TITLES[k]} has no zone named ${esc(z)}. Create it there (or remove it in Settings → DNS zones).</div></div>`),
        ...s.missing.map(m => row(`${esc(m.fqdn)} → ${esc(m.value)}`, `In the list, not on ${NAMES[k]}`,
          b("push", m.fqdn, `Add to ${NAMES[k]}`) + b("drop", m.fqdn, "Delete from the list", true))),
        ...s.extra.map(m => row(`${esc(m.fqdn)} → ${esc(m.value)}`, `On ${NAMES[k]}, not in the list`,
          b("adopt", m.fqdn, "Add to the list") + b("remove", m.fqdn, `Delete from ${NAMES[k]}`, true))),
        ...s.differs.map(m => row(esc(m.fqdn), `The list: ${esc(m.value)} · ${TITLES[k]}: ${esc(m.their_value)}`,
          b("push", m.fqdn, "Keep the list's") + b("adopt", m.fqdn, `Use ${NAMES[k]}'s`)))];
      const bulk = [(s.missing.length + s.differs.length) ? `<button class="sm" data-dd-all="${k}|push">Make ${NAMES[k]} match the list</button>` : "",
        s.extra.length > 1 ? `<button class="sm" data-dd-all="${k}|adopt">Add all ${s.extra.length} to the list</button>` : ""].join("");
      return `<section class="dd-sec"><div class="dd-top"><h3>${TITLES[k]} <span class="sub">${s.count ? `${s.count} difference${s.count === 1 ? "" : "s"}` : "in sync"}</span></h3>
        <span class="dd-btns">${bulk}</span></div>${items.join("") || `<div class="good">Matches the list.</div>`}</section>`;
    });
    $("dd-body").innerHTML = parts.join("") || `<div class="sub">No DNS server is linked.</div>`;
  }
  async function resolveOne(which, action, f, btn) {
    if (["drop", "remove"].includes(action) && !await ask({ title: `Delete ${f}?`, ok: "Delete", danger: true,
        html: action === "drop" ? `<p>It's removed from the list${whereText() ? ` and from ${esc(whereText())}` : ""}.</p>` : `<p>It's removed from ${esc(NAMES[which])}.</p>` })) return;
    if (btn) { btn.disabled = true; btn.innerHTML = `<span class="spin"></span> ${btn.textContent}`; }
    try { const r = await api("/api/dns/resolve", { which, action, fqdn: f }); sync = r.sync; renderDiff(); renderSync(); load(); }
    catch (e) { toast(e.message, true); renderDiff(); }
  }
  async function resolveAll(which, action, noAsk = false) {
    const s = sync[which] || {};
    const n = action === "push" ? (s.missing?.length || 0) + (s.differs?.length || 0) : s.extra?.length || 0;
    if (!noAsk && !await ask({ title: action === "push" ? `Make ${NAMES[which]} Match the List?` : `Add ${n} Record${n === 1 ? "" : "s"} to the List?`,
        ok: action === "push" ? "Update it" : "Add them",
        html: action === "push" ? `<p>${n} record${n === 1 ? " is" : "s are"} added or changed on ${esc(NAMES[which])}. Records only on ${esc(NAMES[which])} are left alone.</p>`
          : `<p>Each record only on ${esc(NAMES[which])} is added to the list${linkedOnes().length > 1 ? ", and copied to the other server where it doesn't have that name yet" : ""}.</p>` })) return;
    try {
      const r = await api("/api/dns/resolve-all", { which, action });
      st.job = r.job; closeModalId("dn-diff-modal"); renderSync(); pollJob();
    } catch (e) { toast(e.message, true); }
  }
  /* a bulk copy runs on the server; show its progress until it's done */
  let jobTimer = null;
  async function pollJob() {
    clearTimeout(jobTimer);
    let j;
    try { j = await api("/api/dns/job"); } catch { jobTimer = setTimeout(pollJob, 3000); return; }
    if (st) { st.job = j; renderSync(); }
    if (j.running) { jobTimer = setTimeout(pollJob, 1000); return; }
    if (j.error) toast(j.error, true);
    else if (j.finished) toast(j.action === "adopt" ? `Brought in ${j.count} record${j.count === 1 ? "" : "s"} from ${NAMES[j.which]}.`
                                                  : `Copied ${j.count} record${j.count === 1 ? "" : "s"} to ${NAMES[j.which]}.`);
    sync = {}; load();
  }

  /* ---------- history ---------- */
  async function openHistory() {
    openModal("dn-hist-modal");
    $("dh-body").innerHTML = `<span class="spin"></span>`;
    try { hist = (await api("/api/dns/history")).history; } catch (e) { $("dh-body").textContent = e.message; return; }
    $("dh-body").innerHTML = hist.length ? `<ul class="dh-list">${hist.map(e => {
      const bad = Object.entries(e.pushed || {}).filter(([, v]) => v);
      return `<li class="${e.undone ? "undone" : ""}"><div><div>${esc(e.summary)}</div>
        <div class="sub">${esc(ago(e.at))}${e.by ? ` · ${esc(e.by)}` : ""}${e.undone ? " · undone" : ""}
        ${bad.map(([k, v]) => ` · <span class="warn-t">${esc(NAMES[k])} wasn't updated: ${esc(v)}</span>`).join("")}</div></div>
        ${["add", "edit", "delete"].includes(e.action) && !e.undone ? `<button class="ghost sm" data-dh-undo="${esc(e.id)}">Undo</button>` : ""}</li>`; }).join("")}</ul>`
      : `<div class="sub">No changes yet.</div>`;
  }

  /* ---------- ping ---------- */
  async function ping(ips) {
    ips.forEach(ip => pings[ip] = "…"); render();
    try { const r = await api("/api/dns/ping", { ips }); Object.assign(pings, r.results); }
    catch (e) { ips.forEach(ip => delete pings[ip]); toast(e.message, true); }
    render();
  }

  /* a row opens its record, or a new one for that address (named after the device there, if any) */
  function rowOpen(row) {
    const r = row.dataset.rec && st.records.find(x => x.id === row.dataset.rec);
    if (r) return openRecord(r);
    if (row.dataset.res) return openRecord(null, { ip: row.dataset.res });
    if (row.dataset.dnRow) openRecord(null, { ip: row.dataset.dnRow, name: row.dataset.suggest });
  }
  $("dn-main").addEventListener("keydown", e => {
    const row = e.target.closest?.("tr.dn-row");
    if (row && e.target === row && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); rowOpen(row); }
  });

  /* ---------- events ---------- */
  document.addEventListener("click", async e => {
    const t = e.target;
    if (!(t instanceof Element)) return;
    if (t.closest("#dns-view")) {
      const v = t.closest("[data-dn-view]"); if (v) { view = v.dataset.dnView; q = ""; $("dn-search").value = ""; return render(); }
      if (t.closest("[data-dn-new-subnet]")) return openSubnet();
      if (t.closest("[data-dn-show-hidden]")) { showHidden = !showHidden; return render(); }
      if (t.closest("[data-dn-new-alias]")) return openRecord(null, { type: "CNAME" });
      const ed = t.closest("[data-dn-edit]"); if (ed) return openRecord(st.records.find(r => r.id === ed.dataset.dnEdit));
      const row = !t.closest("button, a, input") && t.closest("tr.dn-row");
      if (row) return rowOpen(row);
      const fl = t.closest("[data-dn-filter]"); if (fl) { filter = fl.dataset.dnFilter; return render(); }
      const pg = t.closest("[data-dn-ping]"); if (pg) return ping([pg.dataset.dnPing]);
      if (t.closest("[data-dn-ping-all]")) {
        const ips = [...$("dn-main").querySelectorAll("tr.used td.ip .ip-full")].map(x => x.textContent.trim()).slice(0, 1024);
        return ips.length ? ping(ips) : toast("Nothing in use to ping.");
      }
      if (t.closest("[data-dn-edit-subnet]")) return openSubnet(st.subnets.find(x => x.cidr === view));
      if (t.closest("[data-dn-diff]")) { openModal("dn-diff-modal"); return renderDiff(); }
      if (t.closest("[data-dn-recheck]")) { sync = {}; renderSync(); return loadSync(true); }
    }
    const dd = t.closest("[data-dd]"); if (dd) { const [w, a, f] = dd.dataset.dd.split("|"); return resolveOne(w, a, f, dd); }
    const da = t.closest("[data-dd-all]"); if (da) { const [w, a] = da.dataset.ddAll.split("|"); return resolveAll(w, a, da.hasAttribute("data-noask")); }
    const un = t.closest("[data-dh-undo]");
    if (un) {
      try { pushedMsg((await api("/api/dns/undo", { id: un.dataset.dhUndo })).pushed, "Undone"); openHistory(); load(); }
      catch (err) { toast(err.message, true); }
    }
  });
  document.addEventListener("submit", async e => {
    if (e.target.id !== "dn-zones-first") return;
    e.preventDefault();
    try { await api("/api/dns/zones", { zones: $("dn-zones-in").value }); load(); } catch (err) { toast(err.message, true); }
  });
  $("dn-add").addEventListener("click", () => openRecord());
  $("dn-history").addEventListener("click", openHistory);
  $("dn-history-btn").addEventListener("click", openHistory);
  $("dn-search-btn").addEventListener("click", () => {
    mSearch = !mSearch || !!q; render();
    if (mSearch) $("dn-search").focus();
  });
  function renderPick() {
    const cur = q ? "all" : view, check = `<svg class="dp-check" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12l5 5 9-10"/></svg>`;
    const row = (v, main, sub = "") => `<button type="button" class="dp-row${v === cur ? " on" : ""}" data-dp="${esc(v)}">
        <span class="dp-txt">${main}${sub ? `<span class="sub">${sub}</span>` : ""}</span>${v === cur ? check : ""}</button>`;
    const net = s => row(s.cidr, `<span class="mono">${esc(s.cidr)}</span>`, esc(s.name || (s.vlan ? `VLAN ${s.vlan}` : "")));
    const shown = st.subnets.filter(s => !s.hidden), hid = st.subnets.filter(s => s.hidden);
    const open = hid.some(s => s.cidr === cur);
    $("dp-body").innerHTML = `<div class="dp-group">${shown.map(net).join("") || `<div class="sub dp-none">No networks shown</div>`}</div>
      <div class="dp-group">${row("aliases", "Aliases")}${row("all", "All records")}</div>
      ${hid.length ? `<button type="button" class="dp-hidhead" data-dp-hid aria-expanded="${open}">
          <span>Hidden networks <span class="sub">${hid.length}</span></span>
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></button>
        <div class="dp-group dp-hid"${open ? "" : " hidden"}>${hid.map(net).join("")}</div>` : ""}
      <button type="button" class="dp-add" data-dp="+subnet">+ Add a subnet</button>`;
  }
  $("dn-pick").addEventListener("click", () => { renderPick(); openModal("dn-pick-modal"); });
  $("dp-body").addEventListener("click", e => {
    if (e.target.closest("[data-dp-hid]")) { const h = $("dp-body").querySelector(".dp-hid"), b = e.target.closest("[data-dp-hid]");
      const o = h.hidden; h.hidden = !o; b.setAttribute("aria-expanded", String(o)); return; }
    const r = e.target.closest("[data-dp]"); if (!r) return;
    closeModalId("dn-pick-modal");
    if (r.dataset.dp === "+subnet") return openSubnet();
    view = r.dataset.dp; q = ""; $("dn-search").value = ""; render();
  });
  $("dn-search").addEventListener("input", () => { q = $("dn-search").value.trim(); render(); });
  $("dn-rec-form").addEventListener("submit", saveRecord);
  $("dr-delete").addEventListener("click", () => resv ? releaseReservation() : deleteRecord());
  $("dr-reserve").addEventListener("click", reserveOnly);
  document.querySelectorAll("input[name=dr-type]").forEach(x => x.addEventListener("change", typeChanged));
  $("dr-ip").addEventListener("input", ipHint);
  $("dr-name").addEventListener("input", nameHint);
  $("dn-sub-form").addEventListener("submit", saveSubnet);
  $("ds-delete").addEventListener("click", deleteSubnet);
  $("dd-refresh").addEventListener("click", () => { sync = {}; renderDiff(); loadSync(true); });

  /* ---------- Settings: DNS zones, and the DC / UniFi links (in Integrations) ---------- */
  let integ = null;
  async function openDnsSettings() {
    try { integ = await api("/api/dns/integrations"); } catch { return; }
    try { const d = st || await api("/api/dns"); $("dz-zones").value = d.zones.join(" "); renderNetList(d.subnets); } catch {}
    const ws = integ.dc.windows_servers;
    $("di-dc").innerHTML = `<option value="">Not linked</option>` + ws.map(w => `<option value="${esc(w.host)}">${esc(w.name ? `${w.name} (${w.host})` : w.host)}</option>`).join("")
      + (ws.length ? "" : `<option disabled>No Windows servers on the Servers tab yet</option>`);
    $("di-dc").value = integ.dc.host;
    $("di-dc-remove").hidden = !integ.dc.host;
    $("di-dc-msg").textContent = integ.dc.host ? `Linked to ${integ.dc.host}.` : "";
    $("di-u-url").value = integ.unifi.url; $("di-u-site").value = integ.unifi.site; $("di-u-verify").checked = integ.unifi.verify;
    $("di-u-key").value = ""; $("di-u-key").placeholder = integ.unifi.has_key ? "Saved (paste a new one to change it)" : "";
    $("di-u-remove").hidden = !integ.unifi.url;
    $("di-u-msg").textContent = integ.unifi.url ? `Linked to ${integ.unifi.url}.` : "";
  }
  function renderNetList(subs) {
    $("dz-nets").innerHTML = subs.length ? subs.map(s => `<label class="dz-net"><input type="checkbox" data-dz-net="${esc(s.cidr)}"${s.hidden ? "" : " checked"}>
        <span class="mono">${esc(s.cidr)}</span><span class="sub">${esc(s.name || "")}${s.source === "unifi" ? " · UniFi" : ""}</span></label>`).join("")
      : `<div class="sub" style="font-size:12.5px">No networks yet. Add one on Network → DNS, or link UniFi to bring its networks in.</div>`;
  }
  $("dz-nets").addEventListener("change", async e => {
    const c = e.target.closest("[data-dz-net]"); if (!c) return;
    try { await api("/api/dns/subnets/hide", { cidr: c.dataset.dzNet, hidden: !c.checked }); st = null; }
    catch (err) { c.checked = !c.checked; toast(err.message, true); }
  });
  const unifiBody = () => ({ url: $("di-u-url").value, api_key: $("di-u-key").value, site: $("di-u-site").value || "default", verify: $("di-u-verify").checked });
  async function busy(btn, msgEl, fn) {
    $(btn).disabled = true; $(msgEl).innerHTML = `<span class="spin"></span> Working…`;
    try { await fn(); } catch (e) { $(msgEl).innerHTML = `<span class="bad-t">${esc(e.message)}</span>`; }
    finally { $(btn).disabled = false; }
  }
  $("di-dc-test").addEventListener("click", () => busy("di-dc-test", "di-dc-msg", async () => {
    if (!$("di-dc").value) throw new Error("Pick the server first.");
    $("di-dc-msg").innerHTML = `<span class="good">${esc((await api("/api/dns/integrations/test", { which: "dc", host: $("di-dc").value })).message)}</span>`;
  }));
  $("di-dc-save").addEventListener("click", () => busy("di-dc-save", "di-dc-msg", async () => {
    integ = await api("/api/dns/integrations/dc", { host: $("di-dc").value });
    $("di-dc-remove").hidden = !integ.dc.host;
    $("di-dc-msg").textContent = integ.dc.host ? `Linked to ${integ.dc.host}. Network → DNS shows how it compares with the list.` : "Unlinked.";
    st = null; sync = {};
  }));
  $("di-u-test").addEventListener("click", () => busy("di-u-test", "di-u-msg", async () => {
    $("di-u-msg").innerHTML = `<span class="good">${esc((await api("/api/dns/integrations/test", { which: "unifi", ...unifiBody() })).message)}</span>`;
  }));
  $("di-u-save").addEventListener("click", () => busy("di-u-save", "di-u-msg", async () => {
    integ = await api("/api/dns/integrations/unifi", unifiBody());
    $("di-u-key").value = ""; $("di-u-key").placeholder = "Saved (paste a new one to change it)"; $("di-u-remove").hidden = false;
    $("di-u-msg").textContent = `Linked to ${integ.unifi.url}. Network → DNS shows how it compares with the list.`;
    st = null; sync = {};
  }));
  $("di-u-remove").addEventListener("click", async () => {
    if (!await ask({ title: "Disconnect UniFi?", ok: "Disconnect", danger: true,
        html: "<p>Network → DNS stops copying changes to UniFi and forgets the API key. Nothing on UniFi is changed.</p>" })) return;
    busy("di-u-remove", "di-u-msg", async () => { await api("/api/dns/integrations/unifi", { remove: true }); await openDnsSettings(); $("di-u-msg").textContent = "Disconnected."; st = null; sync = {}; });
  });
  $("di-dc-remove").addEventListener("click", async () => {
    if (!await ask({ title: "Disconnect the DC?", ok: "Disconnect", danger: true,
        html: "<p>Network → DNS stops copying changes to the DC. Nothing on the DC is changed, and the list keeps its records.</p>" })) return;
    busy("di-dc-remove", "di-dc-msg", async () => {
      await api("/api/dns/integrations/dc", { host: "" }); await openDnsSettings(); $("di-dc-msg").textContent = "Disconnected."; st = null; sync = {}; });
  });
  $("dz-clear").addEventListener("click", async () => {
    let n = 0;
    try { n = (st || await api("/api/dns")).records.length; } catch {}
    if (!await ask({ title: "Empty the List?", ok: `Remove ${n} record${n === 1 ? "" : "s"}`, danger: true,
        html: `<p>Every record (${n}) comes off the dashboard's list. <b>Nothing on the DC or UniFi is changed</b>, so you can bring
          them in again from there. This can't be undone from History.</p>` })) return;
    try { const r = await api("/api/dns/records/clear", { confirm: true }); toast(`Emptied the list (${r.count} record${r.count === 1 ? "" : "s"}).`); st = null; sync = {}; }
    catch (e) { toast(e.message, true); }
  });
  $("dz-save").addEventListener("click", async () => {
    try { const r = await api("/api/dns/zones", { zones: $("dz-zones").value }); $("dz-zones").value = r.zones.join(" "); toast("Zones saved."); st = null; }
    catch (e) { toast(e.message, true); }
  });

  App.registerSection({
    parent: "network", id: "dns", label: "DNS", view: "dns-view",
    start() {}, stop() { clearTimeout(timer); }, reset() { st = null; sync = {}; pings = {}; },
    refresh() {}, render, onShow: load,
  });
  App.registerSettings({ title: "DNS", items: [["dns", "DNS Zones and Networks"]], onOpen: openDnsSettings });
})();
