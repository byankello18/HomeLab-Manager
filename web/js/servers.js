/* The Servers tab's layout: the Health Dashboard row, then Infrastructure and VMs on the left, and
   whatever is picked on the right (Health when nothing is). On a phone: Health, then the lists; a tap
   opens that item's own page. The pages themselves come from vms.js, vcenter.js, pve.js, truenas.js and ups.js (shared parts in cards.js). */
"use strict";
let svSel = "";
try { svSel = localStorage.getItem("homelabmgr-sv-sel") || ""; } catch {}
function svSelect(k) {
  svSel = k || "";
  try { localStorage.setItem("homelabmgr-sv-sel", svSel); } catch {}
  render();
}

const SV_ICON = {
  health: '<path d="M3 12h4l2.5-6 5 12 2.5-6h4"/>',
  storage: '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6"/>',
  vm: '<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8"/>',
  host: '<rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/>',
  backup: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
  power: '<path d="M13 2L4 14h7l-1 8 9-12h-7z"/>',
  dns: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  net: '<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-2h12v2"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  web: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M7 6.5h.01M10 6.5h.01"/>',
  lock: '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>',
  reset: '<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>',
  apps: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  tabs: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M9.5 4v5M15.5 4v5"/>',
  palette: '<path d="M12 3a9 9 0 1 0 0 18c1.2 0 1.8-.8 1.8-1.7 0-1.3-1-1.6-1-2.8 0-1 .8-1.5 1.8-1.5H17a4 4 0 0 0 4-4c0-4.4-4-8-9-8z"/><circle cx="7.5" cy="11" r=".6"/><circle cx="10" cy="7" r=".6"/><circle cx="15" cy="7.5" r=".6"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-3.4 3.3-5.5 6.5-5.5s5.9 2.1 6.5 5.5"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18.5 14.8c1.6.8 2.7 2.6 3 5.2"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l3 3M15 8l2 2"/>',
  mail: '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/>',
  play: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M10 9l5 3-5 3z"/>',
  hw: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M10 10h4v4h-4zM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
};
const svIcon = (cat, size = 15) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${SV_ICON[cat] || SV_ICON.vm}</svg>`;
const svRank = { ok: 0, off: 0, "": 0, warn: 1, bad: 2 };

/* ---------- what's what: every item, its state, and the problems worth knowing ---------- */
function svModel(ctx) {
  const v = vs(), ups = UPS.get(), issues = [], entities = [];
  const add = (key, level, cat, what, text, where) => issues.push({ key, level, cat, what, text, where: where || "" });
  const px = PVE.summary();               // Proxmox: its guests join the VMs, its nodes the infrastructure

  // VMs with the OS connected
  const vmItem = h => {
    const m = vsMap.get(h.host), pl = PVE.linkOf(h.host), name = h.name || h.host, where = m?.host ? shortName(m.host) : pl ? pl.g.node : "";
    if (vsOff(h)) return { key: h.host, name, level: "off", note: vsMap.get(h.host).power === "suspended" ? "Suspended" : "Off", where };
    if (pl && pl.g.status !== "running") return { key: h.host, name, level: pl.g.onboot && pl.g.status === "stopped" ? "warn" : "off", note: pl.g.status === "stopped" ? (pl.g.onboot ? "Stopped" : "Off") : "Unknown", where };
    if (booting(h)) return { key: h.host, name, level: "off", note: "Starting", where };
    if (!h.ok) {
      add(h.host, "bad", "vm", name, h.error ? String(h.error).split("\n")[0] : "Can't connect", where);
      return { key: h.host, name, level: "bad", note: "Unreachable", where };
    }
    const x = health(h), probs = [];
    let lv = "ok";
    const bump = l => { if (svRank[l] > svRank[lv]) lv = l; };
    if (h.failed_units?.length) { bump("bad"); probs.push(plural(h.failed_units.length, "failed service")); }
    if (x.unhealthy.length) { bump("bad"); probs.push(plural(x.unhealthy.length, "unhealthy container")); }
    if (x.worstDisk >= 80) { bump(x.worstDisk >= 90 ? "bad" : "warn"); probs.push(`disk ${Math.round(x.worstDisk)}% full`); }
    if (h.total) { bump("warn"); probs.push(`${plural(h.total, "update")}${h.security ? `, ${h.security} security` : ""}`); }
    if (h.reboot_required) { bump("warn"); probs.push("reboot needed"); }
    if (timeDiffs(h).length) { bump("warn"); probs.push("settings differ"); }
    if (m && oldSnap(m)) { bump("warn"); probs.push("old snapshot"); }
    if (m?.alarms?.length) { bump(m.alarms.some(a => a.status === "red") ? "bad" : "warn"); probs.push("vCenter alarm"); }
    if (lv !== "ok") add(h.host, lv, "vm", name, probs.join(" · "), where);
    const note = h.total ? plural(h.total, "update") : x.worstDisk >= 80 ? `disk ${Math.round(x.worstDisk)}%` : probs[0] || "";
    // CPU as vCenter sees it when it can (the OS's load average otherwise), memory as the OS sees it
    // (a nearly full disk already shows as the note)
    const cpu = m?.cpu_pct ?? (h.cpus ? x.loadPct : null);
    const bars = [["CPU", cpu, level(cpu ?? 0, 80, 95)], ["Mem", h.mem?.total ? x.memPct : null, level(x.memPct, 85, 95)]].filter(b => b[1] != null);
    return { key: h.host, name, level: lv, note, where, bars, os: osOf(h) };
  };
  const vcItem = m => {
    const where = m.host ? shortName(m.host) : "";
    if (m.power !== "poweredOn") return { key: "vc:" + m.id, name: m.name, level: "off", note: POWER[m.power] || "Off", where };
    const probs = [];
    let lv = "ok";
    if (m.alarms?.length) { lv = m.alarms.some(a => a.status === "red") ? "bad" : "warn"; probs.push(m.alarms.map(a => a.name).join(", ")); }
    if (oldSnap(m)) { lv = svRank[lv] < 1 ? "warn" : lv; probs.push("old snapshot"); }
    if (m.tools !== "guestToolsRunning") { lv = svRank[lv] < 1 ? "warn" : lv; probs.push("VMware Tools not running"); }
    if (lv !== "ok") add("vc:" + m.id, lv, "vm", m.name, probs.join(" · "), where);
    const bars = [["CPU", m.cpu_pct, level(m.cpu_pct ?? 0, 80, 95)], ["Mem", m.mem_pct, level(m.mem_pct ?? 0, 85, 95)]].filter(b => b[1] != null);
    const os = /windows/i.test(m.guest_os || "") ? "windows" : /linux|ubuntu|debian|centos|red hat|rhel|suse|rocky|alma|photon/i.test(m.guest_os || "") ? "linux" : "";
    return { key: "vc:" + m.id, name: m.name, level: lv, note: lv === "ok" ? "On" : probs[0], where, bars, os };
  };
  const q = (ctx.q || "").toLowerCase();
  const vms = ctx.items.map(it => it.h ? vmItem(it.h) : vcItem(it.m))
    .concat(px.guests.filter(g => !q || [g.name, g.where].join(" ").toLowerCase().includes(q)))
    .sort((a, b) => (a.level === "off") - (b.level === "off") || a.name.localeCompare(b.name));
  const phys = ctx.phys.map(it => ({ ...vmItem(it.h), where: "physical" }));
  entities.push(...vms, ...phys);

  // the UPS
  let upsItem = null;
  if (ups?.configured) {
    const onB = ups.status === "battery", low = ups.low || (onB && ups.charge != null && ups.charge < 25);
    const lv = ups.ok === false ? "warn" : low ? "bad" : onB || ups.overload || ups.replace ? "warn" : "ok";
    const name = ups.label || ups.model || "UPS";
    upsItem = { key: "ups", name, kind: "UPS", level: lv, note: ups.ok ? `${UPS.fmtW(ups.watts)} · ${ups.charge != null ? Math.round(ups.charge) + "%" : ""}` : ups.ok === false ? "Can't read it" : "", bars: [] };
    if (lv !== "ok") add("ups", lv, "power", name, ups.ok === false ? ups.error : [onB ? "on battery" : "", low ? "battery low" : "", ups.overload ? "overloaded" : "", ups.replace ? "replace the battery" : ""].filter(Boolean).join(" · "));
    entities.push(upsItem);
  }

  // vSphere hosts and clusters
  const hostItem = x => {
    const down = x.connection !== "connected";
    const red = x.sensors.some(s => s.status === "red") || x.alarms.some(a => a.status === "red");
    const lv = down || red ? "bad" : x.maintenance ? "off" : x.sensors.length || x.alarms.length ? "warn" : "ok";
    const what = [...x.alarms.map(a => a.name), ...x.sensors.map(s => s.name)].join(" · ");
    if (svRank[lv]) add("esx:" + x.name, lv, "host", shortName(x.name), down ? `${x.connection || "disconnected"}` : what, x.cluster || "");
    const bars = down || x.maintenance ? [] : [["CPU", x.cpu_pct, level(x.cpu_pct ?? 0, 80, 95)], ["Mem", x.mem_pct, level(x.mem_pct ?? 0, 85, 95)]].filter(b => b[1] != null);
    return { key: "esx:" + x.name, name: shortName(x.name), level: lv, note: down ? "Disconnected" : x.maintenance ? "Maintenance" : what ? (x.alarms[0]?.name || x.sensors[0]?.name || "") : "", bars, id: x.id };
  };
  const infra = [];
  if (upsItem) infra.push(upsItem);
  if (v?.ok) {
    const done = new Set();
    for (const c of (v.clusters || []).filter(c => c.hosts.length)) {
      const hs = v.hosts.filter(x => c.hosts.includes(x.name)).map(hostItem);
      hs.forEach(h => done.add(h.key));
      const live = v.hosts.filter(x => c.hosts.includes(x.name) && x.connection === "connected" && !x.maintenance);
      const avg = k => live.length ? live.reduce((a, x) => a + (x[k] || 0), 0) / live.length : null;
      const lv = hs.reduce((a, h) => svRank[h.level] > svRank[a] ? h.level : a, "ok");
      infra.push({ key: "cl:" + c.name, name: c.name, kind: "cluster", level: lv, note: plural(hs.length, "host"),
        bars: [["CPU", avg("cpu_pct"), "ok"], ["Mem", avg("mem_pct"), "ok"]].filter(b => b[1] != null) });
      hs.forEach(h => infra.push({ ...h, sub: true }));
      entities.push(...hs);
    }
    for (const x of v.hosts) {
      if (done.has("esx:" + x.name)) continue;
      const h = hostItem(x);
      infra.push({ ...h, kind: "ESXi" });
      entities.push(h);
    }
    for (const d of v.datastores) {
      if (!d.accessible) add(dsKey(d, v), "bad", "storage", d.name, "not accessible");
      else if ((d.pct ?? 0) >= 80) add(dsKey(d, v), level(d.pct, 80, 90), "storage", d.name, `${Math.round(d.pct)}% full · ${bytes(d.free)} free`);
    }
  } else if (v && !v.ok) add("", "warn", "host", "vCenter", v.error || "Can't read it");

  // TrueNAS
  for (const t of TN.summary()) {
    const item = { key: "tn:" + t.id, name: t.name, kind: "TrueNAS", level: t.level || "ok", note: t.error || t.note,
      bars: t.pools.slice(0, 2).map(p => [p.name, p.pct, p.lv || "ok"]) };
    infra.push(item);
    entities.push(item);
    t.issues.forEach(i => add(item.key, i.level, i.cat || "storage", i.what, i.text, t.name));
  }

  // server hardware (BMCs): its own row when it isn't tied to an ESXi host; its problems either way
  for (const b of BMC.summary()) {
    if (b.own) {
      const item = { key: b.key, name: b.name, kind: "Server", level: b.level, note: b.note, bars: [] };
      infra.push(item);
      entities.push(item);
    }
    b.issues.forEach(i => add(b.key, i.level, "hw", i.what, i.text, b.name));
  }

  // Proxmox: a cluster with its nodes under it, or a standalone node; its problems
  for (const i of px.infra) {
    infra.push(i);
    if (!i.pveCluster) entities.push(i);
  }
  px.issues.forEach(i => add(i.key, i.level, i.cat, i.what, i.text, i.where));

  // Veeam: its row, and its problems (a VM's own backup problem opens that VM)
  for (const b of VEEAM.summary()) {
    const item = { key: b.key, name: b.name, kind: "Backups", level: b.level, note: b.note, bars: [] };
    infra.push(item);
    entities.push(item);
    b.issues.forEach(i => {
      const vm = i.vm && [...vms, ...phys].find(x => VEEAM.norm(x.name) === VEEAM.norm(i.vm));
      add(vm ? vm.key : b.key, i.level, i.cat, i.what, i.text, i.where);
    });
  }

  issues.sort((a, b) => svRank[b.level] - svRank[a.level]);
  return { infra, vms, phys, issues, entities, ups, v };
}
function dsKey(d, v) {
  const sc = dsScope(d, v);
  return sc.kind === "cluster" ? "cl:" + sc.name : sc.kind === "host" ? "esx:" + sc.name : "";
}

/* ---------- the left side ---------- */
function svSide(M, ctx) {
  const bars = bs => bs.length ? `<span class="sv-bars">${bs.map(([l, p, lv]) => `<span>${esc(l)}<span class="bar ${lv || ""}"><i style="width:${Math.max(2, Math.min(100, p)).toFixed(0)}%"></i></span>${Math.round(p)}%</span>`).join("")}</span>` : "";
  const infra = M.infra.map(u => `<button type="button" class="sv-unit ${u.level}${u.sub ? " sub" : ""}${svSel === u.key ? " on" : ""}" data-sv="${esc(u.key)}">
      <span class="sv-u-h"><span class="sdot ${u.level}"></span><b>${esc(u.name)}</b>${u.kind ? `<span class="sv-kind">${esc(u.kind)}</span>` : ""}<span class="sp"></span><span class="sv-note ${u.kind === "cluster" ? "" : u.level}">${esc(u.note || "")}</span></span>
      ${bars(u.bars || [])}</button>`).join("");
  // a VM: its OS and what needs doing, then its CPU and memory (while it's on). Its host is on its page
  const vmRow = it => {
    const bs = it.level === "off" ? [] : it.bars || [];
    const note = bs.length && it.note === "On" ? "" : it.note;      // the bars already say it's on
    return `<button type="button" class="sv-vm ${it.level}${svSel === it.key ? " on" : ""}" data-sv="${esc(it.key)}">
      <span class="sv-vm-h"><span class="sdot ${it.level}"></span>${it.os ? osIcon(it.os) : `<span class="os-ico none"></span>`}<b>${esc(it.name)}</b><span class="sp"></span><span class="sv-note ${it.level}">${esc(note || "")}</span></span>
      ${bars(bs)}</button>`;
  };
  const nOn = M.vms.filter(x => x.level !== "off").length;
  const c = svCounts(M), worst = c.bad ? "bad" : c.warn ? "warn" : "ok";
  const healthNote = c.bad ? `${c.bad} serious` : c.warn ? `${c.warn} to look at` : "All good";
  return `<aside class="sv-side">
    <button type="button" class="sv-unit sv-hd ${worst}${svSel === "" ? " on" : ""}" data-sv="">
      <span class="sv-u-h"><span class="sv-hd-ic">${svIcon("health", 16)}</span><b>Health Dashboard</b><span class="sp"></span><span class="sv-note ${worst === "ok" ? "" : worst}">${esc(healthNote)}</span></span></button>
    ${M.infra.length ? `<div class="sv-head"><span class="sv-lbl">Infrastructure</span><span class="sub">${M.infra.filter(u => u.kind !== "cluster").length}</span></div>${infra}` : ""}
    <div class="sv-head"><span class="sv-lbl">VMs</span><span class="sub">${M.vms.length}${M.vms.length ? ` · ${nOn} on` : ""}${ctx.q ? " · filtered" : ""}</span></div>
    <div class="sv-vms">${M.vms.map(vmRow).join("") || `<div class="sub" style="padding:8px 10px;font-size:12.5px">${ctx.q ? "No VMs match." : "No VMs yet."}</div>`}
      ${ctx.nHidden ? `<button type="button" class="ghost sm sv-hidden" data-vs-showhidden>${vsShowHidden ? "Don't show hidden" : `Show ${ctx.nHidden} hidden`}</button>` : ""}</div>
    ${M.phys.length ? `<div class="sv-head"><span class="sv-lbl">Physical Machines</span><span class="sub">${M.phys.length}</span></div><div class="sv-vms">${M.phys.map(vmRow).join("")}</div>` : ""}
  </aside>`;
}

/* ---------- Health: what you see with nothing picked ---------- */
function svRing(counts, size = 112) {
  const total = counts.ok + counts.warn + counts.bad + counts.off || 1;
  let off = 0;
  const seg = (n, color) => {
    if (!n) return "";
    const len = n / total * 100, gap = total > 1 && n < total ? 1.2 : 0;
    const s = `<circle cx="21" cy="21" r="15.915" fill="none" stroke="${color}" stroke-width="5" stroke-dasharray="${Math.max(.5, len - gap).toFixed(2)} ${(100 - len + gap).toFixed(2)}" stroke-dashoffset="${(-off).toFixed(2)}"/>`;
    off += len; return s;
  };
  return `<svg viewBox="0 0 42 42" width="${size}" height="${size}" aria-hidden="true" style="transform:rotate(-90deg)">
    <circle cx="21" cy="21" r="15.915" fill="none" stroke="#252c37" stroke-width="5"/>
    ${seg(counts.ok, "var(--ok)")}${seg(counts.warn, "var(--warn)")}${seg(counts.bad, "var(--bad)")}${seg(counts.off, "#5d6676")}</svg>`;
}
function svMiniRing(p, color) {
  return `<span class="sv-mring"><svg viewBox="0 0 42 42" width="52" height="52" aria-hidden="true" style="transform:rotate(-90deg)"><circle cx="21" cy="21" r="15.915" fill="none" stroke="#252c37" stroke-width="5"/>
    <circle cx="21" cy="21" r="15.915" fill="none" stroke="${color}" stroke-width="5" stroke-linecap="round" stroke-dasharray="${Math.max(1, Math.min(100, p)).toFixed(1)} 100"/></svg><b>${Math.round(p)}%</b></span>`;
}
function svCounts(M) {   // health only: what's off or paused (powered-off VMs, hosts in maintenance) isn't counted
  const c = { ok: 0, warn: 0, bad: 0, off: 0 };
  M.entities.forEach(e => { if (e.level !== "off") c[e.level in c ? e.level : "ok"]++; });
  return c;
}
function svPowerCard(M) {
  const u = M.ups;
  if (!u?.configured) return `<a class="sv-cat power dim" id="sv-power" href="#settings/integrations"><span class="sv-cat-h"><span class="sv-ic">${svIcon("power")}</span><span class="sv-lbl">Power</span></span><b class="sv-big" style="font-size:16px">No UPS yet</b><span class="sub">Add one in Settings → Integrations</span></a>`;
  const pts = (u.history || []).filter(p => p[0] >= Date.now() / 1000 - 86400);
  let line = "";
  if (pts.length > 1) {
    const ws = pts.map(p => p[1]), hi = Math.max(...ws), lo = Math.min(...ws), top = hi + Math.max(5, (hi - lo) * .3), bot = Math.max(0, lo - Math.max(5, (hi - lo) * .5));
    const X = t => ((t - (Date.now() / 1000 - 86400)) / 86400 * 120).toFixed(1), Y = w => (24 - (w - bot) / (top - bot || 1) * 22).toFixed(1);
    const d = pts.map((p, i) => `${i ? "L" : "M"}${X(p[0])},${Y(p[1])}`).join("");
    line = `<svg viewBox="0 0 120 26" width="100%" height="26" preserveAspectRatio="none" aria-hidden="true"><path class="sv-area" d="${d}L${X(pts[pts.length - 1][0])},26L${X(pts[0][0])},26Z"/><path class="sv-line" d="${d}" vector-effect="non-scaling-stroke"/></svg>`;
  }
  const onB = u.status === "battery";
  if (u.ok === false) return `<button type="button" class="sv-cat power lost" id="sv-power" data-sv="ups" title="${esc(u.error || "")}"><span class="sv-cat-h"><span class="sv-ic">${svIcon("power")}</span><span class="sv-lbl">Power</span></span>
    <b class="sv-big warn-t">Offline</b>${line}
    <span class="sub sv-clip">Can't reach it${pts.length ? " · last reading " + ago(pts[pts.length - 1][0]) : ""}</span></button>`;
  return `<button type="button" class="sv-cat power" id="sv-power" data-sv="ups"><span class="sv-cat-h"><span class="sv-ic">${svIcon("power")}</span><span class="sv-lbl">Power</span></span>
    <b class="sv-big">${u.ok ? (u.watts != null ? Math.round(u.watts) : "—") : "—"}<small> W</small></b>${line}
    <span class="sub">${u.ok ? `${onB ? '<span class="warn-t">On battery</span>' : "On mains"} · ${u.charge != null ? Math.round(u.charge) + "%" : ""} · ${UPS.fmtRun(u.runtime)}` : "Reading…"}</span></button>`;
}
function svHealth(M, ctx) {
  const c = svCounts(M), total = c.ok + c.warn + c.bad + c.off;
  const verdict = c.bad ? "Something needs you" : c.warn ? (c.warn > c.ok ? "A few things to look at" : "Mostly fine") : "All healthy";
  const legend = [["ok", c.ok, "healthy"], ["warn", c.warn, "to look at"], ["bad", c.bad, "serious"], ["off", c.off, "off or paused"]]
    .filter(x => x[1]).map(([k, n, t]) => `<span><i class="sw ${k}"></i>${n} ${t}</span>`).join("");
  // compute: vSphere hosts, else the VMs themselves
  const v = M.v, pveUp = PVE.nodesUp();
  const live = [...(v?.ok ? v.hosts.filter(x => x.connection === "connected" && !x.maintenance) : []), ...pveUp];
  const avg = k => live.length ? live.reduce((a, x) => a + (x[k] || 0), 0) / live.length : null;
  const firstCl = v?.ok && (v.clusters || []).find(c => c.hosts.length);
  const nHosts = (v?.ok ? v.hosts.length : 0) + PVE.servers().filter(s => s.ok && !s.duplicate).reduce((a, s) => a + (s.nodes || []).length, 0);
  const compute = live.length ? `<button type="button" class="sv-cat compute" data-sv="${firstCl ? esc("cl:" + firstCl.name) : live[0].key ? esc(live[0].key.replace(/:n:[^:]+$/, "")) : esc("esx:" + live[0].name)}"><span class="sv-cat-h"><span class="sv-ic">${svIcon("host")}</span><span class="sv-lbl">Compute</span></span>
      <span class="sv-rings">${svMiniRing(avg("cpu_pct") || 0, "#60a5fa")}${svMiniRing(avg("mem_pct") || 0, "#a78bfa")}</span>
      <span class="sub"><span style="color:#60a5fa">●</span> CPU <span style="color:#a78bfa">●</span> Memory · ${plural(nHosts, "host")}</span></button>`
    : `<div class="sv-cat compute dim"><span class="sv-cat-h"><span class="sv-ic">${svIcon("host")}</span><span class="sv-lbl">Compute</span></span><b class="sv-big" style="font-size:16px">No hosts</b><span class="sub">Link vCenter or Proxmox in Settings → Integrations</span></div>`;
  // storage: TrueNAS pools, then shared datastores, fullest first
  const stor = [];
  TN.summary().forEach(t => t.pools.forEach(p => stor.push({ name: p.name, pct: p.pct, lv: p.healthy ? p.lv : "bad", key: "tn:" + t.id })));
  if (v?.ok) v.datastores.filter(d => d.accessible && d.hosts.length > 1).forEach(d => stor.push({ name: d.name, pct: d.pct ?? 0, lv: level(d.pct ?? 0, 80, 90), key: dsKey(d, v) }));
  PVE.storage().forEach(x => stor.push({ name: x.name, pct: x.pct, lv: x.lv === "ok" ? "" : x.lv, key: x.key }));
  const storTop = stor.sort((a, b) => svRank[b.lv] - svRank[a.lv] || b.pct - a.pct).slice(0, 4);
  const storage = storTop.length ? `<button type="button" class="sv-cat storage" data-sv="${esc(storTop[0].key)}"><span class="sv-cat-h"><span class="sv-ic">${svIcon("storage")}</span><span class="sv-lbl">Storage</span></span>
      <span class="sv-pools">${storTop.map(p => `<span class="${p.lv === "bad" ? "bad-t" : ""}">${esc(p.name)}</span><span class="sv-pbar ${p.lv}"><i style="width:${Math.max(2, Math.min(100, p.pct)).toFixed(0)}%"></i></span><span class="${p.lv === "bad" ? "bad-t" : "sub"}">${Math.round(p.pct)}%</span>`).join("")}</span></button>`
    : `<div class="sv-cat storage dim"><span class="sv-cat-h"><span class="sv-ic">${svIcon("storage")}</span><span class="sv-lbl">Storage</span></span><b class="sv-big" style="font-size:16px">No storage yet</b><span class="sub">Add TrueNAS, vCenter or Proxmox</span></div>`;
  const vmN = M.vms.length + M.phys.length, vmOn = [...M.vms, ...M.phys].filter(x => x.level !== "off").length;
  const vc = k => [...M.vms, ...M.phys].filter(x => x.level === k).length;
  const vmsCard = `<div class="sv-cat vms"><span class="sv-cat-h"><span class="sv-ic">${svIcon("vm")}</span><span class="sv-lbl">VMs</span></span>
      <b class="sv-big">${vmOn}<small> of ${vmN} on</small></b>
      <span class="sv-split">${[["ok", vc("ok")], ["warn", vc("warn")], ["bad", vc("bad")], ["off", vc("off")]].filter(x => x[1]).map(([k, n]) => `<i class="${k}" style="flex:${n}"></i>`).join("")}</span>
      <span class="sub">${[vc("ok") ? `${vc("ok")} fine` : "", vc("warn") + vc("bad") ? `${vc("warn") + vc("bad")} to look at` : "", vc("off") ? `${vc("off")} off` : ""].filter(Boolean).join(" · ")}</span></div>`;
  // backups: Veeam's jobs, each with its last runs
  const vb = VEEAM.summary(), vjobs = vb.flatMap(b => b.jobs);
  const runDots = j => j.runs.slice(-7).map(r => `<i class="vb-run ${r.result}"></i>`).join("");
  const backups = vb.length ? `<button type="button" class="sv-cat backups" data-sv="${esc(vb[0].key)}"><span class="sv-cat-h"><span class="sv-ic">${svIcon("backup")}</span><span class="sv-lbl">Backups</span></span>
      <b class="sv-big">${vb.reduce((a, b) => a + b.okJobs, 0)}<small> of ${plural(vjobs.length, "job")} OK</small></b>
      <span class="sv-vbjobs">${vjobs.slice(0, 3).map(j => `<span class="sv-clip">${esc(j.name)}</span><span class="vb-runs sm">${runDots(j)}</span>`).join("")}</span>
      <span class="sub sv-clip">${vb.some(b => b.running) ? "A backup is running" : vb.some(b => b.lastBackup) ? `Last backup ${ago(Math.max(...vb.map(b => b.lastBackup)))}` : "No backups yet"}</span></button>`
    : `<div class="sv-cat backups dim"><span class="sv-cat-h"><span class="sv-ic">${svIcon("backup")}</span><span class="sv-lbl">Backups</span></span><b class="sv-big" style="font-size:16px">No Veeam yet</b><span class="sub">Connect OS on your Veeam server</span></div>`;
  const nUpd = (data?.hosts || []).filter(h => h.ok && h.total).length;
  const issues = M.issues.map(i => `<button type="button" class="sv-issue ${i.level}" ${i.key ? `data-sv="${esc(i.key)}"` : "disabled"}>
      <span class="sv-ic ${i.cat}">${svIcon(i.cat)}</span>
      <span class="sv-i-t"><b>${esc(i.what)}</b><span>${esc(i.text || "")}</span></span>
      <span class="sub sv-i-w">${esc(i.where || "")}</span><span class="sv-pill ${i.level}">${i.level === "bad" ? "Serious" : "Look at"}</span><span class="sv-chev">›</span></button>`).join("");
  const fine = M.entities.filter(e => e.level === "ok" || e.level === "off");
  return `<div class="sv-health">
    <div class="sv-hero">
      <div class="sv-ringbox"><span class="sv-ring">${svRing(c)}<span><b>${c.ok}<small>/${total}</small></b><span>HEALTHY</span></span></span>
        <span class="sv-legend"><b>${verdict}</b>${legend}</span></div>
      ${svPowerCard(M)}${compute}${storage}${vmsCard}${backups}
    </div>
    <div class="sv-box sv-attn">
      <div class="sv-attn-h"><span class="sv-ic attn">${svIcon("vm", 14).replace(SV_ICON.vm, '<path d="M12 8v5M12 17h.01"/>')}</span><b>Needs Attention</b>
        ${M.issues.length ? `<span class="sv-count">${M.issues.length}</span>` : ""}<span class="sp"></span>
        ${nUpd ? `<button type="button" class="sv-go" data-m-proxy="update-all"${apiOk ? "" : " disabled"}>Update all ${plural(nUpd, "VM")}</button>` : ""}</div>
      ${issues || `<div class="sv-allgood">${svIcon("backup", 16).replace(SV_ICON.backup, '<path d="M5 12l5 5 9-10"/>')} Nothing needs attention.</div>`}
    </div>
    ${fine.length ? `<div class="sv-fine"><span class="sv-ok">${svIcon("vm", 14).replace(SV_ICON.vm, '<path d="M5 12l5 5 9-10"/>')} All good</span>
      ${fine.map(e => `<button type="button" class="sv-chip ${e.level}" data-sv="${esc(e.key)}"><span class="sdot ${e.level}"></span>${esc(e.name)}${e.level === "off" ? ` · ${esc((e.note || "off").toLowerCase())}` : ""}</button>`).join("")}</div>` : ""}
  </div>`;
}

