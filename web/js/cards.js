/* The server cards' shared parts: card templates (vCenter's and Proxmox's pages are both drawn with these),
   the big numbers and 24-hour graphs, and the history behind them. Loaded before vcenter.js and vms.js. */

/* ---------- shared card templates: vCenter (here) and Proxmox (pve.js) only turn their data into these shapes,
   so a layout change is made once, for both ---------- */
/* storage in a common shape: {name, type, ok, bad (what to say when it isn't ok), pct, free, cap, lv, title?, others?} */
/* a cluster's shared storage: one full-width line each under the hosts, spanning them */
function sharedLine(d) {
  if (!d.ok) return `<div class="sds"><span class="sds-name">${esc(d.name)}</span><span class="sds-type">${esc(d.type)}</span>
      <span class="bad-t" style="grid-column: span 3">${esc(d.bad)}</span></div>`;
  const pct = d.pct ?? 0, lv = d.lv || level(pct, 80, 90);
  return `<div class="sds" title="${esc(d.title || `${d.name} · ${d.type}`)}">
    <span class="sds-name">${esc(d.name)}</span><span class="sds-type">${esc(d.type)}${d.others || ""}</span>
    <div class="bar ${lv}"><i style="width:${Math.min(100, Math.max(1, pct)).toFixed(1)}%"></i></div>
    <span class="sds-free">${bytes(d.free)} free of ${bytes(d.cap)}</span>
    <span class="sds-pct ${lv === "bad" ? "bad-t" : lv === "warn" ? "warn-t" : ""}">${pct.toFixed(0)}%</span></div>`;
}
function tileStore(d) {   // a host's own storage in its tile: name and space above the bar
  if (!d.ok) return `<div class="tds"><div class="tds-top"><span>${esc(d.name)}</span><span class="bad-t">${esc(d.bad)}</span></div></div>`;
  const pct = d.pct ?? 0;
  return `<div class="tds" title="${esc(d.name)} · ${esc(d.type)} · ${pct.toFixed(0)}% used">
    <div class="tds-top"><span>${esc(d.name)}</span><span>${bytes(d.free)} free of ${bytes(d.cap)}</span></div>
    <div class="bar ${d.lv || level(pct, 80, 90)}"><i style="width:${Math.min(100, Math.max(1, pct)).toFixed(1)}%"></i></div></div>`;
}
/* a host's own storage on its page: a tile each */
function storeTiles(list, none) {
  return list.length ? `<div class="vc2-disks">${list.map(d => d.ok
    ? diskTile(d.name, d.pct ?? 0, `${bytes(d.free)} free of ${bytes(d.cap)}`, d.lv || level(d.pct ?? 0, 80, 90), d.type)
    : `<div class="dk bad"><div class="dk-top"><b>${esc(d.name)}</b><span class="dk-pct">${esc(d.bad)}</span></div></div>`).join("")}</div>` : `<span class="sub">${none}</span>`;
}
/* a host's facts: {uptime, ip, ntp, dns, ssh, extra: [[label, value]...]}, values already HTML */
function hostFactsT(f) {
  return `<dl class="ht-facts">
    <dt>Uptime</dt><dd>${f.uptime}</dd>
    <dt>Mgmt IP</dt><dd class="mono">${f.ip}</dd>
    <dt>NTP</dt><dd class="wrap">${f.ntp}</dd>
    <dt>DNS</dt><dd class="wrap">${f.dns}</dd>
    <dt>SSH</dt><dd>${f.ssh}</dd>${(f.extra || []).map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}
  </dl>`;
}
/* network cards: rows {name, down, speed, use, spark, value, title}, in a list headed "Network Cards n of m up" */
function nicList(rows) {
  if (!rows.length) return "";
  return `<div class="nics"><div class="nics-h">Network Cards <span class="sub">${rows.filter(r => !r.down).length} of ${rows.length} up</span></div><div class="nic-list">${rows.map(r => `<div class="nic${r.down ? " down" : ""}" title="${esc(r.title)}">
      <span class="nic-n"><span class="sdot ${r.down ? "gray" : "green"}"></span><b>${esc(r.name)}</b><span class="nic-sp">${esc(r.speed)}</span></span>
      <span class="nic-use">${esc(r.use)}</span>
      ${r.spark || "<span></span>"}
      <span class="nic-v${r.hot ? " warn-t" : ""}">${r.value || ""}</span>
    </div>`).join("")}</div></div>`;
}
const nicSection = rows => rows.length ? `<div class="section"><div class="section-head">${secTitle("net", `Network Cards <span class="sub">${rows.filter(r => !r.down).length} of ${rows.length} up</span>`)}</div>${nicList(rows)}</div>` : "";
/* a host in its cluster's card: o = {lvl, attrs, name, nameTitle, dot, count, badge, cpu, mem, memTotal, stores, facts,
   series, src, nics, lines: [text, title?], issues} */
