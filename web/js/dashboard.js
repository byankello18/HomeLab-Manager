"use strict";
/* HomeLab Manager: the Dashboard tab. Everything at a glance: health, power, alerts, the cluster,
   storage, every VM, the Apps tab's websites, backups, and network and remote access.
   It draws from what the other tabs already read (status, vCenter, the UPS, TrueNAS, Veeam: the Servers
   tab's own model, svModel) and, while it's open, asks for Monitoring, the website checks, DNS and
   Tailscale every 30 seconds. Opens by default (first: true). */
(() => {
  const C = { ok: "#3fb68b", warn: "#e0a23a", bad: "#e5534b", off: "#5d6676" };
  let extra = {}, timer = null, html = "", queued = false;

  const shown = () => !document.hidden && App.current().page === "tab" && App.current().tab?.id === "dashboard";
  const pctOf = (used, size) => size ? Math.round(100 * used / size) : 0;
  const lvOf = (pct, w = 80, b = 90) => pct >= b ? "bad" : pct >= w ? "warn" : "ok";
  const card = (cls, label, inner, extraCls = "") =>
    `<section class="db-card ${cls} ${extraCls}" aria-label="${esc(label)}">${inner}</section>`;
  const head = (cls, icon, label, right = "", link = "") => `<div class="db-head">
      <span class="db-ic ${cls}">${svIcon(icon, 15)}</span><span class="db-lbl">${esc(label)}</span>
      <span class="db-sp"></span>${right}${link ? `<a class="db-open" href="${link}">Open ›</a>` : ""}</div>`;

  async function loadExtras() {
    const want = [["mon", "/api/monitoring"], ["links", "/api/links"], ["web", "/api/links/web"], ["dns", "/api/dns"], ["ts", "/api/tailscale"]];
    if (!extra.settings) want.push(["settings", "/api/settings"]);
    const got = await Promise.allSettled(want.map(([, u]) => api(u)));
    got.forEach((g, i) => { if (g.status === "fulfilled") extra[want[i][0]] = g.value; });
    draw();
  }

  function draw() {
    if (!shown() || !data) return;
    let h;
    try { h = build(); } catch (e) { console.error(e); h = `<div class="empty-state"><p>Couldn't draw the Dashboard (${esc(e.message)}).</p></div>`; }
    if (h !== html) { html = h; $("db-main").innerHTML = h; }
  }
  document.addEventListener("hlm:data", () => {
    if (!shown() || queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; draw(); });
  });

  /* ---------- the panels ---------- */
  function build() {
    vsMap = vsLinks();                                   // the Servers tab may not have drawn lately
    const { items, phys } = svItems();
    const M = svModel({ items, phys, q: "", now: Date.now() / 1000, nHidden: 0, pendingCards: "" });
    const v = vs(), ups = UPS.get(), tn = TN.servers ? TN.servers() : [];
    // two columns under the top row (alerts and storage beside the cluster and the VMs), so neither leaves a gap.
    // What's set up decides the rows: whatever is missing, the cards left fill the width, with no holes.
    const col = (cls, parts) => (parts = parts.filter(Boolean)).length ? `<div class="db-col ${cls}">${parts.join("")}</div>` : "";
    const wide = (h, on) => on && h ? h.replace(/class="(db-col|db-card) /, 'class="$1 db-wide ') : h;
    const pw = power(ups), right = col("db-right", [cluster(M, v), PVE.dashCard(card, head, M, C), vmGrid(M)]);
    let left = col("db-left", [alerts(), storage(v, tn)]);
    // no UPS: Health takes the whole top row when there's a second column to sit beside the first; else
    // alerts and storage go up beside Health. A UPS but nothing for the right column: alerts and storage side by side.
    const top = health(M, v, !pw && right ? "db-wide" : "");
    if (pw && !right) left = wide(left, true);
    // the last row: Apps and Backups side by side. With only one of them and a Network card of a tile or two,
    // that Network card sits beside it instead of across the page.
    const ap = apps(), bk = backups(tn), net = network(), fewNet = net.includes("db-nettiles few");
    const lone = !!ap !== !!bk;
    return [top, pw, left, right, PLEX.dashCard(card, head), wide(ap, !bk && !fewNet), wide(bk, !ap && !fewNet),
      lone && fewNet ? net.replace('class="db-card db-net ', 'class="db-card db-net db-half ') : net].filter(Boolean).join("");
  }

  function health(M, v, extraCls = "") {
    // Health only: things that are on. Powered-off VMs and hosts in maintenance don't count anywhere here.
    const on = e => e.level !== "off";
    const seg = list => list.map(e => e.level);
    const vmsOn = M.vms.filter(on);
    const hosts = M.entities.filter(e => (String(e.key).startsWith("esx:") || /^pve:[^:]+:n:/.test(e.key)) && on(e));
    const phys = M.entities.filter(e => e.where === "physical" && on(e));
    const dsLv = d => !d.accessible ? "bad" : (d.pct ?? 0) >= 90 ? "bad" : (d.pct ?? 0) >= 80 ? "warn" : "ok";
    const storage = [...(v?.ok ? v.datastores.map(dsLv) : []), ...seg(M.entities.filter(e => String(e.key).startsWith("tn:"))), ...PVE.storage().map(x => x.bad ? "bad" : x.lv || "ok")];
    const { n: nWeb, mon, web } = webSummary();
    const apps = mon.map(l => web[l.id].up ? "ok" : "bad");
    const bk = new Map();
    for (const s of Object.values(data.veeam || {})) for (const x of s.vms || []) {
      const k = x.name.toLowerCase();
      const lv = x.result === "bad" ? "bad" : M.issues.some(i => i.cat === "backup" && i.what === x.name) ? "warn" : "ok";
      if (!bk.has(k) || svRank[lv] > svRank[bk.get(k)]) bk.set(k, lv);
    }
    for (const x of PVE.backupGuests()) {
      const k = x.name.toLowerCase();
      if (!bk.has(k) || svRank[x.lv] > svRank[bk.get(k)]) bk.set(k, x.lv);
    }
    const meters = [["VMs", seg(vmsOn)], ["Hosts", seg([...hosts, ...phys])], ["Storage", storage],
      nWeb ? ["Apps", apps] : null, bk.size ? ["Backups", [...bk.values()]] : null].filter(m => m && m[1].length);
    const all = meters.flatMap(m => m[1]), okN = all.filter(l => l === "ok").length;
    const iss = [...M.issues].sort((x, y) => (y.level === "bad") - (x.level === "bad"));
    const nBad = iss.filter(i => i.level === "bad").length, n = iss.length;
    const title = nBad ? "Something needs you" : n ? "A few things to look at" : "All good";
    const sub = [all.length ? `${okN} of ${all.length} healthy` : "", data.generated ? `checked ${ago(data.generated)}` : ""].filter(Boolean).join(" · ");
    const meter = ([label, lv]) => {
      const good = lv.filter(l => l === "ok").length, worst = lv.includes("bad") ? "bad" : lv.includes("warn") ? "warn" : "ok";
      const order = { bad: 0, warn: 1, ok: 2 };
      return `<div class="db-meter ${worst}"><div class="db-meter-t"><span>${label}</span><b>${good}<small> / ${lv.length}</small></b></div>
        <div class="db-mbar">${[...lv].sort((x, y) => order[x] - order[y]).map(l => `<i class="${l}"></i>`).join("")}</div></div>`;
    };
    const issue = i => `<a class="db-issue ${i.level === "bad" ? "bad" : "warn"}" href="${i.key ? `#servers/${encodeURIComponent(i.key)}` : "#servers"}">
        <span class="db-issue-t"><b>${esc(i.what)}</b><span>${esc(i.text || "")}</span></span>${i.where ? `<span class="db-issue-w">${esc(i.where)}</span>` : ""}<span class="db-chev">›</span></a>`;
    // nothing to check yet: say where to start, rather than "All good" about nothing
    const fresh = !meters.length && !n;
    const right = n ? `${iss.slice(0, 4).map(issue).join("")}${n > 4 ? `<a class="db-more" href="#servers">${plural(n - 4, "more thing")} to look at ›</a>` : ""}`
      : fresh ? `<div class="db-start"><b>Get started</b>
          <a href="#servers" data-db-add>${svIcon("vm", 15)}<span><b>Add a VM</b><span>updates, health and containers, over SSH</span></span></a>
          <a href="#settings/integrations">${svIcon("host", 15)}<span><b>Connect your servers</b><span>vCenter, Proxmox, TrueNAS, a UPS and more</span></span></a></div>`
      : `<div class="db-allok"><span class="db-dot" style="--c:${C.ok}"></span><span><b>Nothing needs you</b><span>Everything that's on is healthy.</span></span></div>`;
    return card("db-health" + (nBad ? " bad" : n ? " warn" : "") + (extraCls ? " " + extraCls : ""), "Health", `
      <div class="db-health-txt">
        <div class="db-kicker">At a Glance</div>
        <h2>${fresh ? "Welcome" : title}</h2>
        <p>${esc(fresh ? "Nothing is set up to watch yet." : sub)}</p>
        <div class="db-meters">${meters.map(meter).join("")}</div>
      </div>
      <div class="db-issues">${right}</div>`);
  }

  function power(u) {
    if (!u?.configured) return "";
    if (u.ok === false) return card("db-power", "Power", `${head("power", "power", "Power", `<span class="sub">${esc(u.label || u.model || "UPS")}</span>`, "#servers/ups")}
      <p class="warn-t">Can't read the UPS: ${esc(u.error || "no answer")}</p>`);
    const onB = u.status === "battery";
    const hist = (u.history || []).filter(p => Array.isArray(p) && p[1] != null);
    let chart = "", foot = "";
    if (hist.length > 2) {
      const t0 = Date.now() / 1000 - 86400, max = Math.max(...hist.map(p => p[1])) * 1.15 || 1;
      const pts = hist.filter(p => p[0] >= t0).map(p => [((p[0] - t0) / 86400 * 300).toFixed(1), (70 - p[1] / max * 66).toFixed(1)]);
      if (pts.length > 1) {
        const line = pts.map((p, i) => `${i ? "L" : "M"}${p[0]} ${p[1]}`).join(" ");
        chart = `<svg class="db-pchart" viewBox="0 0 300 70" preserveAspectRatio="none" role="img" aria-label="Power use over 24 hours">
          <defs><linearGradient id="db-pw" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#2dd4bf" stop-opacity=".35"/><stop offset="1" stop-color="#2dd4bf" stop-opacity="0"/></linearGradient></defs>
          <path d="${line} L${pts[pts.length - 1][0]} 70 L${pts[0][0]} 70 Z" fill="url(#db-pw)"/>
          <path d="${line}" fill="none" stroke="#2dd4bf" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;
        const peak = hist.filter(p => p[0] >= t0).reduce((a, p) => p[1] > a[1] ? p : a, [0, 0]);
        foot = `<div class="db-axis"><span>24h ago</span><span>peak ${esc(UPS.fmtW(peak[1]))} · ${esc(new Date(peak[0] * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }))}</span><span>now</span></div>`;
      }
    }
    const wire = live => `<span class="db-wire${live ? "" : " idle"}"><span class="db-dots"></span></span>`;
    return card("db-power", "Power", `${head("power", "power", "Power", `<span class="sub">${esc(u.label || u.model || "UPS")}</span>`, "#servers/ups")}
      <div class="db-pnums">
        <div class="db-big">${esc(String(u.watts ?? "—"))}<small>W</small></div>
        <div><b>${u.charge != null ? Math.round(u.charge) + "%" : "—"}</b><span>battery</span></div>
        <div><b>${u.runtime ? esc(dur(u.runtime)) : "—"}</b><span>runtime</span></div>
      </div>
      <div class="db-flow${onB ? " onbatt" : ""}"><span>Mains</span>${wire(!onB)}<span>UPS</span>${wire(true)}<span>Rack</span></div>
      ${onB ? `<p class="warn-t" style="margin:0">On battery${u.reason ? `: ${esc(u.reason)}` : ""}</p>` : ""}
      ${chart}${foot}`);
  }

  function alerts() {
    const m = extra.mon;
    const open = m ? (m.open || []).filter(a => a.alerting).sort((a, b) => (b.level === "bad") - (a.level === "bad")) : [];
    const plan = m?.plan;
    const planRow = !plan ? "" : plan.active
      ? `<div class="db-plan bad">${svIcon("power", 16)}<span><b>Shutdown plan running</b><span>see Monitoring</span></span></div>`
      : plan.armed ? `<div class="db-plan">${svIcon("power", 16)}<span><b>Shutdown plan armed</b><span>first stage at ${esc(String(Math.max(...(plan.stages || []).map(s => s.pct || 0), 0)))}% battery</span></span></div>`
      : `<div class="db-plan off">${svIcon("power", 16)}<span><b>Shutdown plan off</b><span>set it up on Monitoring</span></span></div>`;
    const rows = !m ? `<p class="sub"><span class="spin"></span> Loading…</p>`
      : open.length ? open.slice(0, 3).map(a => `<a class="db-alert" href="${esc(a.url || "#monitoring")}"${/^https?:/.test(a.url || "") ? ` target="_blank" rel="noopener"` : ""}>
          <span class="db-dot" style="--c:${a.level === "bad" ? C.bad : C.warn}"></span>
          <span><b>${esc(a.title)}</b><span>${esc(a.text)}</span></span></a>`).join("")
          + (open.length > 3 ? `<a class="db-more" href="#monitoring">${plural(open.length - 3, "more alert")} ›</a>` : "")
      : `<p class="db-quiet">No open alerts.</p>`;
    return card("db-alerts" + (open.length ? "" : " calm"), "Alerts", `<div class="db-head"><span class="db-lbl db-alerts-lbl">Open Alerts</span><span class="db-sp"></span><span class="db-count">${m ? open.length : ""}</span></div>
      ${rows}${planRow}`);
  }

  function cluster(M, v) {
    if (!v?.ok || !v.hosts.length) return "";
    const live = v.hosts.filter(x => x.connection === "connected" && !x.maintenance);
    const avg = k => live.length ? Math.round(live.reduce((a, x) => a + (x[k] || 0), 0) / live.length) : null;
    const name = (v.clusters || []).filter(c => c.hosts.length).map(c => c.name).join(", ") || "ESXi hosts";
    const ver = (v.vcenter || "").match(/vCenter Server ([\d.]+)/)?.[1];
    const R = 32, L = 2 * Math.PI * R;
    const gauge = (label, pct, color) => pct == null ? "" : `<div class="db-gauge" role="img" aria-label="${label} ${Math.round(pct)} percent">
        <svg width="76" height="76" viewBox="0 0 80 80" aria-hidden="true"><circle cx="40" cy="40" r="${R}" fill="none" stroke="#1e2733" stroke-width="7"/>
        <circle cx="40" cy="40" r="${R}" fill="none" stroke="${color}" stroke-width="7" stroke-linecap="round" stroke-dasharray="${(L * Math.min(pct, 100) / 100).toFixed(1)} ${L.toFixed(1)}" transform="rotate(-90 40 40)" style="filter:drop-shadow(0 0 5px ${color})"/></svg>
        <span><b>${Math.round(pct)}%</b><small>${label}</small></span></div>`;
    const ent = new Map(M.entities.map(e => [e.key, e]));
    const hosts = v.hosts.map(x => {
      const e = ent.get("esx:" + x.name) || { level: "ok", note: "" };
      const down = x.connection !== "connected";
      const nVm = v.vms.filter(m => m.host === x.name && m.power === "poweredOn" && !m.template).length;
      const memColor = (x.mem_pct ?? 0) >= 85 ? C.warn : "#a78bfa";
      return `<a class="db-host${down || x.maintenance ? " dim" : ""}" href="#servers/${encodeURIComponent("esx:" + x.name)}">
        <div class="db-host-h"><span class="db-dot" style="--c:${C[e.level] || C.ok}"></span><b>${esc(shortName(x.name))}</b>
          <span class="${e.level === "warn" || e.level === "bad" ? e.level + "-t" : "sub"}">${esc(e.note || (x.version ? "ESXi " + x.version.replace(/^VMware ESXi /, "").split(" ")[0] : ""))}</span></div>
        <div class="db-gauges">${down ? `<span class="bad-t">${esc(x.connection || "disconnected")}</span>` : gauge("CPU", x.cpu_pct, "#60a5fa") + gauge("Mem", x.mem_pct, memColor)}</div>
        <div class="db-host-f"><span>${plural(nVm, "VM")} on</span><span>${x.uptime ? "up " + esc(dur(x.uptime)) : ""}</span></div></a>`;
    }).join("");
    return card("db-cluster", "Cluster", `${head("host", "host", "Cluster", `<span class="db-meta">${esc(name)}${ver ? ` · vCenter ${esc(ver)}` : ""} · ${plural(v.hosts.length, "host")}</span>
      ${avg("cpu_pct") != null ? `<span class="db-avg"><b>${avg("cpu_pct")}%</b> CPU · <b>${avg("mem_pct")}%</b> memory</span>` : ""}`)}
      <div class="db-hosts">${hosts}</div>`);
  }

  function storage(v, tn) {
    const rows = [], offs = [];
    for (const s of tn) {
      const nm = s.label || s.system?.hostname || s.host;
      if (s.off) { offs.push(`<div class="db-off-row"><span class="db-ring-dot"></span><span><b>${esc(nm)}</b> <span class="sub">· off${s.last_seen ? ` · last on ${esc(ago(s.last_seen))}` : ""}</span></span></div>`); continue; }
      if (!s.ok) continue;
      for (const p of s.pools || []) rows.push({ name: p.name, where: `${nm}${p.layout ? " · " + p.layout : ""}`, pct: pctOf(p.used, p.size), bad: !p.healthy, key: "tn:" + s.id });
    }
    if (v?.ok) for (const d of v.datastores || []) rows.push({ name: d.name, where: "datastore", pct: Math.round(d.pct ?? 0), bad: !d.accessible, key: "" });
    for (const x of PVE.storage()) rows.push({ name: x.name, where: x.where, pct: x.pct, bad: x.bad, key: x.key });
    if (!rows.length && !offs.length) return "";
    const free = rows.length ? "" : "";
    const bar = r => {
      const lv = r.bad ? "bad" : lvOf(r.pct);
      return `<div class="db-pool"><div class="db-pool-h"><b>${esc(r.name)}</b><span class="sub">${esc(r.where)}</span>
          <span class="db-pct ${lv}">${r.bad ? "not healthy" : r.pct + "%"}</span></div>
        <div class="db-bar"><div class="${lv}" style="width:${Math.min(r.pct, 100)}%"></div></div></div>`;
    };
    rows.sort((a, b) => b.pct - a.pct);
    return card("db-storage", "Storage", `${head("storage", "storage", "Storage", `<span class="db-meta">${plural(rows.length, "pool")}${free}</span>`)}
      ${rows.slice(0, 5).map(bar).join("")}${rows.length > 5 ? `<a class="db-more" href="#servers">${`${rows.length - 5} more`} ›</a>` : ""}${offs.join("")}`);
  }

  function vmGrid(M) {
    const all = [...M.vms, ...M.phys];
    if (!all.length) return "";
    const on = M.vms.filter(x => x.level !== "off").length;
    const upd = (data.hosts || []).filter(h => h.ok && h.total).length;
    const tile = x => {
      const cpu = x.bars?.find(b => b[0] === "CPU")?.[1];
      return `<a class="db-vm ${x.level}" href="#servers/${encodeURIComponent(x.key)}" title="${esc(x.name)}">
        <span class="db-vm-h"><span class="db-dot" style="--c:${C[x.level] || C.ok}"></span><b>${esc(x.name)}</b></span>
        <span class="db-vm-bar"><span style="width:${cpu != null ? Math.min(Math.round(cpu), 100) : 0}%;background:${C[x.level] || C.ok}"></span></span>
        <span class="db-vm-n">${esc(x.note || (x.level === "ok" ? (x.where ? "on " + x.where : "OK") : ""))}</span></a>`;
    };
    const legend = [["ok", "Healthy"], ["warn", "Look at"], ["bad", "Serious"], ["off", "Off"]]
      .map(([k, l]) => `<span><i style="background:${C[k]}"></i>${l}</span>`).join("");
    return card("db-vms", "Virtual machines", `${head("vm", "vm", "VMs", `<span class="db-meta"><b>${on}</b> of ${M.vms.length} on${upd ? ` · ${plural(upd, "VM")} with updates` : ""}</span><span class="db-legend">${legend}</span>`, "#servers")}
      <div class="db-vmgrid">${all.map(tile).join("")}</div>`);
  }

  function webSummary() {
    const links = extra.links?.links || [], web = extra.web?.links || {};
    const mon = links.filter(l => l.monitor !== false && web[l.id]);
    return { n: mon.length, up: mon.filter(l => web[l.id].up).length, mon, web };
  }

  function apps() {
    const { n, up, mon, web } = webSummary();
    if (!extra.links) return "";
    if (!n) return "";
    const now = Date.now() / 1000, B = 1800, cur = Math.floor(now / B) * B;
    const strip = r => {
      const by = new Map((r.hist || []).map(h => [h[0], h]));
      return Array.from({ length: 48 }, (_, i) => {
        const h = by.get(cur - (47 - i) * B);
        const cls = !h ? "none" : h[2] >= h[1] ? "down" : h[2] ? "some" : "up";
        return `<i class="${cls}"></i>`;
      }).join("");
    };
    const list = [...mon].sort((a, b) => (web[a.id].up - web[b.id].up) || a.name.localeCompare(b.name));
    const row = l => {
      const r = web[l.id];
      return `<a class="db-app" href="${esc(l.url)}" target="_blank" rel="noopener" title="${esc(r.up ? `Answering${r.code ? " (" + r.code + ")" : ""}` : r.error || "Not answering")}">
        <span class="db-app-n"><span class="db-dot" style="--c:${r.up ? C.ok : C.bad}"></span><b>${esc(l.name)}</b></span>
        <span class="db-strip" aria-hidden="true">${strip(r)}</span>
        <span class="db-ms${r.up ? "" : " bad"}">${r.up && r.ms != null ? r.ms + " ms" : "down"}</span></a>`;
    };
    return card("db-apps", "Apps", `${head("dns", "dns", "Apps", `<span class="db-meta"><b>${up}</b> of ${n} answering</span>`, App.hidden.has("apps") ? "" : "#apps")}
      <div class="db-applist">${list.slice(0, 8).map(row).join("")}</div>
      ${list.length > 8 && !App.hidden.has("apps") ? `<a class="db-more" href="#apps">${`${list.length - 8} more`} ›</a>` : ""}
      <div class="db-axis db-axis-apps"><span>24h ago</span><span>now</span></div>`);
  }

  function veeamJobs() {
    return Object.values(data.veeam || {}).flatMap(s => (s.jobs || []).map(j => ({ ...j, server: s.host })));
  }


  function backups(tn) {
    const jobs = veeamJobs();
    const tasks = tn.filter(s => s.ok).flatMap(s => (s.tasks || []).filter(t => t.enabled !== false).map(t => ({ ...t, server: s.label || s.host })));
    const pve = PVE.backupJobs(), bare = PVE.unprotected();
    if (!jobs.length && !tasks.length && !pve.length) return "";
    const D = 86400, today = new Date(); today.setHours(0, 0, 0, 0);
    const start = today.getTime() / 1000 - 13 * D;
    const rank = { fail: 4, run: 3, warn: 2, ok: 1 };
    const kind = r => /run/i.test(r) ? "run" : /fail|error/i.test(r) ? "fail" : /warn/i.test(r) ? "warn" : r === "ok" || /success/i.test(r) ? "ok" : "";
    const days = runs => {
      const by = Array(14).fill("");
      runs.forEach(({ at, k }) => {
        const i = Math.floor((at - start) / D);
        if (i >= 0 && i < 14 && k && (rank[k] || 0) > (rank[by[i]] || 0)) by[i] = k;
      });
      return by.map(k => `<i class="${k || "none"}"></i>`).join("");
    };
    const rows = [];
    for (const j of jobs) {
      const runs = (j.runs || []).map(r => ({ at: r.start, k: kind(r.result) }));
      const last = (j.runs || []).slice().sort((a, b) => b.start - a.start)[0];
      const running = last && kind(last.result) === "run";
      rows.push({ name: j.name, what: `${(last?.vms || []).length ? plural(last.vms.length, "VM") + " · " : ""}Veeam`, grid: days(runs),
        last: running ? "running" : last ? ago(last.end || last.start) : "never", cls: running ? "run" : last && kind(last.result) === "fail" ? "bad-t" : "sub" });
    }
    for (const t of tasks) {
      const k = t.state === "ok" ? "ok" : t.state === "running" ? "run" : t.state === "failed" || t.error ? "fail" : "";
      rows.push({ name: `${t.kind}${t.name ? ": " + t.name : ""}`, what: `${t.server} · TrueNAS`, grid: days(t.at ? [{ at: t.at, k }] : []),
        last: t.at ? ago(t.at) : "never", cls: k === "fail" ? "bad-t" : "sub" });
    }
    for (const j of pve) {
      const runs = (j.runs || []).map(r => ({ at: r.start, k: r.result === "running" ? "run" : r.result === "failed" ? "fail" : r.result }));
      const last = (j.runs || []).slice().sort((a, b) => b.start - a.start)[0];
      const running = last?.result === "running";
      rows.push({ name: j.name, what: `${j.all ? "all VMs" : plural(j.guests.length, "VM")} · ${j.storage} · Proxmox`, grid: days(runs),
        last: running ? "running" : last ? ago(last.end || last.start) : "never", cls: running ? "run" : last?.result === "failed" ? "bad-t" : "sub" });
    }
    const runningNow = [...jobs.filter(j => (j.runs || []).some(r => kind(r.result) === "run")).map(j => j.name),
      ...pve.filter(j => (j.runs || []).some(r => r.result === "running")).map(j => j.name)];
    const srcs = [jobs.length && "Veeam", tasks.length && "TrueNAS", pve.length && "Proxmox"].filter(Boolean);
    const srcTxt = srcs.length > 1 ? srcs.slice(0, -1).join(", ") + " and " + srcs.at(-1) : srcs[0];
    return card("db-backups", "Backups", `${head("backup", "backup", "Backups", `<span class="db-meta">${srcTxt} · last 14 days</span>
      ${runningNow.length ? `<span class="db-running"><span class="db-live"></span>${esc(runningNow[0])} running</span>` : ""}`)}
      <div class="db-jobs">${rows.slice(0, 7).map(r => `<div class="db-job"><span class="db-job-n"><b>${esc(r.name)}</b><span class="sub">${esc(r.what)}</span></span>
        <span class="db-days" aria-hidden="true">${r.grid}</span><span class="db-last ${r.cls}">${esc(r.last)}</span></div>`).join("")}</div>
      ${bare.length ? `<div class="db-bare" title="${esc(bare.map(g => g.name).join(", "))}"><span class="warn-t">${plural(bare.length, "Proxmox VM")} in no backup job</span> <span class="sub">${esc(bare.slice(0, 4).map(g => g.name).join(", "))}${bare.length > 4 ? "…" : ""}</span></div>` : ""}`);
  }

  function network() {
    const tiles = [], d = extra.dns, t = extra.ts, s = extra.settings;
    if (d) {
      const nRec = (d.records || []).length, nZones = (d.zones || []).length;
      if (nZones || nRec) tiles.push(["DNS records", String(nRec), `in ${plural(nZones, "zone")}${d.linked?.dc ? " · linked to the DC" : ""}`, ""]);
      if (d.linked?.unifi) tiles.push(["UniFi clients", String((d.clients || []).length), d.unifi_ok ? "seen by the gateway" : "UniFi not answering", d.unifi_ok ? "" : "warn-t"]);
    }
    if (t && t.state && t.state !== "not_installed") {
      const ok = t.state === "running" || t.state === "connected";
      tiles.push(["Tailscale", ok ? "Connected" : t.state.replace(/_/g, " "), ok ? (t.advertise ? "subnet route on" : "this VM only") : "see Settings → Tailscale", ok ? "good" : "warn-t"]);
    }
    if (s?.https) tiles.push(["HTTPS", s.https.on ? "On" : "Off", s.https.on ? (s.https.own_cert ? "your own certificate" : "the dashboard's own CA") : "Settings → Web Address", s.https.on ? "good" : "warn-t"]);
    if (!tiles.length) return "";
    return card("db-net", "Network and access", `${head("net", "net", "Network & Access")}
      <div class="db-nettiles${tiles.length <= 2 ? " few" : ""}">${tiles.map(([l, val, sub, cls]) => `<div><span class="sub">${esc(l)}</span><b>${esc(val)}</b><span class="${cls || "sub"}">${esc(sub)}</span></div>`).join("")}</div>`);
  }

  document.addEventListener("click", e => {
    const a = e.target.closest?.("[data-db-add]");
    if (a) { e.preventDefault(); openAdd(); }
  });

  App.registerTab({
    id: "dashboard", first: true, label: "Dashboard", view: "dashboard-view",
    icon: "M4 13h6V4H4zM14 20h6v-9h-6zM14 4v4h6V4zM4 20h6v-4H4z",
    start() {}, stop() { clearInterval(timer); timer = null; },
    reset() { extra = {}; html = ""; },
    refresh() { if (shown()) loadExtras(); },
    render: draw,
    onShow() {
      if (App.isPhone()) $("mob-title").textContent = "Dashboard";
      html = ""; $("db-main").classList.add("intro"); draw(); loadExtras();
      setTimeout(() => $("db-main").classList.remove("intro"), 700);
      clearInterval(timer);
      timer = setInterval(() => { if (shown()) loadExtras(); }, 30_000);
    },
  });
})();