/* ---------- the right side: one item ---------- */
function svHeader(title, meta, dot, extra = "") {
  return `<div class="sv-vhead">
    <span class="sdot ${dot}"></span><span class="sv-vt"><b>${esc(title)}</b>${meta ? `<span>${esc(meta)}</span>` : ""}</span><span class="sp"></span>${extra}</div>`;
}
function svView(key, M, ctx, page = false) {
  const now = ctx.now, v = M.v;
  if (key === "ups") {
    const u = M.ups;
    if (!u?.configured) return null;
    return `${svHeader(u.label || u.model || "UPS", [u.model && u.label ? u.model : "", `read every ${u.every || 15} seconds`].filter(Boolean).join(" · "), M.infra.find(x => x.key === "ups")?.level || "", RACK.link("ups"))}
      <div class="sv-body" id="sv-ups-detail">${UPS.detail()}</div>`;
  }
  if (key.startsWith("tn:")) {
    const html = TN.view(key.slice(3), RACK.link(key));
    return html == null ? null : `<div class="sv-body sv-vmcard">${html}</div>`;
  }
  if (key.startsWith("bmc:")) return BMC.view(key.slice(4));
  if (key.startsWith("pve:")) {
    const host = PVE.hostFor(key);                     // a guest the dashboard connects to: its own card
    if (!host) return PVE.view(key);
    key = host;
  }
  if (key.startsWith("veeam:")) {
    const html = VEEAM.view(key.slice(6));
    return html == null ? null : `${page ? "" : svHeader(VEEAM.nameOf(key.slice(6)), "Veeam Backup & Replication", M.infra.find(x => x.key === key)?.level || "")}<div class="sv-body">${html}</div>`;
  }
  if (key.startsWith("cl:") && v?.ok) {
    const c = (v.clusters || []).find(c => "cl:" + c.name === key);
    if (!c) return null;
    const hs = v.hosts.filter(x => c.hosts.includes(x.name));
    const ds = v.datastores.filter(d => { const sc = dsScope(d, v); return sc.kind === "cluster" && sc.name === c.name; });
    const vmsIn = [...M.vms].filter(x => hs.some(h => shortName(h.name) === x.where));
    return `<div class="sv-body sv-vmcard">${clusterCard(c, hs, ds, vmsIn, v, M.infra.find(x => x.key === key)?.level || "",
      `<button class="ghost sm" data-vs-recheck${apiOk ? "" : " disabled"}>${fic("re")}Recheck</button>`)}</div>`;
  }
  if (key.startsWith("esx:") && v?.ok) {
    const x = v.hosts.find(x => "esx:" + x.name === key);
    if (!x) return null;
    const on = [...M.vms, ...M.phys].filter(it => it.where === shortName(x.name));
    return `<div class="sv-body sv-vmcard">${hostCard(x, v, on, page, `${RACK.link(key)}<button class="ghost sm" data-vs-recheck${apiOk ? "" : " disabled"}>${fic("re")}Recheck</button>`)}</div>`;
  }
  // a VM
  const h = (data?.hosts || []).find(h => h.host === key);
  const m = key.startsWith("vc:") ? (v?.vms || []).find(m => "vc:" + m.id === key) : null;
  if (!h && !m) return null;
  return `<div class="sv-body sv-vmcard">${h ? card(h, "", now) : vcCard(m, (v?.hidden || []).includes(m.id))}</div>`;
}