function hostTileT(o) {
  return `<div class="htile ${o.lvl}" ${o.attrs} role="button" tabindex="0" title="Open ${esc(o.name)}">
    <div class="ht-head"><span style="display:flex;align-items:center;gap:7px;min-width:0"><span class="sdot ${esc(o.dot)}"></span><b title="${esc(o.nameTitle || o.name)}">${esc(o.name)}</b>
      <span class="sub" style="font-size:12px">${o.count}</span></span>${o.badge}</div>
    <div class="ht-cols">
      <div class="ht-col">
        ${o.cpu != null ? meter("CPU", o.cpu, `${o.cpu.toFixed(0)}%`, level(o.cpu, 80, 95)) : ""}
        ${o.mem != null ? meter("Memory", o.mem, `${o.mem.toFixed(0)}% of ${bytes(o.memTotal)}`, level(o.mem, 85, 95)) : ""}
        ${o.stores.length ? `<div class="ht-ds">${o.stores.map(tileStore).join("")}</div>` : ""}
      </div>
      <div class="ht-col">
        ${o.facts}
      </div>
    </div>
    <div class="sub" style="font-size:11px;display:flex;justify-content:space-between"><span>Last 24 hours</span><span>${o.src}</span></div>
    ${histRow(o.series, true)}
    ${nicList(o.nics || [])}
    ${o.lines.map(([t, title]) => `<div class="ht-cpu" title="${esc(title ?? t)}">${esc(t)}</div>`).join("\n    ")}
    ${o.issues.length ? `<div class="ht-issues">${o.issues.join("")}</div>` : ""}
  </div>`;
}
const cardCls = lvl => lvl === "bad" ? "down" : lvl === "warn" ? "attention" : "";
/* a host's own page: o = {lvl, icon, title (HTML), sub, badges, right, note, nums, series, src, top (instead of
   the numbers and chart), storeLabel, stores, storeNone, facts, hw, sections} */
function hostPage(o) {
  return `<article class="card vc2 ${cardCls(o.lvl)}">
    ${vc2Head(o.icon, o.title, o.sub, o.badges, o.right)}
    ${o.note || ""}${o.top ?? `<div class="vc2-top">${bigNums(o.nums)}${timeline(o.series, o.src)}</div>`}
    <div class="vc2-split">
      <div><div class="vc2-lbl">${o.storeLabel}</div>${storeTiles(o.stores, o.storeNone)}</div>
      <div><div class="vc2-lbl">Settings</div>${kvGrid(o.facts)}${o.hw ? `<div class="vc2-hw">${esc(o.hw)}</div>` : ""}</div>
    </div>
    ${o.sections}
  </article>`;
}
/* a cluster's page: o = {lvl, title, sub, badges, right, note, nums, series, src, tilesLabel, tiles, shared} */
function clusterPage(o) {
  return `<article class="card vc2 ${cardCls(o.lvl)}">
    ${vc2Head(CLUSTER_IC, o.title, o.sub, o.badges, o.right)}
    ${o.note || ""}<div class="vc2-top">${bigNums(o.nums)}${timeline(o.series, o.src)}</div>
    <div class="section"><div class="section-head">${secTitle("srv", `${o.tilesLabel} <span class="sub">${o.tiles.length}</span>`)}</div><div class="sv-hosts">${o.tiles.join("")}</div></div>
    ${o.shared.length ? `<div class="section"><div class="section-head">${secTitle("disk", "Shared Storage")}</div><div class="cl-shared">${o.shared.map(sharedLine).join("")}</div></div>` : ""}
  </article>`;
}
/* a VM's page: o = {cls, dot, dotTitle, name (HTML), sub, badges, buttons, strip, nums (null when off), series, src,
   note, facts, after, foot} */
function vmPage(o) {
  return `<article class="card vc2 vconly ${o.cls}">
    <div class="card-head"><div style="min-width:0">
      <div class="host"><span class="sdot ${esc(o.dot)}" title="${esc(o.dotTitle)}" style="margin-right:7px"></span>${o.name}</div>
      <div class="ch-sub">${esc(o.sub)}</div></div>
      <div class="ch-right"><div class="badges">${o.badges}</div>
        ${o.buttons}</div>
    </div>${o.strip || ""}${o.note || ""}<div class="vc2-top">${o.nums ? bigNums(o.nums) : ""}${timeline(o.series, o.src)}</div>
    <div class="vc-body vc2-split"><div><div class="vc2-lbl">Settings</div>${kvGrid(o.facts)}</div></div>${o.after || ""}${o.foot || ""}</article>`;
}


/* ---------- 24-hour history ---------- */
let hist = null, histTimer = null;
const chartData = new Map(); let chartSeq = 0;
async function loadHistory() {
  if (document.hidden && hist) return;
  try { hist = await api("/api/history"); render(); App.changed("history"); } catch {}
}
const vcSeries = id => hist?.vc?.[id] || null;
const osSeries = host => hist?.os?.[host] || null;
/* which source each graph uses: vCenter for CPU/network when the machine is on vSphere,
   the OS for memory when the dashboard is connected to it */
