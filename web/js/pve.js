/* Proxmox VE: Settings → Integrations → Proxmox (connections: a node's address and an API token), and its
   nodes, VMs and containers on the Servers tab and the Dashboard. Read by server/proxmox.py every minute.
   A cluster (or a standalone node) is an Infrastructure entry with its nodes under it; its guests join the
   VMs list. A guest the dashboard is also connected to over SSH (same name or IP) shows as that machine,
   with a Proxmox line on its card, the way vCenter VMs do. */
"use strict";
const PVE = (() => {
  let list = [], seen = "", timer = null, conf = [], snapDays = 7;
  const PVE_IC = (s = 20) => `<svg viewBox="0 0 24 24" width="${s}" height="${s}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l9 4.5-9 4.5-9-4.5z"/><path d="M3 12l9 4.5 9-4.5M3 16.5l9 4.5 9-4.5"/></svg>`;
  const rank = { "": 0, ok: 0, off: 0, warn: 1, bad: 2 };
  const worst = (...l) => l.reduce((a, b) => rank[b] > rank[a] ? b : a, "ok");
  const live = () => list.filter(s => !s.duplicate);
  const kind = g => g.type === "lxc" ? "CT" : "VM";
  const gkey = (s, g) => `pve:${s.id}:${g.vmid}`;
  const nkey = (s, n) => `pve:${s.id}:n:${n.name}`;
  const webUrl = (s, path = "") => s.url + "/" + path;

  /* ---------- guests the dashboard also reaches over SSH: same name (or short name) or IP ---------- */
  let links = new Map(), byGuest = new Map();
  function relink() {
    links = new Map(); byGuest = new Map();
    const hosts = (data?.hosts || []).filter(h => !(typeof vsMap !== "undefined" && vsMap.has(h.host)));
    const norm = x => String(x || "").toLowerCase();
    for (const s of live()) for (const g of s.guests || []) {
      const h = hosts.find(h => !links.has(h.host) && ([norm(h.name), norm(h.host), norm(h.host).split(".")[0]].includes(norm(g.name))
        || (g.ips || []).some(ip => (h.ips || []).includes(ip) || h.host === ip)));
      if (h) { links.set(h.host, { s, g }); byGuest.set(gkey(s, g), h.host); }
    }
  }

  /* ---------- levels and problems ---------- */
  const nodeDown = (s, g) => (s.nodes || []).some(n => n.name === g.node && !n.online);
  const oldSnaps = g => (g.snapshots || []).filter(x => x.time && Date.now() / 1000 - x.time > snapDays * 86400);
  function guestLevel(g) {
    if (g.status === "running") return g.lock || oldSnaps(g).length ? "warn" : "ok";
    if (g.status === "stopped" && g.onboot) return "warn";
    return "off";
  }
  const nodeLevel = (n, s) => !n.online ? "bad" : (n.cpu_pct ?? 0) >= 95 || (n.mem_pct ?? 0) >= 95 || (s?.access && !s.access.caps.see) || n.updates?.count ? "warn" : "ok";
  function storageRows(s) {
    const seenK = new Set(), out = [];
    for (const x of s.storage || []) {
      const k = x.shared ? x.name : `${x.node}/${x.name}`;
      if (seenK.has(k) || !x.total) continue;
      seenK.add(k);
      const up = x.status === "available" || x.status === "";
      out.push({ ...x, key: k, label: x.shared ? x.name : `${x.name} · ${x.node}`, up,
        lv: !up ? "bad" : (x.pct ?? 0) >= 90 ? "bad" : (x.pct ?? 0) >= 80 ? "warn" : "ok" });
    }
    return out;
  }
  function issuesOf(s) {
    const out = [];
    const base = `pve:${s.id}`;
    if (s.ok === false) return [{ key: base, level: "warn", cat: "host", what: s.name, text: `Can't connect: ${s.error || "no answer"}` }];
    if (!s.ok || s.duplicate) return out;
    if (s.cluster && s.quorate === false) out.push({ key: base, level: "bad", cat: "host", what: s.name, text: "Cluster has lost quorum" });
    for (const n of s.nodes || []) if (!n.online) out.push({ key: nkey(s, n), level: "bad", cat: "host", what: n.name, text: "Node offline", where: s.cluster || "" });
    for (const n of s.nodes || []) if (n.online && n.updates?.count)
      out.push({ key: nkey(s, n), level: "warn", cat: "updates", what: n.name, where: s.cluster || "",
        text: `${plural(n.updates.count, "update")} available${n.updates.pve ? ` (Proxmox VE ${ver(n.updates.pve[0])} → ${ver(n.updates.pve[1])})` : ""}` });
    for (const x of storageRows(s)) if (x.lv !== "ok") out.push({ key: x.shared ? base : `pve:${s.id}:n:${x.node}`, level: x.lv, cat: "storage", what: x.label, text: x.up ? `${Math.round(x.pct)}% full` : "Storage unavailable" });
    for (const g of s.guests || []) {
      if (g.status === "stopped" && g.onboot) out.push({ key: byGuest.get(gkey(s, g)) || gkey(s, g), level: "warn", cat: "vm", what: g.name, text: "Stopped, but set to start at boot", where: g.node });
      const old = oldSnaps(g);
      if (old.length) out.push({ key: byGuest.get(gkey(s, g)) || gkey(s, g), level: "warn", cat: "storage", what: g.name, text: `Snapshot is ${Math.floor((Date.now() / 1000 - old[0].time) / 86400)} days old`, where: g.node });
    }
    out.push(...backupIssues(s));
    return out;
  }
  // a guest's level with its backups counted in
  const guestLv = (s, g) => worst(guestLevel(g), ...backupIssues(s).filter(i => i.vmid === String(g.vmid) || (i.vmids || []).includes(String(g.vmid))).map(i => i.level));
  // backups, as the server's alerts have them (monitor.py _pve_backup_issues): a job that failed, a guest overdue
  // for how often it's usually backed up, or one a running job keeps missing
  function backupIssues(s) {
    const bk = s.backups, out = [], now = Date.now() / 1000, base = `pve:${s.id}`;
    if (!bk) return out;
    if (bk.error) return [{ key: base, level: "warn", cat: "backup", what: s.name, text: `Can't read backup jobs: ${bk.error}` }];
    for (const j of bk.jobs || []) {
      if (!j.enabled) continue;
      const done = (j.runs || []).filter(r => r.result !== "running"), last = done.at(-1);
      if (last?.result === "failed" && now - last.start < 2 * 86400)
        out.push({ key: base, level: "bad", cat: "backup", what: j.name, text: `Backup failed: ${last.error || "see the task log in Proxmox"}`, job: j.id, vmids: last.vms || [] });
      const ran = (j.runs || []).some(r => r.result === "ok" || r.result === "warn");
      for (const x of j.guests || []) {
        const g = (s.guests || []).find(g => String(g.vmid) === String(x.vmid));
        const key = g ? byGuest.get(gkey(s, g)) || gkey(s, g) : base;
        if (x.last && x.every && now - x.last > Math.max(26 * 3600, 2 * x.every)) {
          const d = Math.floor((now - x.last) / 86400);
          out.push({ key, level: "warn", cat: "backup", what: x.name, text: `Backup overdue: the newest is ${plural(d, "day")} old`, job: j.id, vmid: String(x.vmid) });
        } else if (!x.last && ran) out.push({ key, level: "warn", cat: "backup", what: x.name, text: `Not backed up: ${j.name} runs but has no backup of it`, job: j.id, vmid: String(x.vmid) });
      }
    }
    return out;
  }

  /* ---------- for the Servers tab: Infrastructure entries, guests for the VMs list, problems ---------- */
  function summary() {
    relink();
    const infra = [], guests = [], issues = [];
    for (const s of list) {
      if (s.duplicate) continue;
      issues.push(...issuesOf(s));
      if (s.ok === false || !s.ok) {
        infra.push({ key: `pve:${s.id}`, name: s.name, kind: "Proxmox", level: s.ok === false ? "warn" : "", note: s.ok === false ? "Can't connect" : "Reading…", bars: [] });
        continue;
      }
      const nodeItem = n => ({ key: nkey(s, n), name: n.name, level: nodeLevel(n, s), note: !n.online ? "Offline" : s.access && !s.access.caps.see ? "Token can't see" : "",
        bars: n.online ? [["CPU", n.cpu_pct, level(n.cpu_pct ?? 0, 80, 95)], ["Mem", n.mem_pct, level(n.mem_pct ?? 0, 85, 95)]].filter(b => b[1] != null) : [] });
      if (s.cluster) {
        const up = (s.nodes || []).filter(n => n.online);
        const avg = k => up.length ? up.reduce((a, n) => a + (n[k] || 0), 0) / up.length : null;
        const ns = (s.nodes || []).map(nodeItem);
        infra.push({ key: `pve:${s.id}`, name: s.cluster, kind: "Proxmox", level: worst(...ns.map(n => n.level), s.quorate === false ? "bad" : "ok"),
          note: plural(ns.length, "node"), bars: [["CPU", avg("cpu_pct"), "ok"], ["Mem", avg("mem_pct"), "ok"]].filter(b => b[1] != null), pveCluster: true });
        ns.forEach(n => infra.push({ ...n, sub: true }));
      } else {
        (s.nodes || []).forEach(n => infra.push({ ...nodeItem(n), kind: "Proxmox" }));
      }
      for (const g of s.guests || []) {
        if (byGuest.has(gkey(s, g))) continue;            // shown as the machine the dashboard connects to
        const lv = guestLv(s, g), on = g.status === "running";
        guests.push({ key: gkey(s, g), name: g.name, level: lv, where: g.node,
          note: on ? (g.lock ? `Locked: ${g.lock}` : "") : nodeDown(s, g) ? "Node offline" : g.status === "stopped" ? (g.onboot ? "Stopped" : "Off") : "Unknown",
          bars: on ? [["CPU", g.cpu_pct, level(g.cpu_pct ?? 0, 80, 95)], ["Mem", g.mem_pct, level(g.mem_pct ?? 0, 85, 95)]].filter(b => b[1] != null) : [],
          os: g.type === "lxc" ? "linux" : "" });
      }
    }
    return { infra, guests, issues };
  }

  /* the machine a guest key stands for, when the dashboard is also connected to it */
  const hostFor = key => byGuest.get(key) || null;

  /* ---------- the cards ---------- */
  const lines = items => `<div class="sv-box">${items.map(it => `<button type="button" class="sv-line pick" data-sv="${esc(it.key)}" data-m-open="${esc(it.key)}"><span class="sdot ${it.level}"></span><b>${esc(it.name)}</b>${it.tag ? `<span class="sv-kind">${esc(it.tag)}</span>` : ""}<span class="sp"></span><span class="sv-note ${it.level}">${esc(it.note || "")}</span><span class="sv-chev">›</span></button>`).join("")}</div>`;
  function guestLines(s, gs) {
    return lines(gs.map(g => {
      const h = byGuest.get(gkey(s, g));
      const it = { key: h || gkey(s, g), name: g.name, level: guestLevel(g), tag: `${kind(g)} ${g.vmid}`,
        note: g.status === "running" ? (g.cpu_pct != null ? `CPU ${Math.round(g.cpu_pct)}% · Mem ${Math.round(g.mem_pct ?? 0)}%` : "On") : nodeDown(s, g) ? "Node offline" : g.status === "stopped" ? (g.onboot ? "Stopped" : "Off") : g.status };
      return it;
    }));
  }
  const headRight = (s, extra = "") => `${extra}<a class="ghost sm tn-open" href="${esc(webUrl(s))}" target="_blank" rel="noopener">Open Proxmox ↗</a><button class="ghost sm" data-pve-recheck>${fic("re")}Recheck</button>`;
  const head = (s, icon, title, sub, badges, extra = "") => vc2Head(icon, esc(title), sub, badges, headRight(s, extra));
  const stale = s => s.stale ? `<span class="badge b-warn" title="${esc(s.stale)}">Last reading failed</span>` : "";

  /* ---------- the cards: drawn the way vCenter's are (vcenter.js: hostCard, clusterCard, vcCard) ---------- */
  const SRC_PVE = "as seen by Proxmox";
  const ser = key => { const x = (typeof hist !== "undefined" && hist?.pve?.[key]) || {};
    return { cpu: { pts: x.cpu || [], src: SRC_PVE }, mem: { pts: x.mem || [], src: SRC_PVE }, net: { pts: x.net || [], src: SRC_PVE } }; };
  // a cluster: its nodes' load together (CPU and memory averaged, network added up), as clusterSeries does
  function sumSeries(keys) {
    const out = { cpu: new Map(), mem: new Map(), net: new Map() };
    for (const k of keys) { const x = ser(k); for (const m of ["cpu", "mem", "net"]) for (const [ts, v] of x[m].pts) { const e = out[m].get(ts) || [0, 0]; out[m].set(ts, [e[0] + v, e[1] + 1]); } }
    const pts = (m, avg) => [...out[m].entries()].sort((a, b) => a[0] - b[0]).map(([ts, [sum, n]]) => [ts, avg ? sum / n : sum]);
    return { cpu: { pts: pts("cpu", true) }, mem: { pts: pts("mem", true) }, net: { pts: pts("net", false) } };
  }
  const OS = { l26: "Linux", l24: "Linux 2.4", win11: "Windows 11 / Server 2022+", win10: "Windows 10 / Server 2016-2019", win8: "Windows 8 / Server 2012",
    win7: "Windows 7 / Server 2008 R2", wxp: "Windows XP", w2k8: "Windows Server 2008", solaris: "Solaris", other: "Other" };
  const osName = g => g.ostype ? (OS[g.ostype] || g.ostype.charAt(0).toUpperCase() + g.ostype.slice(1)) : "";
  const POWER_DOT = { running: "poweredOn", stopped: "poweredOff", paused: "suspended" };
  const POWER_TXT = { running: "On", stopped: "Off", paused: "Paused", suspended: "Suspended" };
  const coresTxt = n => `${n.cpus ? `${n.cores && n.sockets ? n.cores * n.sockets : n.cpus} cores` : ""}`;

  // Proxmox's data in the shared card templates' shapes (cards.js: hostPage, clusterPage, hostTileT, vmPage)
  const pveStore = x => ({ name: x.name, type: x.type, ok: x.up, bad: "unavailable", pct: x.pct, free: Math.max(0, x.total - x.used), cap: x.total, lv: x.lv });
  function nodeFacts(n) {
    const svc = v => !v ? `<span class="sub">unknown</span>` : v.running ? "running" : `<span class="warn-t">stopped</span>`;
    const want = dnsDefaults(), have = n.dns || [];
    const dnsCls = !want.length || !have.length ? "" : have.join(" ") !== want.join(" ") ? ` class="warn-t" title="Your default: ${esc(want.join(", "))}"` : ` class="good" title="Matches your default"`;
    return hostFactsT({ uptime: n.online && n.uptime ? esc(dur(n.uptime)) : "—", ip: esc(n.ip || "—"),
      ntp: n.ntp_name ? `${esc(n.ntp_name)} · ${svc(n.ntp)}` : `<span class="sub">unknown</span>`,
      dns: have.length ? `<span${dnsCls}>${esc(have.join(", "))}</span>` : `<span class="sub">unknown</span>`,
      ssh: !n.ssh ? `<span class="sub">unknown</span>` : n.ssh.running ? `on${n.ssh.enabled ? " · starts with node" : ""}` : "off",
      extra: n.online && n.updates ? [["Updates", updatesTxt(n.updates)]] : [] });
  }
  const ver = v => String(v || "").split("-")[0];
  function updatesTxt(u) {
    if (u.error === "denied") return `<span class="sub" title="Proxmox VE 9 lets Sys.Audit list updates; older versions need Sys.Modify">the token can't list them</span>`;
    if (u.error) return `<span class="sub">${esc(u.error)}</span>`;
    if (!u.count) return `<span class="good">up to date</span>`;
    return `<span class="warn-t">${plural(u.count, "update")}</span>${u.pve ? ` · Proxmox VE ${esc(ver(u.pve[0]))} → ${esc(ver(u.pve[1]))}` : ""}${u.kernel ? " · new kernel" : ""}`;
  }
  // its pending updates, as a VM's Packages section (installed from Proxmox: Updates there)
  function nodePackages(s, n) {
    const u = n.updates;
    if (!n.online || !u || u.error || !u.count) return "";
    const rows = u.pkgs.map(p => `<tr><td>${esc(p.name)}</td><td class="ver">${esc(p.old)} → ${esc(p.new)}</td></tr>`).join("");
    return `<div class="section"><div class="section-head">${secTitle("pkg", "Packages")}<div class="actions">
        <a class="ghost sm tn-open" href="${esc(webUrl(s, "#v1:0:=node%2F" + encodeURIComponent(n.name)))}" target="_blank" rel="noopener" title="Install them from the node's Updates page in Proxmox">Open in Proxmox ↗</a></div></div>
      <details data-key="pk:${esc(nkey(s, n))}"><summary>${plural(u.count, "package")} to update${u.pve ? ` · Proxmox VE ${esc(ver(u.pve[0]))} → ${esc(ver(u.pve[1]))}` : ""}${u.kernel ? " · a new kernel (restart after)" : ""}</summary>
        <div class="pkgs"><table>${rows}</table></div>${u.count > u.pkgs.length ? `<div class="sub">and ${u.count - u.pkgs.length} more</div>` : ""}</details></div>`;
  }
  const hwLine = n => [n.cpu_model ? (n.sockets > 1 ? n.sockets + "× " : "") + n.cpu_model : "", coresTxt(n), n.cpus ? plural(n.cpus, "thread") : ""].filter(Boolean).join(" · ");
  // its network cards (Proxmox doesn't give link speeds or each card's traffic)
  const nicRowsPve = n => (n.nics || []).map(c => {
    const cidr = b => (n.bridges || []).find(x => x.name === b)?.cidr;
    return { name: c.name, down: !c.active, speed: c.active ? (c.type === "bond" ? "bond" : "up") : "down",
      use: c.bridges.length ? c.bridges.map(b => b + (cidr(b) ? " · " + cidr(b) : "")).join(", ") : c.active ? "not in a bridge" : "",
      spark: "", value: "", title: c.name + (c.bridges.length ? " · in " + c.bridges.join(", ") : "") };
  });

  function connCard(s) {
    if (s.ok === false) return `<article class="card vc2 attention">${head(s, PVE_IC(), s.name, s.url, `<span class="badge b-warn">Can't connect</span>`)}
      <div class="tn-note err">${esc(s.error || "")}</div></article>`;
    if (!s.ok) return `<article class="card vc2">${head(s, PVE_IC(), s.name, s.url, "")}<div class="tn-note sub"><span class="spin"></span> Reading…</div></article>`;
    const ns = s.nodes || [], up = ns.filter(n => n.online && n.cpu_pct != null);
    const avg = k => up.length ? up.reduce((a, n) => a + (n[k] || 0), 0) / up.length : null;
    const sr = sumSeries(ns.filter(n => n.online).map(n => nkey(s, n)));
    const memTot = ns.reduce((a, n) => a + (n.mem_total || 0), 0), cores = ns.reduce((a, n) => a + (n.cores && n.sockets ? n.cores * n.sockets : n.cpus || 0), 0);
    const cpuNow = avg("cpu_pct"), memNow = avg("mem_pct"), netNow = lastOf(sr.net);
    const lv = worst(...ns.map(n => nodeLevel(n, s)), ...issuesOf(s).map(i => i.level));
    const nIss = issuesOf(s).length;
    return clusterPage({ lvl: lv === "ok" ? "" : lv, title: esc(s.cluster || s.name), sub: `Proxmox cluster · ${plural(ns.length, "node")} · ${plural((s.guests || []).length, "VM")}`,
      badges: (s.cluster && s.quorate === false ? `<span class="badge b-bad">No quorum</span>` : "")
        + (nIss ? `<span class="badge ${lv === "bad" ? "b-bad" : "b-warn"}">${plural(nIss, "issue")}</span>` : "") + stale(s),
      right: headRight(s), note: accessNote(s),
      nums: [
        cpuNow != null ? { k: "cpu", v: fmtPct(cpuNow), sub: `CPU${cores ? ` · ${cores} cores` : ""}`, lv: level(cpuNow, 80, 95) } : null,
        memNow != null ? { k: "mem", v: fmtPct(memNow), sub: `Memory · ${bytes(memTot)}`, lv: level(memNow, 85, 95) } : null,
        netNow != null ? { k: "net", v: fmtNet(netNow), sub: "Network, all nodes" } : null], series: sr, src: SRC_PVE,
      tilesLabel: "Nodes", tiles: ns.map(n => nodeTile(s, n)), shared: storageRows(s).filter(x => x.shared).map(pveStore) });
  }

  // a node in its cluster's card, as an ESXi host's tile
  function nodeTile(s, n) {
    const lv = nodeLevel(n, s), gs = (s.guests || []).filter(g => g.node === n.name);
    return hostTileT({ lvl: lv === "ok" ? "" : lv, attrs: `data-sv="${esc(nkey(s, n))}" data-m-open="${esc(nkey(s, n))}"`, name: n.name, dot: n.online ? "green" : "red",
      count: `${plural(gs.length, "VM")}${gs.length ? ` · ${gs.filter(g => g.status === "running").length} on` : ""}`,
      badge: n.online ? "" : `<span class="badge b-bad">Offline</span>`,
      cpu: n.online ? n.cpu_pct : null, mem: n.online ? n.mem_pct : null, memTotal: n.mem_total,
      stores: storageRows(s).filter(x => !x.shared && x.node === n.name).map(pveStore), facts: nodeFacts(n),
      series: ser(nkey(s, n)), src: SRC_PVE, nics: [],
      lines: [[hwLine(n), n.cpu_model || ""], [n.pve_version ? `Proxmox VE ${n.pve_version}` : "Proxmox VE"]], issues: [] });
  }

  // the token can't see (everything): say so where the empty cards would be
  const accessNote = s => s.access && !s.access.caps.see ? `<div class="tn-note pve-acc-note">${accessList(s.access, false)}</div>` : "";


  function nodeCard(s, n) {
    const lv = nodeLevel(n, s), gs = (s.guests || []).filter(g => g.node === n.name), sr = ser(nkey(s, n)), netNow = lastOf(sr.net);
    return hostPage({ lvl: lv === "ok" ? "" : lv, icon: SERVER_IC, title: esc(n.name),
      sub: [s.cluster ? `cluster ${s.cluster}` : "standalone", n.pve_version ? `Proxmox VE ${n.pve_version}` : "", `${plural(gs.length, "VM")} · ${gs.filter(g => g.status === "running").length} on`].filter(Boolean).join(" · "),
      badges: (n.online ? "" : `<span class="badge b-bad">Offline</span>`) + stale(s), right: headRight(s), note: accessNote(s),
      top: n.online ? undefined : `<div class="tn-note err">This node is offline: Proxmox can't reach it.</div>`,
      nums: [
        n.cpu_pct != null ? { k: "cpu", v: fmtPct(n.cpu_pct), sub: `CPU${coresTxt(n) ? " · " + coresTxt(n) : ""}`, lv: level(n.cpu_pct, 80, 95) } : null,
        n.mem_pct != null ? { k: "mem", v: fmtPct(n.mem_pct), sub: `Memory · ${bytes(n.mem_total)}`, lv: level(n.mem_pct, 85, 95) } : null,
        netNow != null ? { k: "net", v: fmtNet(netNow), sub: "Network" } : null], series: sr, src: SRC_PVE,
      storeLabel: "Storage", stores: storageRows(s).filter(x => !x.shared && x.node === n.name).map(pveStore), storeNone: "Only shared storage",
      facts: nodeFacts(n), hw: hwLine(n),
      sections: `${nodePackages(s, n)}
      ${BMC.section(n.name)}
      ${nicSection(nicRowsPve(n))}
      ${gs.length ? `<div class="section"><div class="section-head">${secTitle("vm", `VMs on This Node <span class="sub">${gs.length}</span>`)}</div>${guestLines(s, gs)}</div>` : ""}` });
  }

  /* ---------- backups (Proxmox's own backup jobs): the Backups card, At a Glance and each guest's page ---------- */
  // each connection once (a second connection to the same cluster has the same jobs)
  const bkConns = () => live().filter(s => s.ok && !s.duplicate && s.backups);
  function backupJobs() {
    return bkConns().flatMap(s => (s.backups.jobs || []).filter(j => j.enabled).map(j => ({ ...j, where: s.cluster || s.name, key: s.id })));
  }
  // each guest in a job: its level for At a Glance (an alert on it or its job: warn or bad)
  function backupGuests() {
    return bkConns().flatMap(s => {
      const iss = backupIssues(s);
      return (s.backups.jobs || []).filter(j => j.enabled).flatMap(j => j.guests.map(g => {
        const mine = iss.filter(i => i.job === j.id && (i.vmid === String(g.vmid) || (i.vmids || []).includes(String(g.vmid))));
        return { name: g.name, lv: mine.some(i => i.level === "bad") ? "bad" : mine.length ? "warn" : "ok" };
      }));
    });
  }
  const unprotected = () => bkConns().flatMap(s => s.backups.unprotected || []);
  // a guest's own backups, for its page: the newest in each job it's in
  function guestBackup(s, g) {
    const jobs = (s.backups?.jobs || []).filter(j => j.enabled && j.guests.some(x => String(x.vmid) === String(g.vmid)));
    if (!s.backups || s.backups.error) return null;
    if (!jobs.length) return `<span class="warn-t">not in a backup job</span>`;
    const late = new Set(backupIssues(s).filter(i => i.vmid === String(g.vmid) || (i.vmids || []).includes(String(g.vmid))).map(i => i.job));
    return jobs.map(j => { const x = j.guests.find(x => String(x.vmid) === String(g.vmid));
      return `${esc(j.name)} · ${x.last ? `<span${late.has(j.id) ? ' class="warn-t"' : ""}>${esc(ago(x.last))}</span>` : `<span class="warn-t">none yet</span>`}`; }).join(", ");
  }

  // Connect OS: Add VM, filled in from Proxmox (as vCenter's is from vCenter)
  function connectGuest(ref) {
    const { g } = findG(ref);
    if (!g) return;
    const self = (data?.hosts || []).find(h => h.self)?.host || "";
    const domain = self.includes(".") ? self.slice(self.indexOf(".") + 1) : "";
    const hn = (g.hostname || (/^[A-Za-z0-9.-]+$/.test(g.name) ? g.name : "")).toLowerCase();
    const host = hn.includes(".") ? hn : hn && domain ? `${hn}.${domain}` : (g.ips || [])[0] || hn;
    openAdd(null, { host, name: g.name, os: /^w/.test(g.ostype || "") ? "windows" : "linux" });
  }

  function guestCard(s, g) {
    const on = g.status === "running", lv = guestLv(s, g), old = oldSnaps(g), sr = ser(gkey(s, g)), netNow = lastOf(sr.net);
    const b = [];
    if (busyBadge(g)) b.push(busyBadge(g));
    else if (!on) b.push(`<span class="badge ${g.onboot && g.status === "stopped" ? "b-warn" : "b-muted"}">${g.onboot && g.status === "stopped" ? "Stopped" : esc(POWER_TXT[g.status] || g.status)}</span>`);
    if (g.lock) b.push(`<span class="badge b-warn">Locked: ${esc(g.lock)}</span>`);
    if (old.length) b.push(`<span class="badge b-warn" title="${esc(old.map(x => x.name).join(", "))}">Old snapshot</span>`);
    else if (g.snapshots?.length) b.push(`<span class="badge b-muted">${plural(g.snapshots.length, "snapshot")}</span>`);
    const bkIss = backupIssues(s).filter(i => i.vmid === String(g.vmid) || (i.vmids || []).includes(String(g.vmid)));
    if (bkIss.length) b.push(`<span class="badge ${bkIss.some(i => i.level === "bad") ? "b-bad" : "b-warn"}" title="${esc(bkIss.map(i => i.text).join("\n"))}">${bkIss.some(i => i.level === "bad") ? "Backup failed" : /overdue/.test(bkIss[0].text) ? "Backup overdue" : "Not backed up"}</span>`);
    if (on && g.type === "qemu" && g.agent === false) b.push(`<span class="badge b-muted" title="Without the QEMU guest agent, Proxmox can't see its IP addresses">No guest agent</span>`);
    if (stale(s)) b.push(stale(s));
    const sub = [g.hostname || (g.ips || [])[0], osName(g), "on " + g.node, on && g.uptime ? "up " + dur(g.uptime) : ""].filter(Boolean);
    const cls = lv === "bad" ? "down" : lv === "warn" ? "attention" : !on ? "vc-off" : "";
    const ref = `${esc(s.id)}:${g.vmid}`, cpus = g.cores && g.sockets ? g.cores * g.sockets : g.cpus;
    const agentTxt = g.type === "lxc" ? null : g.agent == null ? "—" : !g.agent ? "off" : on ? ((g.ips || []).length ? "running" : `<span class="warn-t">not answering</span>`) : "on";
    return vmPage({ cls, dot: POWER_DOT[g.status] || "poweredOff", dotTitle: `${POWER_TXT[g.status] || g.status} in Proxmox`, name: esc(g.name),
      sub: sub.join(" · "), badges: b.join(""), note: accessNote(s), series: sr, src: SRC_PVE,
      buttons: `${buttons(s, g).replace(/<svg[\s\S]*?<\/svg>/g, "")}
        <button class="sm" data-pve-connect="${ref}"${on && apiOk ? "" : " disabled"} title="${on ? "Set it up on the dashboard (Add VM, filled in from Proxmox) for updates, health and more" : "Start it first"}">Connect OS</button>`,
      nums: on ? [
        g.cpu_pct != null ? { k: "cpu", v: fmtPct(g.cpu_pct), sub: `CPU · ${cpus || 1} ${g.type === "lxc" ? "cores" : "vCPU"}`, lv: level(g.cpu_pct, 80, 95) } : null,
        g.mem_pct != null ? { k: "mem", v: fmtPct(g.mem_pct), sub: `Memory · ${bytes(g.mem_total)}`, lv: level(g.mem_pct, 85, 95) } : null,
        netNow != null ? { k: "net", v: fmtNet(netNow), sub: "Network" } : null] : null,
      facts: `<dl class="facts">
        <dt>Power</dt><dd>${esc(POWER_TXT[g.status] || g.status)}${on && g.uptime ? " · up " + esc(dur(g.uptime)) : ""}${nodeDown(s, g) ? ` <span class="bad-t">· node offline</span>` : ""}</dd>
        <dt>Node</dt><dd>${esc(g.node)}</dd>
        <dt>Guest OS</dt><dd>${esc(osName(g) || "—")}</dd>
        <dt>Hostname</dt><dd>${esc(g.hostname || "—")}</dd>
        <dt>IP</dt><dd>${esc((g.ips || []).join(", ") || "—")}</dd>
        <dt>Size</dt><dd>${cpus || 1} ${g.type === "lxc" ? "cores" : "vCPU"} · ${bytes(g.mem_total)} RAM${g.disk_total ? " · " + bytes(g.disk_total) + " disk" : ""}</dd>
        ${agentTxt != null ? `<dt>Guest agent</dt><dd>${agentTxt}</dd>` : `<dt>Type</dt><dd>LXC container</dd>`}
        <dt>Snapshots</dt><dd${old.length ? ' class="warn-t"' : ""}>${g.snapshots?.length ? [...g.snapshots].reverse().map(sn => `${esc(sn.name)} <span class="sub">(${esc(ago(sn.time))})</span>`).join(", ") : "none"}</dd>
        ${(b => b ? `<dt>Backup</dt><dd>${b}</dd>` : "")(guestBackup(s, g))}
        ${g.onboot == null ? "" : `<dt>Start at boot</dt><dd${!g.onboot || on ? "" : ' class="warn-t"'}>${g.onboot ? "yes" : "no"}</dd>`}
        ${g.tags?.length ? `<dt>Tags</dt><dd>${esc(g.tags.join(", "))}</dd>` : ""}
        ${g.ha ? `<dt>HA</dt><dd>${esc(g.ha)}</dd>` : ""}
      </dl>` });
  }

  function view(key) {
    relink();
    const m = key.match(/^pve:([^:]+)(?::(n):(.+)|:(\d+))?$/);
    if (!m) return null;
    const s = list.find(x => x.id === m[1]);
    if (!s) return null;
    if (m[2]) {
      const n = (s.nodes || []).find(n => n.name === m[3]);
      return n ? `<div class="sv-body sv-vmcard">${nodeCard(s, n)}</div>` : null;
    }
    if (m[4]) {
      const g = (s.guests || []).find(g => String(g.vmid) === m[4]);
      return g ? `<div class="sv-body sv-vmcard">${guestCard(s, g)}</div>` : null;
    }
    return `<div class="sv-body sv-vmcard">${connCard(s)}</div>`;
  }

  /* a Proxmox line on the card of a machine the dashboard connects to */
  function facts_(h) {
    const l = links.get(h.host);
    if (!l) return "";
    const { s, g } = l;
    return `<dt>Proxmox</dt><dd>${kind(g)} ${g.vmid} on <b>${esc(g.node)}</b>${s.cluster ? ` · ${esc(s.cluster)}` : ""}${g.lock ? ` · <span class="warn-t">locked: ${esc(g.lock)}</span>` : ""}</dd>
      <dt>Snapshots</dt><dd>${snapText(g)}</dd>`;
  }
  function snapText(g) {
    const sn = g.snapshots || [];
    if (!sn.length) return "none";
    const d = (Date.now() / 1000 - sn[0].time) / 86400;
    return `<span class="${oldSnaps(g).length ? "warn-t" : ""}">${sn.length} · oldest ${d < 1 ? "today" : Math.floor(d) + "d"} (“${esc(sn[0].name)}”)</span>`;
  }
  const busyBadge = g => g.busy ? `<span class="badge b-info pw-badge"><span class="spin"></span>${esc(BUSY[g.busy.action] || "Working")}</span>`
    : g.error ? `<span class="badge b-bad" title="${esc(g.error.error)}">${esc((ACT[g.error.action] || g.error.action) + " failed")}</span>` : "";
  const BUSY = { start: "Starting", shutdown: "Shutting Down", reboot: "Restarting", stop: "Stopping", take: "Taking Snapshot", delete: "Deleting Snapshot", rollback: "Rolling Back" };
  const ACT = { start: "Start", shutdown: "Shut down", reboot: "Reboot", stop: "Stop", take: "Snapshot", delete: "Snapshot delete", rollback: "Rollback" };
  const can = (s, k) => s.access?.caps?.[k] !== false;
  const buttons = (s, g) => (can(s, "power") ? `<button class="ghost sm" data-pve-power="${esc(s.id)}:${g.vmid}"${apiOk ? "" : " disabled"} title="Start, shut down, reboot or stop, through Proxmox">${fic("power")}Power</button>` : "")
    + (can(s, "snapshots") ? `<button class="ghost sm" data-pve-snaps="${esc(s.id)}:${g.vmid}"${apiOk ? "" : " disabled"} title="Take, roll back or delete snapshots, through Proxmox">${fic("snap")}Snapshots</button>` : "");
  /* for the footer of a machine the dashboard connects to, when it's a Proxmox guest */
  const footButtons = host => { const l = links.get(host); return l ? buttons(l.s, l.g) : ""; };
  const badgeFor = host => { const l = links.get(host); return l ? busyBadge(l.g) : ""; };

  /* ---------- Power and Snapshots (the same dialogs as vCenter's) ---------- */
  const PWX = {
    start:    { label: "Start", sub: "Starts it" },
    reboot:   { label: "Reboot", sub: "Asks the OS to restart (the guest agent or ACPI for a VM)" },
    shutdown: { label: "Shut Down", sub: "Asks the OS to shut down cleanly" },
    stop:     { label: "Stop", sub: "Cuts it off at once, like pulling the plug: unsaved work is lost", hard: true },
  };
  const findG = ref => { const [sid, vmid] = ref.split(":"); const s = list.find(x => x.id === sid); return { s, g: (s?.guests || []).find(g => String(g.vmid) === vmid) }; };
  const shownName = (s, g) => { const h = byGuest.get(gkey(s, g)); return h ? dn(h) : g.name; };
  let busy = false;
  async function powerMenu(ref) {
    const { s, g } = findG(ref);
    if (!g || busy) return;
    const name = shownName(s, g), on = g.status === "running";
    const why = a => (a === "shutdown" || a === "stop") && g.self ? "The dashboard runs in this guest, so nothing here could start it again. Use Proxmox." : "";
    const rows = (on ? ["reboot", "shutdown", "stop"] : ["start"]).map(a => {
      const w = why(a);
      return `<button type="button" class="pw-opt${PWX[a].hard ? " hard" : ""}" data-answer="${a}"${w || g.busy ? ` disabled title="${esc(w || "Wait for the last action to finish")}"` : ""}>
        <b>${PWX[a].label}</b><span>${esc(w || PWX[a].sub)}</span></button>`;
    }).join("");
    const state = [on ? "Running" : g.status === "stopped" ? "Stopped" : g.status, `${kind(g)} ${g.vmid}`, `on ${g.node}`].join(" · ");
    const action = await ask({ title: `Power: ${name}`, ok: null, html: `<p class="sub" style="margin-top:0">${esc(state)}</p>
      ${(s.nodes || []).some(n => n.name === g.node && !n.online) ? `<p class="warn-t">Its node is offline, so Proxmox can't reach it.</p>` : ""}
      ${g.busy ? `<p class="warn-t">${esc(BUSY[g.busy.action] || "An action")} is still running.</p>` : ""}
      <div class="pw-list">${rows}</div>` });
    if (!action || !PWX[action]) return;
    if (action !== "start") {
      const ok = await ask({ title: `${PWX[action].label} ${name}?`, ok: PWX[action].label, danger: action !== "reboot",
        html: `<p>${esc(PWX[action].sub)}.</p>${action === "shutdown" || action === "stop" ? `<p>It stays off until it's started again (here, with Start)${g.onboot ? ", and an alert says it's stopped since it's set to start at boot" : ""}.</p>` : ""}` });
      if (!ok) return;
    }
    busy = true;
    toast(`${PWX[action].label}: ${name}…`);
    try { const r = await api("/api/proxmox/power", { id: s.id, vmid: g.vmid, action }); toast(r.message + "."); }
    catch (e) { toast(e.message, true); }
    finally { busy = false; out.load(); setTimeout(() => out.load(), 6000); setTimeout(() => out.load(), 20000); }
  }
  const snapStamp = () => { const d = new Date(), p = n => String(n).padStart(2, "0");
    return `snap-${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}`; };
  async function snapMenu(ref) {
    const { s, g } = findG(ref);
    if (!g) return;
    const name = shownName(s, g), snaps = [...(g.snapshots || [])].reverse();          // newest first
    const ramOk = g.type === "qemu" && g.status === "running";
    const rows = snaps.length ? snaps.map(sn => `<div class="snap-row"><span class="mo-col"><b>${esc(sn.name)}</b>
        <span class="sub">${esc(ago(sn.time))}${sn.ram ? " · with RAM" : ""}${sn.description ? " · " + esc(sn.description) : ""}</span></span>
        ${can(s, "rollback") ? `<button type="button" class="ghost sm" data-answer="roll:${esc(sn.name)}"${g.busy || g.self ? " disabled" : ""}${g.self ? ` title="The dashboard runs in this guest: roll it back from Proxmox"` : ""}>Roll back</button>` : ""}
        <button type="button" class="ghost sm danger" data-answer="del:${esc(sn.name)}"${g.busy ? " disabled" : ""}>Delete</button></div>`).join("")
      : `<p class="sub" style="margin:0">No snapshots.</p>`;
    const action = await ask({ title: `Snapshots: ${name}`, ok: null, html: `
      ${g.busy ? `<p class="warn-t">${esc(BUSY[g.busy.action] || "An action")}${g.busy.name ? ` “${esc(g.busy.name)}”` : ""}: Proxmox is still working on it.</p>` : ""}
      ${g.error ? `<p class="bad-t">${esc(ACT[g.error.action] || g.error.action)}${g.error.name ? ` “${esc(g.error.name)}”` : ""} failed: ${esc(g.error.error)}</p>` : ""}
      <div class="snap-list">${rows}</div>
      <div class="snap-take">
        <div class="field"><label for="psnap-name">New Snapshot</label><input id="psnap-name" maxlength="40" spellcheck="false" value="${esc(snapStamp())}"></div>
        <div class="field"><label for="psnap-note">Note <span class="sub">(optional)</span></label><input id="psnap-note" maxlength="200" placeholder="what it's for"></div>
        ${ramOk ? `<label class="check"><input type="checkbox" id="psnap-ram"> Include its memory (RAM), so a rollback resumes it running</label>` : `<p class="sub">Letters, digits, - and _ only.</p>`}
        <button type="button" class="primary" data-answer="take"${g.busy ? " disabled" : ""}>Take Snapshot</button>
      </div>` });
    if (!action) return;
    let body;
    if (action === "take") body = { id: s.id, vmid: g.vmid, action: "take", name: $("psnap-name").value.trim(), note: $("psnap-note").value, ram: !!$("psnap-ram")?.checked };
    else if (action.startsWith("del:") || action.startsWith("roll:")) {
      const snap = action.slice(action.indexOf(":") + 1), roll = action.startsWith("roll:");
      const ok = await ask(roll
        ? { title: `Roll ${name} back to “${snap}”?`, ok: "Roll back", danger: true,
            html: `<p>Everything since that snapshot is lost: files, settings and updates. ${g.status === "running" ? "It's stopped first" + (snaps.find(x => x.name === snap)?.ram ? ", then resumes from the snapshot's memory." : ", and stays off until you start it.") : ""}</p>` }
        : { title: `Delete “${snap}”?`, ok: "Delete", danger: true, html: `<p>The snapshot is removed; ${esc(name)} keeps running as it is now.</p>` });
      if (!ok) return;
      body = { id: s.id, vmid: g.vmid, action: roll ? "rollback" : "delete", name: snap };
    } else return;
    toast(`${BUSY[body.action]}: ${name}…`);
    try { const r = await api("/api/proxmox/snapshot", body); toast(r.message + "."); }
    catch (e) { toast(e.message, true); }
    finally { out.load(); setTimeout(() => out.load(), 6000); setTimeout(() => out.load(), 20000); }
  }
  const linkOf = host => links.get(host) || null;

  /* ---------- the Dashboard: a card per cluster or standalone node ---------- */
  function dashCard(card, headFn, M, C) {
    const ss = live().filter(s => s.ok);
    if (!ss.length) return "";
    const ent = new Map(M.entities.map(e => [e.key, e]));
    const R = 32, L = 2 * Math.PI * R;
    const gauge = (label, pct, color) => pct == null ? "" : `<div class="db-gauge" role="img" aria-label="${label} ${Math.round(pct)} percent">
        <svg width="76" height="76" viewBox="0 0 80 80" aria-hidden="true"><circle cx="40" cy="40" r="${R}" fill="none" stroke="#1e2733" stroke-width="7"/>
        <circle cx="40" cy="40" r="${R}" fill="none" stroke="${color}" stroke-width="7" stroke-linecap="round" stroke-dasharray="${(L * Math.min(pct, 100) / 100).toFixed(1)} ${L.toFixed(1)}" transform="rotate(-90 40 40)" style="filter:drop-shadow(0 0 5px ${color})"/></svg>
        <span><b>${Math.round(pct)}%</b><small>${label}</small></span></div>`;
    const nodes = ss.flatMap(s => (s.nodes || []).map(n => {
      const e = ent.get(nkey(s, n)) || { level: nodeLevel(n, s) };
      const nG = (s.guests || []).filter(g => g.node === n.name && g.status === "running").length;
      return `<a class="db-host${n.online ? "" : " dim"}" href="#servers/${encodeURIComponent(nkey(s, n))}">
        <div class="db-host-h"><span class="db-dot" style="--c:${C[e.level] || C.ok}"></span><b>${esc(n.name)}</b>
          <span class="sub">${esc(n.pve_version ? "PVE " + n.pve_version : "")}</span></div>
        <div class="db-gauges">${n.online ? gauge("CPU", n.cpu_pct, "#60a5fa") + gauge("Mem", n.mem_pct, (n.mem_pct ?? 0) >= 85 ? C.warn : "#a78bfa") : `<span class="bad-t">Offline</span>`}</div>
        <div class="db-host-f"><span>${plural(nG, "VM")} on</span><span>${n.online && n.uptime ? "up " + esc(dur(n.uptime)) : ""}</span></div></a>`;
    })).join("");
    const names = ss.map(s => s.cluster || s.name).join(", ");
    const nAll = ss.reduce((a, s) => a + (s.nodes || []).length, 0);
    const ver = ss[0].version;
    // the nodes' load together, as the vCenter card's
    const up = ss.flatMap(s => (s.nodes || []).filter(n => n.online && n.cpu_pct != null));
    const avg = k => up.length ? Math.round(up.reduce((a, n) => a + (n[k] || 0), 0) / up.length) : null;
    return card("db-pve", "Proxmox", `${headFn("pve", "host", "Proxmox", `<span class="db-meta">${esc(names)}${ver ? ` · Proxmox VE ${esc(ver)}` : ""} · ${plural(nAll, "node")}</span>
      ${avg("cpu_pct") != null ? `<span class="db-avg"><b>${avg("cpu_pct")}%</b> CPU · <b>${avg("mem_pct")}%</b> memory</span>` : ""}`)}
      <div class="db-hosts">${nodes}</div>`);
  }
  /* storage rows for the Dashboard and Health */
  const storage = () => live().filter(s => s.ok).flatMap(s => storageRows(s).map(x => ({ name: x.name, where: x.shared ? `${s.cluster || s.name} · shared` : x.node, pct: Math.round(x.pct ?? 0), bad: !x.up, lv: x.lv, key: x.shared ? `pve:${s.id}` : `pve:${s.id}:n:${x.node}` })));
  /* compute for Health: every online node */
  const nodesUp = () => live().filter(s => s.ok).flatMap(s => (s.nodes || []).filter(n => n.online).map(n => ({ ...n, key: nkey(s, n) })));

  /* what the token may do, feature by feature, and what to add for the rest */
  const accessList = (acc, short) => {
    if (!acc) return short ? "" : `<span class="sub">Proxmox didn't say what the token may do.</span>`;
    if (!acc.privs.length) return `<span class="pve-acc bad"><b>The token can't see anything.</b> Give the token itself a role: Datacenter → Permissions → Add → <b>API Token Permission</b>, path <code>/</code>. A token made with Privilege Separation on (the default) gets none of its user's permissions.</span>`;
    const keys = Object.keys(acc.labels);
    if (short && keys.every(k => acc.caps[k])) return "";
    const item = k => `<span class="pve-cap ${acc.caps[k] ? "ok" : "no"}" title="${acc.caps[k] ? "Allowed" : "Needs " + esc(acc.missing[k].join(", "))}">${acc.caps[k] ? "✓" : "✗"} ${esc(acc.labels[k])}${!acc.caps[k] && !short ? ` <span class="sub">needs ${esc(acc.missing[k].join(", "))}</span>` : ""}</span>`;
    const lack = keys.filter(k => !acc.caps[k]);
    return `<span class="pve-acc">${short ? `<span class="sub">Its token can't:</span>${lack.map(k => `<span class="pve-cap no" title="Needs ${esc(acc.missing[k].join(", "))}">${esc(acc.labels[k])}</span>`).join("")}` : keys.map(item).join("")}</span>${lack.length && !short ? `<span class="sub pve-acc-how">To add one, give the role those privileges (Datacenter → Permissions → Roles → edit it), then Test again.</span>` : ""}`;
  };

  /* ---------- Settings → Integrations → Proxmox ---------- */
  async function loadConf() {
    try { const r = await api("/api/proxmox/config"); conf = r.servers; snapDays = r.snapshot_days; } catch { conf = []; }
    renderConf();
  }
  function renderConf() {
    const box = $("pve-list");
    if (!box) return;
    box.innerHTML = conf.length ? conf.map(c => {
      const st = list.find(s => s.id === c.id);
      const what = st?.ok ? (st.cluster ? `cluster ${st.cluster} · ${plural((st.nodes || []).length, "node")}` : `node ${(st.nodes || [])[0]?.name || ""}`) + (st.duplicate ? " · same cluster as another connection" : "") : st?.ok === false ? "can't connect" : "";
      const host = u => u.replace(/^https:\/\//, "").replace(/:8006$/, "");
      // with other nodes' addresses: each one, and which is in use
      const addrs = (st?.addresses || []).length ? `<span class="pve-addrs">${st.addresses.map(a => `<span class="pve-addr${a.using ? " on" : ""}" title="${esc(a.using ? "In use now" : a.ok ? "Answers: used if the one in use stops" : a.ok === null ? "Its node is offline" : a.error || "Doesn't answer")}"><i class="dot ${a.ok ? "ok" : a.ok === null ? "muted" : "warn"}"></i>${esc(host(a.url))}${a.node ? ` <span class="sub">${esc(a.node)}</span>` : ""}${a.using ? ` <span class="pve-in-use">in use</span>` : ""}</span>`).join("")}</span>` : "";
      const urlTxt = c.alt_urls?.length ? `${host(c.url)} + ${plural(c.alt_urls.length, "other node")}` : c.url;
      return `<div class="tn-conf"><span class="tn-conf-ico">${PVE_IC()}</span>
        <span class="tn-conf-t"><b>${esc(c.label || st?.name || c.url)}</b><span class="sub">${esc([urlTxt, what, c.token_id].filter(Boolean).join(" · "))}</span>${addrs}${st?.ok ? accessList(st.access, true) : ""}</span>
        <button class="ghost sm" data-pve-edit="${esc(c.id)}">Edit</button></div>`;
    }).join("") : `<div class="sub" style="font-size:12.5px">No connections yet.</div>`;
    $("pve-add").hidden = conf.length >= 16;
    if (document.activeElement !== $("pve-days")) $("pve-days").value = snapDays;
    const b = $("integ-st-pve");
    if (b) { const n = conf.length; b.className = `badge integ-st ${n ? "b-ok" : "b-muted"}`; b.textContent = n ? plural(n, "connection") : "Not set up"; }
  }
  function form(c) {
    $("pve-form").hidden = false; $("pve-add").hidden = true;
    $("pve-form").dataset.id = c?.id || "";
    $("pve-f-title").textContent = c ? `Edit ${c.label || c.url}` : "Add a Connection";
    $("pve-label").value = c?.label || "";
    $("pve-url").value = c?.url || "";
    $("pve-alt").value = (c?.alt_urls || []).map(u => u.replace(/^https:\/\//, "").replace(/:8006$/, "")).join(", ");
    $("pve-token").value = c?.token_id || "";
    $("pve-secret").value = ""; $("pve-secret").placeholder = c?.has_secret ? "Saved (leave empty to keep it)" : "";
    $("pve-verify").checked = !!c?.verify;
    $("pve-remove").hidden = !c;
    $("pve-msg").className = "sub"; $("pve-msg").textContent = "";
    $("pve-url").focus();
  }
  const fbody = () => ({ id: $("pve-form").dataset.id || null, label: $("pve-label").value.trim(), url: $("pve-url").value.trim(),
    alt_urls: $("pve-alt").value.split(/[\s,;]+/).filter(Boolean), token_id: $("pve-token").value.trim(), secret: $("pve-secret").value.trim(), verify: $("pve-verify").checked });
  function closeForm() { $("pve-form").hidden = true; renderConf(); }
  async function send(testOnly) {
    const btn = $(testOnly ? "pve-test" : "pve-save"), msg = $("pve-msg");
    btn.disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Asking Proxmox…`;
    try {
      const r = await api(testOnly ? "/api/proxmox/test" : "/api/proxmox/save", fbody());
      const line = `Connected to Proxmox VE ${r.version}: ${r.cluster ? `cluster ${r.cluster}, ` : ""}${plural(r.nodes, "node")}, ${r.guests} ${r.guests === 1 ? "VM or container" : "VMs and containers"}.`;
      if (testOnly) { msg.className = "sub good"; msg.innerHTML = esc(line) + `<div class="pve-acc-box">${accessList(r.access, false)}</div>`; }
      else { toast(`${r.server.label || r.cluster || r.server.url} saved.`); await loadConf(); closeForm(); out.load(); }
    } catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; }
    finally { btn.disabled = false; }
  }
  document.addEventListener("change", async e => {
    if (e.target.id !== "pve-days") return;
    try { const r = await api("/api/proxmox/options", { snapshot_days: +e.target.value }); snapDays = r.snapshot_days; toast("Saved."); out.load(); }
    catch (err) { toast(err.message, true); e.target.value = snapDays; }
  });
  document.addEventListener("click", async e => {
    const t = e.target;
    if (t.closest("#pve-add")) return form(null);
    const ed = t.closest("[data-pve-edit]");
    if (ed) return form(conf.find(c => c.id === ed.dataset.pveEdit));
    if (t.closest("#pve-cancel")) return closeForm();
    if (t.closest("#pve-test")) return send(true);
    if (t.closest("#pve-save")) return send(false);
    if (t.closest("#pve-find")) {
      const btn = $("pve-find"), msg = $("pve-msg");
      btn.disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Asking the cluster for its nodes…`;
      try {
        const r = await api("/api/proxmox/discover", fbody());
        const have = new Set($("pve-alt").value.split(/[\s,;]+/).filter(Boolean));
        const add = r.found.map(f => f.url.replace(/^https:\/\//, "").replace(/:8006$/, "")).filter(u => !have.has(u));
        $("pve-alt").value = [...have, ...add].join(", ");
        msg.className = "sub good";
        msg.textContent = r.found.length ? `Found ${r.found.map(f => f.node + (f.online ? "" : " (offline)")).join(", ")}${add.length ? "" : ": already listed"}. Save to keep them.` : "The cluster has no other nodes.";
      } catch (err) { msg.className = "sub warn-t"; msg.textContent = err.message; }
      finally { btn.disabled = false; }
      return;
    }
    if (t.closest("#pve-remove")) {
      const id = $("pve-form").dataset.id, c = conf.find(x => x.id === id);
      if (!await ask({ title: `Remove ${c?.label || c?.url || "this connection"}?`, html: "Its nodes and guests stop showing, and its saved token secret is deleted. The token itself stays in Proxmox until you remove it there.", ok: "Remove", danger: true })) return;
      try { await api("/api/proxmox/remove", { id }); toast("Connection removed."); await loadConf(); closeForm(); out.load(); }
      catch (err) { toast(err.message, true); }
    }
  }, true);      // capture: Settings stops clicks from bubbling up to the page

  const out = {
    summary, view, hostFor, facts: facts_, linkOf, footButtons, badgeFor, dashCard, storage, nodesUp, has: () => list.length > 0, servers: () => list,
    backupJobs, backupGuests, unprotected,
    snapshotDays: () => snapDays, loadConf, renderConf,
    async load() {
      try {
        const r = await api("/api/proxmox");
        snapDays = r.snapshot_days || snapDays;
        const j = JSON.stringify(r.servers.map(s => ({ ...s, checked: 0 })));
        list = r.servers;
        if (j !== seen) { seen = j; relink(); render(); App.changed("proxmox"); renderConf(); }
      } catch {}
    },
    start() { this.load(); clearInterval(timer); timer = setInterval(() => { if (!document.hidden) this.load(); }, 30_000); },
    stop() { clearInterval(timer); },
    click(t) {
      const pw = t.closest("[data-pve-power]");
      if (pw && !pw.disabled) { powerMenu(pw.dataset.pvePower); return true; }
      const sn = t.closest("[data-pve-snaps]");
      if (sn && !sn.disabled) { snapMenu(sn.dataset.pveSnaps); return true; }
      const cn = t.closest("[data-pve-connect]");
      if (cn && !cn.disabled) { connectGuest(cn.dataset.pveConnect); return true; }
      const rc = t.closest("[data-pve-recheck]");
      if (rc) {
        rc.disabled = true; rc.innerHTML = `<span class="spin"></span> Checking`;
        api("/api/proxmox/recheck", {}).then(r => { list = r.servers; seen = ""; relink(); render(); toast("Proxmox checked."); })
          .catch(e => { toast(e.message, true); render(); });
        return true;
      }
      return false;
    },
  };
  return out;
})();