/* ---------- putting it together ---------- */
let svDeep = "";
function svRender(ctx) {
  // an alert's link (#servers/<item>) opens that item
  const hk = location.hash.match(/^#servers\/(.+)$/);
  if (hk) {
    svDeep = decodeURIComponent(hk[1]);
    history.replaceState(null, "", "#servers");
    if (!App.isPhone()) { svSel = svDeep; svDeep = ""; try { localStorage.setItem("homelabmgr-sv-sel", svSel); } catch {} }
    else setTimeout(() => { const el = document.querySelector(`[data-m-open="${CSS.escape(svDeep)}"]`); svDeep = ""; el?.click(); }, 0);
  }
  const M = svModel(ctx);
  svLast = { M, ctx };
  if (App.isPhone()) return svPhone(M, ctx);
  let view = svSel ? svView(svSel, M, ctx) : null;
  if (svSel && view == null) { svSel = ""; view = null; }
  return `<div class="sv">${svSide(M, ctx)}<section class="sv-view">${ctx.pendingCards ? `<div class="grid rows sv-pending">${ctx.pendingCards}</div>` : ""}${view || svHealth(M, ctx)}</section></div>`;
}
let svLast = null;

/* a phone: Health on top, then the lists; each row opens its own page */
function svPhone(M, ctx) {
  const c = svCounts(M), top = M.issues.slice(0, svAllIssues ? 99 : 3);
  const nUpd = (data?.hosts || []).filter(h => h.ok && h.total).length;
  const row = (key, level, title, sub, right = "", indent = false) => `<div class="m-row sv-mrow${indent ? " sub" : ""}" data-m-open="${esc(key)}" role="button" tabindex="0">
      <span class="m-dot ${level === "off" ? "off" : level === "ok" ? "" : level}"></span><span class="m-row-t"><b>${title}</b>${sub ? `<span>${sub}</span>` : ""}</span>${right}${CHEV_R}</div>`;
  const u = M.ups;
  const health = `<section class="sv-mhealth ${c.bad ? "bad" : c.warn ? "warn" : "ok"}">
      <div class="sv-mh-top"><span class="sv-ring sm">${svRing(c, 64)}<span><b>${c.ok}<small>/${c.ok + c.warn + c.bad + c.off}</small></b></span></span>
        <span class="sv-mh-n"><b>${M.issues.length ? plural(M.issues.length, "thing") + " to look at" : "All healthy"}</b>
          <span class="sub">${[M.vms.length ? `${M.vms.filter(x => x.level !== "off").length} of ${plural(M.vms.length, "VM")} on` : "", u?.ok ? `${UPS.fmtW(u.watts)} · ${u.charge != null ? Math.round(u.charge) + "%" : ""}` : ""].filter(Boolean).join(" · ")}</span></span></div>
      ${top.length ? `<div class="m-list">${top.map(i => row(i.key || "", i.level, esc(i.what), esc([i.text, i.where].filter(Boolean).join(" · ")))).join("")}
        ${M.issues.length > 3 ? `<button type="button" class="sv-more" data-sv-more>${svAllIssues ? "Show fewer" : `Show all ${M.issues.length}`}</button>` : ""}</div>` : ""}
      ${nUpd ? `<button type="button" class="primary sv-mgo" data-m-proxy="update-all"${apiOk ? "" : " disabled"}>Update all ${plural(nUpd, "VM")}</button>` : ""}
    </section>`;
  const bars = bs => bs.length ? `<span class="sv-bars">${bs.map(([l, p, lv]) => `<span>${esc(l)}<span class="bar ${lv || ""}"><i style="width:${Math.max(2, Math.min(100, p)).toFixed(0)}%"></i></span></span>`).join("")}</span>` : "";
  const infra = M.infra.map(i => row(i.key, i.level, `${esc(i.name)}${i.kind ? ` <span class="sv-kind">${esc(i.kind)}</span>` : ""}`,
    i.bars?.length && !i.note ? bars(i.bars) : `<span class="sv-note ${i.kind === "cluster" ? "" : i.level}">${esc(i.note || "")}</span>`, "", i.sub)).join("");
  // a VM, as on the desktop list: its OS, then its CPU and memory while it's on (its host is on its page)
  const vmRow = it => {
    const bs = it.level === "off" ? [] : it.bars || [];
    const note = bs.length && it.note === "On" ? "" : it.note;
    return row(it.key, it.level, `${it.os ? osIcon(it.os) : ""}${esc(it.name)}`, bars(bs), note ? `<span class="sv-note ${it.level}">${esc(note)}</span>` : "");
  };
  return `<div class="sv-m">${ctx.pendingCards ? `<div class="grid rows">${ctx.pendingCards}</div>` : ""}${health}
    ${M.infra.length ? `<div class="sv-head"><span class="sv-lbl">Infrastructure</span></div><div class="m-list">${infra}</div>` : ""}
    <div class="sv-head"><span class="sv-lbl">VMs</span><span class="sub">${M.vms.length}</span></div>
    <div class="m-list">${M.vms.map(vmRow).join("") || `<div class="sub" style="padding:12px">${ctx.q ? "No VMs match." : "No VMs yet."}</div>`}</div>
    ${M.phys.length ? `<div class="sv-head"><span class="sv-lbl">Physical Machines</span></div><div class="m-list">${M.phys.map(vmRow).join("")}</div>` : ""}
  </div>`;
}
let svAllIssues = false;

/* a phone page for an item from the lists (VM pages are drawn by vms.js) */
function svPhonePage(key) {
  if (!svLast || !(key === "ups" || /^(cl|esx|tn|bmc|veeam):/.test(key) || (/^pve:/.test(key) && !PVE.hostFor(key)))) return undefined;
  const html = svView(key, svLast.M, svLast.ctx, true);
  if (html == null) return null;
  const it = svLast.M.infra.find(x => x.key === key);
  $("mob-title").textContent = it ? it.name : "Servers";
  return `<button type="button" class="m-back" data-m-back>‹ Servers</button><div class="sv-page">${html}</div>`;
}

/* clicks: pick an item; host tiles in a cluster open that host */
function svClick(t) {
  const more = t.closest("[data-sv-more]");
  if (more) { svAllIssues = !svAllIssues; render(); return true; }
  if (App.isPhone()) return false;
  const s = t.closest("[data-sv]");
  if (s && !s.disabled) { svSelect(s.dataset.sv); return true; }
  const tile = t.closest(".sv-view [data-vs-host]");
  if (tile && !t.closest(".nics, button, a, summary")) { svSelect("esx:" + tile.dataset.vsHost); return true; }
  return false;
}

/* the UPS is read every few seconds: refresh just its pieces */
function svUpsChanged() {
  if (!svLast || App.current().tab?.id !== "servers") return;
  const box = $("sv-ups-detail");
  if (box) box.innerHTML = UPS.detail();
  const card = $("sv-power");
  if (card) { svLast.M.ups = UPS.get(); card.outerHTML = svPowerCard(svLast.M); }
}