const SRC_ESXI = "as seen by ESXi", SRC_OS = "as seen by the OS";
function histFor(h) {
  const m = vsMap.get(h.host), vc = m ? vcSeries(m.id) : null, os = osSeries(h.host);
  const mem = os?.mem?.length || !vc?.mem?.length ? { pts: os?.mem || [], src: SRC_OS } : { pts: vc.mem, src: SRC_ESXI };
  return m ? { cpu: { pts: vc?.cpu || [], src: SRC_ESXI }, mem, net: { pts: vc?.net || [], src: SRC_ESXI } }
           : { cpu: { pts: os?.cpu || [], src: SRC_OS }, mem, net: { pts: os?.net || [], src: SRC_OS } };
}
function histForVm(m) {
  const vc = vcSeries(m.id);
  return { cpu: { pts: vc?.cpu || [], src: SRC_ESXI }, mem: { pts: vc?.mem || [], src: SRC_ESXI }, net: { pts: vc?.net || [], src: SRC_ESXI } };
}
const fmtNet = v => v >= 1000 ? (v / 1000).toFixed(v >= 10000 ? 0 : 1) + " Gbit/s" : v >= 10 ? v.toFixed(0) + " Mbit/s" : v >= 1 ? v.toFixed(1) + " Mbit/s" : (v * 1000).toFixed(0) + " kbit/s";
const fmtPct = v => v.toFixed(v < 10 ? 1 : 0) + "%";
function chart(label, series, kind, tight) {
  const pts = series.pts || [], since = hist?.since || (Date.now() / 1000 - 86400), span = 86400;
  const fmt = kind === "net" ? fmtNet : fmtPct;
  const [warnAt, badAt] = kind === "cpu" ? [80, 95] : kind === "mem" ? [85, 95] : [Infinity, Infinity];
  if (!pts.length) return `<div class="chart"><div class="chart-head"><span>${esc(label)} <span class="sub">${hist ? "· no data yet" : "· loading…"}</span></span>${series.src && !tight ? `<span class="src">${esc(series.src)}</span>` : ""}</div>
    <svg viewBox="0 0 1000 100" preserveAspectRatio="none"></svg></div>`;
  const vals = pts.map(p => p[1]), last = vals[vals.length - 1], peak = Math.max(...vals);
  const max = kind === "net" ? Math.max(peak * 1.15, 0.01) : 100;
  const X = ts => ((ts - since) / span * 1000).toFixed(1), Y = v => (100 - Math.min(v, max) / max * 98).toFixed(1);
  // break the line where samples are missing (more than 2 steps apart)
  const segs = []; let cur = [];
  pts.forEach((p, i) => { if (i && p[0] - pts[i - 1][0] > 2 * (hist?.step || 300)) { segs.push(cur); cur = []; } cur.push(p); });
  segs.push(cur);
  const line = segs.map(sg => "M" + sg.map(p => `${X(p[0])},${Y(p[1])}`).join("L")).join("");
  const area = segs.filter(sg => sg.length > 1).map(sg => `M${X(sg[0][0])},100L` + sg.map(p => `${X(p[0])},${Y(p[1])}`).join("L") + `L${X(sg[sg.length - 1][0])},100Z`).join("");
  const th = kind === "net" ? "" : `<line class="th" x1="0" x2="1000" y1="${Y(warnAt)}" y2="${Y(warnAt)}"/>`;
  const lvl = last >= badAt ? "bad" : last >= warnAt ? "warn" : "";
  const id = "c" + (++chartSeq);
  chartData.set(id, { pts, since, span, fmt });
  return `<div class="chart ${lvl}" data-chart="${id}">
    <div class="chart-head"><span>${esc(label)} <b>${fmt(last)}</b>${tight ? "" : ` · peak ${fmt(peak)}`}</span>${series.src && !tight ? `<span class="src">${esc(series.src)}</span>` : ""}</div>
    <svg viewBox="0 0 1000 100" preserveAspectRatio="none" aria-label="${esc(label)}, last 24 hours">${th}<path class="ar" d="${area}"/><path class="ln" d="${line}"/></svg>
    ${tight ? "" : `<div class="chart-axis"><span>24h ago</span><span>12h</span><span>now</span></div>`}
    <div class="cursor"></div><div class="tip"></div></div>`;
}
function histRow(sr, tight) {
  return `<div class="hist-row${tight ? " tight" : ""}">${chart("CPU", sr.cpu, "cpu", tight)}${chart("Memory", sr.mem, "mem", tight)}${chart("Network", sr.net, "net", tight)}</div>`;
}
/* ---------- the server cards' top: big numbers in each metric's colour, then one 24-hour chart of all three
   (CPU and memory on a 0-100% scale, network on its own scale). The numbers' colours are the chart's key. */
const MC = { cpu: "#2dd4bf", mem: "#a78bfa", net: "#58a6ff", disk: "#f0b45b" };
const lastOf = s => s?.pts?.length ? s.pts[s.pts.length - 1][1] : null;
function bigNums(items) {      // [{k: "cpu"|"mem"|"net", v: "25%", sub: "2 cores", lv: ""|"warn"|"bad"}]
  return `<div class="vc2-nums">${items.filter(Boolean).map(i => `<div class="vc2-num ${i.k}${i.lv ? " " + i.lv : ""}"><b>${esc(i.v)}</b><span>${esc(i.sub)}</span></div>`).join("")}</div>`;
}
function timeline(sr, src) {
  const since = hist?.since || (Date.now() / 1000 - 86400), span = 86400;
  const ser = ["disk", "net", "mem", "cpu"].map(k => ({ k, pts: sr[k]?.pts || [] })).filter(x => x.pts.length);
  if (!ser.length) return `<div class="vc2-tl empty"><span class="sub">${hist ? "No readings from the last 24 hours yet" : "Loading the last 24 hours…"}</span></div>`;
  const netPts = sr.net?.pts || [], netMax = Math.max(0.01, ...netPts.map(p => p[1])) * 1.15;
  const diskPts = sr.disk?.pts || [], diskMax = Math.max(1, ...diskPts.map(p => p[1])) * 1.15;   // TrueNAS: pool disks, bytes/s
  const X = ts => ((ts - since) / span * 1000).toFixed(1);
  const Y = (k, v) => (160 - Math.min(k === "net" ? v / netMax * 100 : k === "disk" ? v / diskMax * 100 : v, 100) / 100 * 152).toFixed(1);
  const paths = ser.map(({ k, pts }) => {
    const segs = []; let cur = [];
    pts.forEach((p, i) => { if (i && p[0] - pts[i - 1][0] > 2 * (hist?.step || 300)) { segs.push(cur); cur = []; } cur.push(p); });
    segs.push(cur);
    const line = segs.map(sg => "M" + sg.map(p => `${X(p[0])},${Y(k, p[1])}`).join("L")).join("");
    const area = segs.filter(sg => sg.length > 1).map(sg => `M${X(sg[0][0])},160L` + sg.map(p => `${X(p[0])},${Y(k, p[1])}`).join("L") + `L${X(sg[sg.length - 1][0])},160Z`).join("");
    return `<path class="ar ${k}" d="${area}"/><path class="ln ${k}" d="${line}"/>`;
  }).join("");
  const id = "t" + (++chartSeq);
  chartData.set(id, { multi: { cpu: sr.cpu?.pts || [], mem: sr.mem?.pts || [], net: netPts, disk: diskPts }, since, span });
  const hrs = [0, 6, 12, 18, 24].map(hh => hh === 24 ? "now" : new Date((since + hh * 3600) * 1000).toLocaleTimeString([], { hour: "numeric" }).replace(":00", ""));
  return `<div class="vc2-tl" data-tl="${id}">
    <svg viewBox="0 0 1000 160" preserveAspectRatio="none" aria-label="CPU, memory and network over the last 24 hours${src ? ", " + esc(src) : ""}">
      <line class="gl" x1="0" x2="1000" y1="40" y2="40"/><line class="gl" x1="0" x2="1000" y1="80" y2="80"/><line class="gl" x1="0" x2="1000" y1="120" y2="120"/>${paths}</svg>
    <div class="vc2-axis">${hrs.map(t => `<span>${esc(t)}</span>`).join("")}${src ? `<span class="src">${esc(src)}</span>` : ""}</div>
    <div class="cursor"></div><div class="tip"></div></div>`;
}
document.addEventListener("mousemove", e => {
  const el = e.target.closest?.(".vc2-tl[data-tl]");
  document.querySelectorAll(".vc2-tl.hover").forEach(x => x !== el && x.classList.remove("hover"));
  if (!el) return;
  const d = chartData.get(el.dataset.tl), svg = el.querySelector("svg");
  if (!d || !svg) return;
  const r = svg.getBoundingClientRect(), f = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), ts = d.since + f * d.span;
  const near = pts => { let b = null; for (const p of pts) if (!b || Math.abs(p[0] - ts) < Math.abs(b[0] - ts)) b = p; return b && Math.abs(b[0] - ts) <= 900 ? b : null; };
  const got = { cpu: near(d.multi.cpu), mem: near(d.multi.mem), net: near(d.multi.net), disk: near(d.multi.disk || []) };
  const any = got.cpu || got.mem || got.net || got.disk;
  if (!any) { el.classList.remove("hover"); return; }
  const x = (any[0] - d.since) / d.span * r.width;
  el.querySelector(".cursor").style.left = x + "px";
  const tip = el.querySelector(".tip");
  tip.style.left = Math.min(Math.max(x, 80), el.clientWidth - 80) + "px";
  tip.innerHTML = `<b>${esc(new Date(any[0] * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }))}</b>`
    + (got.cpu ? `<span class="cpu">CPU ${esc(fmtPct(got.cpu[1]))}</span>` : "") + (got.mem ? `<span class="mem">Memory ${esc(fmtPct(got.mem[1]))}</span>` : "")
    + (got.net ? `<span class="net">Network ${esc(fmtNet(got.net[1]))}</span>` : "")
    + (got.disk ? `<span class="disk">Disks ${esc(bytes(got.disk[1]))}/s</span>` : "");
  el.classList.add("hover");
});
/* a section's title with its coloured icon (Packages, Docker…) */
const SEC_IC = {
  pkg: '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
  cal: '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M8 3v4M16 3v4M4 10h16M12 14v2l1.5 1"/>',
  docker: '<rect x="3" y="11" width="18" height="7" rx="2"/><path d="M6 11V8h3v3M9 11V8h3v3M12 11V5h3v6"/>',
  win: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M12 4v16M3 12h18"/>',
  net: '<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-2h12v2"/>',
  vm: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  alert: '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/>',
  srv: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  bk: '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>',
  share: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  temp: '<path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0z"/>',
  hw: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M10 10h4v4h-4zM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
  play: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M10 9l5 3-5 3z"/>',
  disk: '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
};
const secTitle = (ic, title) => `<h2 class="vc2-st"><span class="sec-ic ${ic}"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${SEC_IC[ic]}</svg></span>${title}</h2>`;
const FOOT_IC = {
  power: '<path d="M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0"/>', snap: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
  re: '<path d="M20 12a8 8 0 1 1-2.3-5.7L20 8"/><path d="M20 3v5h-5"/>', tool: '<path d="M14.5 6.5a4 4 0 0 0-5.2 5.2L4 17v3h3l5.3-5.3a4 4 0 0 0 5.2-5.2l-2.5 2.5-2.5-2.5z"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
};
const fic = k => `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${FOOT_IC[k]}</svg>`;

let chartHover = null;      // the chart showing a reading (so moving elsewhere has nothing to look up)
document.addEventListener("mousemove", e => {
  const el = e.target.closest?.(".chart[data-chart]");
  if (chartHover && chartHover !== el) { chartHover.classList.remove("hover"); chartHover = null; }
  if (!el) return;
  chartHover = el;
  const d = chartData.get(el.dataset.chart), svg = el.querySelector("svg");
  if (!d || !svg) return;
  const r = svg.getBoundingClientRect(), f = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width));
  const ts = d.since + f * d.span;
  let best = d.pts[0];
  for (const p of d.pts) if (Math.abs(p[0] - ts) < Math.abs(best[0] - ts)) best = p;
  if (Math.abs(best[0] - ts) > 900) { el.classList.remove("hover"); return; }
  const x = (best[0] - d.since) / d.span * r.width + (r.left - el.getBoundingClientRect().left);
  el.querySelector(".cursor").style.left = x + "px";
  const tip = el.querySelector(".tip");
  tip.style.left = Math.min(Math.max(x, 60), el.clientWidth - 60) + "px";
  tip.textContent = `${d.fmt(best[1])} · ${new Date(best[0] * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}`;
  el.classList.add("hover");
});

function meter(label, pct, valText, lv) {
  return `<div class="meter"><span class="lbl" title="${esc(label)}">${esc(label)}</span>
    <div class="bar ${lv}"><i style="width:${Math.min(100, Math.max(1, pct)).toFixed(1)}%"></i></div>
    <span class="val">${valText}</span></div>`;
}
/* one disk (or datastore) on a server page: its name and how full, the bar, then the space */
function diskTile(name, pct, space, lv, kind) {
  return `<div class="dk ${lv}" title="${esc(name)}"><div class="dk-top"><b>${esc(name)}</b>${kind ? `<span class="dk-kind">${esc(kind)}</span>` : ""}<span class="dk-pct">${pct.toFixed(0)}% used</span></div>
    <div class="bar ${lv}"><i style="width:${Math.min(100, Math.max(1, pct)).toFixed(1)}%"></i></div><div class="dk-sp">${space}</div></div>`;
}
function detailsOpen(key, dflt) { return (openSections.has(key) ? openSections.get(key) : dflt) ? " open" : ""; }

const selfTag = h => h.self ? `<span class="self-tag" title="The VM this dashboard runs on"><img src="${esc(brandNow.logo)}" alt="">this dashboard</span>` : "";
const isSelf = host => (data?.hosts || []).some(h => h.host === host && h.self);

/* a facts list (<dl> of dt/dd pairs) as two even columns, filled top to bottom: each label sits with its value */
/* each setting's icon and colour, by its label (the mockup's: network blue, system teal, vSphere violet,
   time and updates green, snapshots amber, problems red) */
const KV_IC = {
  net: ["#58a6ff", '<rect x="9" y="3" width="6" height="5" rx="1"/><rect x="3" y="16" width="6" height="5" rx="1"/><rect x="15" y="16" width="6" height="5" rx="1"/><path d="M12 8v4M6 16v-2h12v2"/>'],
  up: ["#2dd4bf", '<path d="M3 12h4l3-8 4 16 3-8h4"/>'],
  cpu: ["#2dd4bf", '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>'],
  srv: ["#a78bfa", '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>'],
  pkg: ["#7ee0b8", '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>'],
  re: ["#7ee0b8", '<path d="M20 12a8 8 0 1 1-2.3-5.7L20 8"/><path d="M20 3v5h-5"/>'],
  shield: ["#7ee0b8", '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/>'],
  dom: ["#58a6ff", '<path d="M4 21V5l8-2 8 2v16M9 21v-5h6v5M8 9h.01M12 9h.01M16 9h.01M8 13h.01M12 13h.01M16 13h.01"/>'],
  clock: ["#7ee0b8", '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'],
  globe: ["#7ee0b8", '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18"/>'],
  cam: ["#f0c27a", '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>'],
  bk: ["#c4b5fd", '<path d="M21 12a9 9 0 1 1-3-6.7L21 8"/><path d="M21 3v5h-5"/>'],
  bad: ["#f2a29d", '<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17h.01"/>'],
  pow: ["#f0c27a", '<path d="M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0"/>'],
  term: ["#9aa4b0", '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 9l3 3-3 3M12 15h5"/>'],
  os: ["#a78bfa", '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>'],
  tag: ["#9aa4b0", '<path d="M3 12V4h8l10 10-8 8z"/><path d="M7.5 7.5h.01"/>'],
};
const KV_OF = { "ip": "net", "mgmt ip": "net", "uptime": "up", "power": "pow", "kernel": "cpu", "platform": "srv", "vsphere": "srv", "host": "srv",
  "size": "cpu", "last upgrade": "pkg", "last install": "pkg", "apt lists": "re", "updates checked": "re", "auto security": "shield",
  "domain": "dom", "timezone": "clock", "time": "clock", "ntp": "clock", "dns": "globe", "snapshots": "cam", "backup": "bk",
  "failed": "bad", "stopped": "bad", "alarms": "bad", "reboot for": "pow", "ssh": "term", "guest os": "os", "hostname": "tag", "vmware tools": "srv", "updates": "pkg",
  "node": "srv", "guest agent": "srv", "start at boot": "pow" };
/* a facts list (<dl> of dt/dd pairs) as even columns filled top to bottom: a coloured icon, the label, the value under it */
function kvGrid(html) {
  const body = html.replace(/<dt>([\s\S]*?)<\/dt>\s*<dd([^>]*)>([\s\S]*?)<\/dd>/g, (m, k, a, v) => {
    const [col, d] = KV_IC[KV_OF[k.replace(/<[^>]*>/g, "").trim().toLowerCase()]] || KV_IC.tag;
    return `<div class="kv"><svg class="kv-ic" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="${col}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`
      + `<dt>${k}</dt><dd${a.replace(/\s*style="grid-column:[^"]*"/, "")}>${v}</dd></div>`;
  });
  return body.replace(/<dl class="([^"]*)"/, (m, c) => `<dl class="${c} vc2-kv"`);
}
/* a connected VM's top: CPU now (vCenter's live reading, the same as its row in the list; else the chart's
   latest point, else the load), memory and network now, over its 24 hours */
function vmTop(h, x) {
  const m = vsMap.get(h.host), live = m?.power === "poweredOn" ? m.cpu_pct : null;
  const sr = histFor(h), cpuNow = live ?? lastOf(sr.cpu) ?? x.loadPct, netNow = lastOf(sr.net);
  return `<div class="vc2-top">${bigNums([
    { k: "cpu", v: fmtPct(cpuNow), sub: `CPU · ${plural(h.cpus, "core")}`, lv: level(cpuNow, 80, 95) },
    { k: "mem", v: fmtPct(x.memPct), sub: `Memory · ${bytes(h.mem.total - h.mem.available)} of ${bytes(h.mem.total)}`, lv: level(x.memPct, 85, 95) },
    netNow != null ? { k: "net", v: fmtNet(netNow), sub: "Network" } : null,
  ])}${timeline(sr, sr.cpu.src)}</div>`;
}
/* a VM whose OS the dashboard is connected to: health, packages or Windows Update, Docker, graphs */
function card(h, q, now) {
  const job = runningJob(h.host);
  const dis = job || !apiOk ? " disabled" : "";
  const H = esc(h.host);
  const stripHtml = strip(stripJob(h.host));
  const osFlag = vs()?.ok ? `<span class="os-flag" title="The dashboard is connected to this VM's operating system">OS</span>` : "";
  const title = `<div class="host">${osIcon(osOf(h))}${esc(h.name || h.host)}${osFlag}<button class="rename-btn" data-rename="${H}" title="Rename">✎</button>${selfTag(h)}</div>
      ${h.name ? `<div class="host-sub">${H}</div>` : ""}`;
  const vmRef = vsMap.get(h.host);
  const footOf = power => `<div class="card-foot"><span>checked ${esc(ago(h.checked))}</span><span>
      ${power && !vmRef ? PVE.footButtons(h.host) : ""}${power && vmRef ? `<button class="ghost sm" data-power="${esc(vmRef.id)}"${apiOk ? "" : " disabled"} title="Power on, restart, shut down, reset or power off, through vCenter">${fic("power")}Power</button>
        <button class="ghost sm" data-snaps="${esc(vmRef.id)}"${apiOk ? "" : " disabled"} title="Take or delete snapshots, through vCenter">${fic("snap")}Snapshots</button>` : ""}
      <button class="ghost sm" data-recheck="${H}"${dis}>${fic("re")}Recheck</button>
      <button class="ghost sm" data-resetup="${H}"${dis} title="Log in with your credentials and reinstall the dashboard's helpers on this VM">${fic("tool")}Re-run setup</button>
      <button class="ghost sm danger" data-remove="${H}"${dis}>${fic("trash")}Remove</button></span></div>`;
  const foot = footOf(true);

  /* vCenter says it's off: shown like any VM that's off in vCenter (its OS readings are from before,
     and SSH can't reach it anyway), with this VM's name and its own buttons */
  const vm = vsMap.get(h.host);
  if (vm && vm.power !== "poweredOn" && job?.phase !== "waiting") {
    const name = `${osIcon(osOf(h))}${esc(h.name || h.host)}${osFlag}<button class="rename-btn" data-rename="${H}" title="Rename">✎</button>${selfTag(h)}`;
    return vcCard(vm, false, { h, name, strip: stripHtml, foot: footOf(false) });
  }

  if (booting(h)) {
    const badge = pwBadge(vm.id) || `<span class="badge b-info"><span class="spin pw-spin"></span>Starting</span>`;
    return `<article class="card pending${h.self ? " self" : ""}"><div class="card-head"><div>${title}</div>
      <div class="badges">${badge}</div></div>
      ${stripHtml}
      <div class="section"><div class="sub">Starting up...</div></div>${foot}</article>`;
  }

  if (!h.ok) {
    /* "Unreachable" only when the VM couldn't be reached; anything else (key refused, bad reply) is an "Error" */
    const unreach = /timed out|no route|connection refused|could not resolve|unreachable|connection closed|reset by peer/i.test(h.error || "");
    const downBadge = vm && pwBadge(vm.id) ? pwBadge(vm.id)
      : job?.phase === "waiting" ? `<span class="badge b-info">Rebooting</span>`
      : `<span class="badge b-bad">${unreach ? "Unreachable" : "Error"}</span>`;
    return `<article class="card ${job?.phase === "waiting" ? "pending" : "down"}${h.self ? " self" : ""}"><div class="card-head"><div>${title}</div>
      <div class="badges">${downBadge}</div></div>
      ${stripHtml}
      ${job?.phase === "waiting" ? "" : `<div class="section"><div class="err">${esc(h.error)}</div></div>`}${foot}</article>`;
  }

  const x = health(h);
  const badges = [];
  if (h.total === 0) badges.push(`<span class="badge b-ok">Up to date</span>`);
  else badges.push(`<span class="badge b-info">${plural(h.total, "update")}</span>`);
  if (h.security) badges.push(`<span class="badge b-warn">${h.security} security</span>`);
  if (h.reboot_required) badges.push(`<span class="badge b-bad">Reboot required</span>`);
  if (x.d.installed) badges.push(`<span class="badge b-docker">Docker${x.cs.length ? ` · ${x.cs.length}` : ""}</span>`);
  if (x.contUpdates.length) badges.push(`<span class="badge b-info">${plural(x.contUpdates.length, "image update")}</span>`);
  if (h.failed_units?.length) badges.push(`<span class="badge b-bad">${plural(h.failed_units.length, "failed service")}</span>`);
  if (x.worstDisk >= 90) badges.push(`<span class="badge b-bad">Disk ${x.worstDisk.toFixed(0)}%</span>`);
  else if (x.worstDisk >= 80) badges.push(`<span class="badge b-warn">Disk ${x.worstDisk.toFixed(0)}%</span>`);
  if (!h.agent_ok) badges.push(`<span class="badge b-warn">Setup incomplete</span>`);
  const setupWhy = h.setup_outdated ? `Re-run setup on this VM to get: ${(h.setup_why || ["fixes"]).join(", ")}.` : "";
  if (h.setup_outdated) badges.push(`<span class="badge b-warn" title="${esc(setupWhy)}">Re-run setup</span>`);
  badges.push(...vsBadges(h));
  if (PVE.badgeFor(h.host)) badges.push(PVE.badgeFor(h.host));
  if (isWin(h) && h.wu_error) badges.push(`<span class="badge b-warn" title="${esc(h.wu_error)}">Update check failed</span>`);

  const attention = h.failed_units?.length || x.worstDisk >= 80 || x.unhealthy.length;
  const cls = h.security || attention ? "has-security" : h.total || x.contUpdates.length ? "has-updates" : "";

  // ---- health
  const meters = [];
  if (h.mem.swap_total) {
    const sp = 100 * (1 - h.mem.swap_free / h.mem.swap_total);
    meters.push(diskTile("Swap", sp, `${bytes(h.mem.swap_total - h.mem.swap_free)} used of ${bytes(h.mem.swap_total)}`, level(sp, 50, 80)));
  }
  for (const dk of (h.disks || []).filter(x => !x.net))
    meters.push(diskTile(dk.mount, dk.pct, `${bytes(dk.avail)} free of ${bytes(dk.size)}`, level(dk.pct)));
  for (const dk of (h.disks || []).filter(x => x.net))    // shares from a NAS or the host: shown, never a warning
    meters.push(diskTile(dk.mount, dk.pct, `${bytes(dk.avail)} free of ${bytes(dk.size)}`, "share", "Network share"));

  const win = isWin(h);
  const yesNo = (v, good, bad) => v ? `<span class="good">${good}</span>` : `<span class="warn-t">${bad}</span>`;
  const virt = h.container ? `${h.container === "lxc" ? "LXC" : esc(h.container)} container`
    : h.virt && h.virt !== "none" ? `${esc(h.virt)}${h.virt === "vmware" ? ` · tools ${h.vmtools ? "running" : "<span class='warn-t'>not running</span>"}` : ""}` : "bare metal";
  const facts = `<dl class="facts">
    <dt>IP</dt><dd>${esc((h.ips || []).join(", ") || "—")}</dd>
    <dt>Uptime</dt><dd>${esc(dur(h.uptime))}</dd>
    <dt>Kernel</dt><dd>${esc(h.kernel)}</dd>
    <dt>Platform</dt><dd>${virt}</dd>
    ${win ? `<dt>Last install</dt><dd>${esc(ago(h.last_upgrade))}</dd>
    <dt>Updates checked</dt><dd${!h.apt_lists_updated || now - h.apt_lists_updated > 86400 ? ' class="warn-t"' : ""}>${esc(h.apt_lists_updated ? ago(h.apt_lists_updated) : "not yet")}</dd>
    ${h.domain ? `<dt>Domain</dt><dd>${esc(h.domain)}${h.is_dc ? ` <span class="sub">· domain controller</span>` : ""}</dd>` : ""}`
    : `<dt>Last upgrade</dt><dd>${esc(ago(h.last_upgrade))}</dd>
    <dt>Apt lists</dt><dd${now - h.apt_lists_updated > 3 * 86400 ? ' class="warn-t"' : ""}>${esc(ago(h.apt_lists_updated))}</dd>
    <dt>Auto security</dt><dd>${yesNo(h.unattended_upgrades, "on", "off")}</dd>`}
    ${timeFacts(h, dis)}
    ${h.failed_units?.length ? `<dt>${win ? "Stopped" : "Failed"}</dt><dd class="bad-t" style="grid-column: span 3">${esc(h.failed_units.join(", "))}</dd>` : ""}
    ${vsFacts(h)}${PVE.facts(h)}
    ${VEEAM.vmFact([vsMap.get(h.host)?.name, h.name, shortName(h.host)])}
    ${h.reboot_required && h.reboot_pkgs?.length ? `<dt>Reboot for</dt><dd style="grid-column: span 3">${esc(h.reboot_pkgs.join(", "))}</dd>` : ""}
  </dl>`;

  // ---- packages
  const HELD_TIP = {
    "phased": "Ubuntu is rolling this update out gradually. apt will install it automatically when it's this VM's turn, usually within a few days.",
    "kept back": "apt won't install this with a normal upgrade, usually because it needs new dependencies. It normally sorts itself out with a later update.",
  };
  const pkgRows = (h.packages || []).map(p => `<tr class="${p.held ? "held" : ""}">
      <td class="${p.security && !p.held ? "sec" : ""}">${esc(p.name)}${p.held ? ` <span class="badge b-dim" title="${esc(HELD_TIP[p.held] || "")}">${esc(p.held)}</span>` : ""}</td>
      <td class="ver">${esc(p.old)} → ${esc(p.new)}</td></tr>`).join("");
  const held = h.held || 0, allPk = (h.packages || []).length;
  const pkgSummary = h.total
    ? `${plural(h.total, "package")} to update${h.security ? ` (${h.security} security)` : ""}${held ? ` · ${held} held back` : ""}`
    : `Up to date · ${plural(held, "update")} held back by Ubuntu`;
  const pkgMatch = q && (h.packages || []).some(p => p.name.toLowerCase().includes(q));
  const pkgSection = `<div class="section">
    <div class="section-head">${secTitle("pkg", "Packages")}<div class="actions">
      <button class="primary sm" data-host="${H}" data-action="upgrade"${dis}${h.total ? "" : " disabled"}>Update</button>
      <button class="sm" data-host="${H}" data-action="upgrade-reboot"${dis}${h.total || h.reboot_required ? "" : " disabled"}>Update + reboot</button>
      <button class="sm" data-host="${H}" data-action="refresh"${dis} title="apt update, then recheck">Refresh</button>
      <button class="sm danger" data-host="${H}" data-action="reboot"${dis}>Reboot</button>
    </div></div>
    ${allPk ? `<details data-key="pk:${H}"${pkgMatch ? " open" : detailsOpen("pk:" + h.host, false)}><summary>${pkgSummary}</summary>
      <div class="pkgs"><table>${pkgRows}</table></div></details>` : `<div class="sub" style="font-size:12px">All packages are up to date.</div>`}
  </div>`;

  const wuRows = (h.packages || []).map(p => `<tr>
      <td class="${p.security ? "sec" : ""}">${esc(p.name)}</td>
      <td class="ver">${esc([p.new, p.severity].filter(Boolean).join(" · "))}</td></tr>`).join("");
  const wuSection = `<div class="section">
    <div class="section-head">${secTitle("win", "Windows Update")}<div class="actions">
      <span class="sub" style="font-size:12px">read-only · checked ${esc(h.apt_lists_updated ? ago(h.apt_lists_updated) : "not yet")}</span></div></div>
    ${h.wu_error ? `<div class="err" style="margin-bottom:6px">Last update check failed: ${esc(h.wu_error)}</div>` : ""}
    ${!h.apt_lists_updated && !h.wu_error ? `<div class="sub" style="font-size:12px">The first update check is still running on the VM. It can take a few minutes; Recheck later.</div>`
      : allPk ? `<details data-key="pk:${H}"${pkgMatch ? " open" : detailsOpen("pk:" + h.host, false)}><summary>${plural(h.total, "update")} available${h.security ? ` (${h.security} security)` : ""}</summary>
      <div class="pkgs"><table>${wuRows}</table></div></details>` : `<div class="sub" style="font-size:12px">No updates available.</div>`}
    <div class="sub" style="font-size:11.5px;margin-top:6px">Installed by your scheduled task on the VM; the dashboard only checks.</div>
  </div>`;

  return `<article class="card vc2 ${cls}${h.self ? " self" : ""}">
    <div class="card-head"><div>${title}
      <div class="os">${esc(h.os)}${h.cpu_model ? ` · ${esc(h.cpu_model)}` : ""}</div></div>
      <div class="badges">${badges.join("")}</div></div>
    ${stripHtml}
    ${vmTop(h, x)}
    <div class="vc2-split"><div><div class="vc2-lbl">Disks</div><div class="meters vc2-disks">${meters.join("") || `<span class="sub">No disks reported</span>`}</div></div>
      <div><div class="vc2-lbl">Settings</div>${kvGrid(facts)}</div></div>
    <div class="card-body vc2-body${x.d.installed ? "" : " no-docker"}">
      ${setupWhy ? `<div class="setup-why">${fic("tool")}<span>${esc(setupWhy)}</span><button class="ghost sm" data-resetup="${H}"${dis}>Re-run setup</button></div>` : ""}
      ${PLEX.vmSection([h.host, vsMap.get(h.host)?.id ? "vc:" + vsMap.get(h.host).id : ""], secTitle)}
      ${win ? wuSection : pkgSection}
      ${win ? taskSection(h, H, dis) : autoSection(h, H, dis)}
      ${dockerSection(h, x, H, dis, q)}
    </div>
    ${foot}
  </article>`;
}

