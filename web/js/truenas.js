/* TrueNAS servers on the Servers tab: each one's page (pools, disks, backups, charts, shares), plus the
   summary the lists and Health use. The server reads them every 2 minutes; set up in
   Settings → Integrations → TrueNAS. */
"use strict";
const TN = (() => {
  let list = [], seen = "", timer = null, conf = [];

  const ICON = `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><ellipse cx="12" cy="5.5" rx="8" ry="2.5"/><path d="M4 5.5v13c0 1.4 3.6 2.5 8 2.5s8-1.1 8-2.5v-13M4 12c0 1.4 3.6 2.5 8 2.5s8-1.1 8-2.5"/></svg>`;
  const name = s => s.label || s.system?.hostname || s.host;
  const pct = p => p.size ? p.used / p.size * 100 : 0;
  const rank = { "": 0, ok: 0, warn: 1, bad: 2 };
  const worst = (...l) => l.reduce((a, b) => rank[b] > rank[a] ? b : a, "");

  function diskLevel(d, s) {
    if (d.errors > 0 || (d.status && !/^(ONLINE|)$/.test(d.status))) return "bad";
    const hdd = d.kind === "HDD", t = d.temp;
    if (t != null && t >= (hdd ? 55 : 75)) return "bad";
    const named = s.alerts.some(a => new RegExp(`\\b${d.name.replace(/[^\w]/g, "")}\\b`).test(a.text));
    if (named || (t != null && t >= (hdd ? 45 : 65))) return "warn";
    return "";
  }
  function poolLevel(p) {
    if (!p.healthy || p.scan?.errors > 0) return "bad";
    const u = pct(p);
    return u >= 90 ? "bad" : u >= 80 ? "warn" : "";
  }
  function facts(s) {
    const pools = s.pools || [], disks = s.disks || [], tasks = (s.tasks || []).filter(t => t.enabled !== false);
    const badPools = pools.filter(p => !p.healthy), fullPools = pools.filter(p => p.healthy && pct(p) >= 80);
    const dl = disks.map(d => [d, diskLevel(d, s)]), watch = dl.filter(x => x[1]);
    const failed = tasks.filter(t => t.state === "bad");
    const level = worst(...pools.map(poolLevel), ...dl.map(x => x[1]), failed.length ? "warn" : "",
      ...(s.alerts || []).map(a => a.level));
    return { pools, disks, dl, watch, tasks, failed, badPools, fullPools, level };
  }
  const bar = (p, lv, w = 90) => `<span class="tn-bar ${lv}" style="width:${w}px"><i style="width:${Math.max(1, Math.min(100, p)).toFixed(1)}%"></i></span>`;
  const when = t => t ? ago(t) : "never";
  const scanText = p => {
    const sc = p.scan;
    if (!sc) return "No scrub yet";
    const fn = sc.function === "RESILVER" ? "Resilver" : "Scrub";
    if (sc.state === "SCANNING") return `<b>${fn} running</b>${sc.pct != null ? ` · ${Math.round(sc.pct)}%` : ""}`;
    return `${fn === "Scrub" ? "Last scrub" : "Last resilver"} <b>${esc(when(sc.end))}</b>${sc.errors ? `, <span class="bad-t">${plural(sc.errors, "error")}</span>` : ", 0 errors"}`;
  };

  function badges(s, f) {
    const b = [];
    if (f.badPools.length) b.push(["bad", `${plural(f.badPools.length, "pool")} ${f.badPools.length === 1 ? f.badPools[0].status.toLowerCase() : "not healthy"}`]);
    else if (f.pools.length) b.push([f.fullPools.length ? "warn" : "ok", f.fullPools.length ? `${plural(f.fullPools.length, "pool")} ≥ 80%` : `${plural(f.pools.length, "pool")} healthy`]);
    if (f.watch.length) b.push([worst(...f.watch.map(x => x[1])), `${plural(f.watch.length, "disk")} to watch`]);
    if (f.failed.length) b.push(["warn", f.failed.length === 1 ? `${f.failed[0].kind} failed` : `${f.failed.length} backup tasks failed`]);
    const al = s.alerts.length;
    if (al) b.push([worst(...s.alerts.map(a => a.level)), plural(al, "alert")]);
    return b.map(([lv, t]) => `<span class="badge b-${lv}">${esc(t)}</span>`).join("");
  }

  /* the card: the same layout as the VM and host cards (icon header, big coloured numbers over one 24-hour
     chart, then sections with coloured icons) */
  function seriesOf(ch) {
    const pts = (rows, f) => (rows || []).map(r => [r[0], f(r)]).filter(p => p[1] != null && isFinite(p[1]));
    return { cpu: { pts: pts(ch?.cpu, r => r[1]) }, net: { pts: pts(ch?.net, r => (r[1] + r[2]) * 8 / 1e6) },
             disk: { pts: pts(ch?.disk, r => r[1] + r[2]) } };
  }
  function page(s, right = "") {
    const f = s.ok ? facts(s) : null;
    const url = `https://${s.host}${s.port !== 443 ? ":" + s.port : ""}/`;
    const where = s.host + (s.port !== 443 ? ":" + s.port : "");
    const sub = [s.system?.version ? `TrueNAS ${s.system.version}` : "TrueNAS", s.ok && s.system?.uptime ? `up ${dur(s.system.uptime)}` : "", where,
      s.checked ? `checked ${ago(s.checked)}` : ""].filter(Boolean).join(" · ");
    const b = s.off ? `<span class="badge b-muted" title="${esc(s.error || "")}">Off</span>`
      : s.ok ? badges(s, f) + (s.stale ? `<span class="badge b-warn" title="${esc(s.stale)}">Last reading failed</span>` : "")
      : s.ok === false ? `<span class="badge b-bad">Can't read it</span>` : "";
    const btns = `<a class="ghost sm tn-open" href="${esc(url)}" target="_blank" rel="noopener">Open TrueNAS ↗</a>${right}
      <button class="ghost sm" data-tn-recheck="${esc(s.id)}">${fic("re")}Recheck</button>`;
    const lvl = s.off ? "" : s.ok ? f.level : s.ok === false ? "bad" : "";
    let inner;
    if (s.off) {
      inner = `<div class="tn-note sub">${s.last_seen ? `Off: last on ${esc(ago(s.last_seen))}. It's read whenever it's on.` : "Off: it hasn't been on since it was added; it's read whenever it's on."}</div>`;
    } else if (s.ok === false) {
      inner = `<div class="tn-note err">${esc(s.error)}</div>`;
    } else if (!s.ok) {
      inner = `<div class="tn-note sub"><span class="spin"></span> Reading…</div>`;
    } else inner = cardBody(s, f);
    return `<article class="card vc2 tn-card ${lvl === "bad" ? "down" : lvl === "warn" ? "attention" : ""}">
      ${vc2Head(ICON, esc(name(s)), sub, b, btns)}${inner}</article>`;
  }

  function cardBody(s, f) {
    const ch = s.charts, sr = seriesOf(ch);
    const last = (rows, c) => rows?.length ? rows[rows.length - 1][c] : null;
    const cpu = last(ch?.cpu, 1), nin = last(ch?.net, 1), nout = last(ch?.net, 2), rd = last(ch?.disk, 1), wr = last(ch?.disk, 2);
    const used = f.pools.reduce((a, p) => a + (p.used || 0), 0), size = f.pools.reduce((a, p) => a + (p.size || 0), 0);
    const alerts = s.alerts.length ? `<div class="tn-alerts ${worst(...s.alerts.map(a => a.level))}">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18h.01"/></svg>
      <div>${s.alerts.map(a => `<div>${esc(a.text)}${a.at ? ` <span class="sub">· ${esc(ago(a.at))}</span>` : ""}</div>`).join("")}</div></div>` : "";
    const top = ch && (sr.cpu.pts.length || sr.net.pts.length || sr.disk.pts.length) ? `<div class="vc2-top">${bigNums([
        cpu != null ? { k: "cpu", v: `${Math.round(cpu)}%`, sub: `CPU${s.system?.cores ? ` · ${plural(s.system.cores, "core")}` : ""}`, lv: cpu >= 95 ? "bad" : cpu >= 80 ? "warn" : "" } : null,
        nin != null ? { k: "net", v: fmtNet((nin + nout) * 8 / 1e6), sub: `Network · ↓ ${fmtNet(nin * 8 / 1e6)} ↑ ${fmtNet(nout * 8 / 1e6)}` } : null,
        rd != null ? { k: "disk", v: `${bytes(rd + wr)}/s`, sub: `Pool disks · read ${bytes(rd)}/s, write ${bytes(wr)}/s` } : null,
        size ? { k: "store", v: `${Math.round(used / size * 100)}%`, sub: `Pools · ${bytes(used)} of ${bytes(size)}` } : null,
      ])}${timeline(sr, "as seen by TrueNAS")}</div>`
      : size ? `<div class="vc2-top">${bigNums([{ k: "store", v: `${Math.round(used / size * 100)}%`, sub: `Pools · ${bytes(used)} of ${bytes(size)}` }])}</div>` : "";
    const pools = f.pools.map(p => {
      const lv = poolLevel(p), u = pct(p);
      const tiles = p.disks.map(n => {
        const d = f.disks.find(x => x.name === n) || { name: n }, dlv = diskLevel(d, s);
        return `<span class="tn-disk ${dlv}" title="${esc([d.name, d.model, d.size ? bytes(d.size) : "", d.status, d.errors ? plural(d.errors, "error") : ""].filter(Boolean).join(" · "))}">
          <span class="mono">${esc(d.name)}</span>${d.temp != null ? `<span class="tn-dt">${Math.round(d.temp)}°</span>` : ""}</span>`;
      }).join("");
      return `<div class="tn-pool ${lv}">
        <div class="tn-pool-h"><b>${esc(p.name)}</b><span class="sub">${esc(p.layout)}${p.disks.length ? ` · ${plural(p.disks.length, "disk")}` : ""}</span>
          <span class="sp"></span><span class="badge b-${p.healthy ? "ok" : "bad"}">${esc(p.status ? p.status[0] + p.status.slice(1).toLowerCase() : "?")}</span></div>
        <div class="tn-pool-u"><span class="tn-pct ${lv}">${u.toFixed(0)}%</span><span><b>${bytes(p.used)}</b> used of ${bytes(p.size)}</span><span class="sp"></span><span class="sub">${bytes(p.free)} free</span></div>
        <div class="tn-pool-bar ${lv}"><i style="width:${Math.max(1, Math.min(100, u)).toFixed(1)}%"></i></div>
        ${tiles ? `<div class="tn-disks">${tiles}</div>` : ""}
        <div class="sub tn-scan"><span>${scanText(p)}</span>${p.scan?.state === "SCANNING" && p.scan.pct != null ? bar(p.scan.pct, "info", 120) : ""}</div>
      </div>`;
    }).join("");
    const tasks = f.tasks.length ? `<div>${secTitle("bk", `Backups and Snapshots <span class="sub">${f.tasks.length}</span>`)}<div class="tn-tbl">${f.tasks.map(t => `
      <div class="tn-task ${t.state === "bad" ? "warn" : ""}"><span class="tn-st ${t.state}">${t.state === "ok" ? "✓" : t.state === "bad" ? "!" : t.state === "running" ? "…" : "–"}</span>
        <span class="tn-t"><b>${esc(t.kind)}</b> <span class="sub">· ${esc([t.name, t.detail].filter(Boolean).join(" · "))}</span>
        ${t.state === "bad" && t.error ? `<span class="tn-err">${esc(t.error)}</span>` : ""}</span>
        <span class="sub">${t.state === "running" ? "running" : esc(when(t.at))}</span></div>`).join("")}</div></div>` : "";
    const disks = f.disks.length ? `<div>${secTitle("temp", `Disks <span class="sub">${f.disks.length}${f.watch.length ? ` · ${f.watch.length} to watch` : ""}</span>`)}<div class="tn-tbl">
      <div class="tn-drow tn-dhead"><span>Disk</span><span>Model</span><span>Size</span><span>Temp</span><span>Pool</span></div>
      ${f.dl.map(([d, lv]) => {
        const why = lv ? (s.alerts.find(a => new RegExp(`\\b${d.name.replace(/[^\w]/g, "")}\\b`).test(a.text))?.text || (d.errors ? plural(d.errors, "error") : d.status !== "ONLINE" && d.status ? d.status : "Running warm")) : "";
        const hot = d.temp != null && d.temp >= (d.kind === "HDD" ? 45 : 65);
        return `<div class="tn-drow ${lv}"><span class="mono" title="${esc(d.name)}">${esc(d.name)}</span><span>${esc(d.model || d.kind || "")}${why ? `<span class="tn-err ${lv}">${esc(why)}</span>` : ""}</span>
          <span>${d.size ? bytes(d.size) : ""}</span><span class="tn-temp ${hot ? lv || "warn" : ""}">${d.temp != null ? Math.round(d.temp) + " °C" : "—"}</span><span class="sub">${esc(d.pool || "not in a pool")}</span></div>`;
      }).join("")}</div></div>` : "";
    const shares = (s.shares || []).length ? `<div class="section"><div class="section-head">${secTitle("share", `Shares <span class="sub">${s.shares.length}</span>`)}</div><div class="tn-shares">${s.shares.map(x =>
      `<span class="tn-share${x.enabled === false ? " off" : ""}"><b>${esc(x.kind)}</b> <span class="sub">${esc(x.kind === "SMB" ? `${x.name} · ${x.path}` : x.path)}${x.enabled === false ? " · off" : ""}</span></span>`).join("")}</div></div>` : "";
    return `${alerts ? `<div class="tn-alert-wrap">${alerts}</div>` : ""}${top}
      ${pools ? `<div class="section"><div class="section-head">${secTitle("disk", `Pools <span class="sub">${f.pools.length}</span>`)}</div><div class="tn-pools">${pools}</div></div>` : ""}
      ${tasks || disks ? `<div class="section tn-cols">${tasks}${disks}</div>` : ""}${shares}`;
  }

  /* for the Servers tab's lists and Health */
  function summary() {
    return list.map(s => {
      if (s.off) return { id: s.id, name: name(s), level: "off", note: s.last_seen ? `Off · last on ${ago(s.last_seen)}` : "Off",
        error: "", pools: [], issues: [] };
      if (!s.ok) return { id: s.id, name: name(s), level: s.ok === false ? "bad" : "", error: s.ok === false ? s.error : "", pools: [], issues: s.ok === false ? [{ level: "warn", what: name(s), text: s.error || "Can't read it" }] : [] };
      const f = facts(s), issues = [];
      f.pools.filter(p => !p.healthy).forEach(p => issues.push({ level: "bad", what: `${p.name} pool ${p.status.toLowerCase()}`, text: p.scan?.state === "SCANNING" ? `${p.scan.function === "RESILVER" ? "resilver" : "scrub"} ${Math.round(p.scan.pct || 0)}%` : "not healthy" }));
      f.pools.filter(p => p.healthy && pct(p) >= 80).forEach(p => issues.push({ level: poolLevel(p), what: `${p.name} pool ${Math.round(pct(p))}% full`, text: `${bytes(p.free)} free` }));
      f.watch.forEach(([d, lv]) => issues.push({ level: lv, what: `Disk ${d.name}`, text: s.alerts.find(a => new RegExp(`\\b${d.name.replace(/[^\w]/g, "")}\\b`).test(a.text))?.text || (d.errors ? plural(d.errors, "error") : d.temp != null ? `${Math.round(d.temp)} °C` : d.status) }));
      f.failed.forEach(t => issues.push({ level: "warn", what: `${t.kind} failed`, text: [t.name, t.error].filter(Boolean).join(" · "), cat: "backup" }));
      s.alerts.filter(a => !f.watch.some(([d]) => new RegExp(`\\b${d.name.replace(/[^\w]/g, "")}\\b`).test(a.text)) && !/cloud sync|replication|snapshot/i.test(a.text))
        .forEach(a => issues.push({ level: a.level, what: "TrueNAS alert", text: a.text }));
      const note = issues[0] ? issues[0].what : "";
      return { id: s.id, name: name(s), level: f.level, note, issues,
        pools: f.pools.map(p => ({ name: p.name, pct: pct(p), lv: poolLevel(p), healthy: p.healthy })) };
    });
  }

  const out = {
    summary, has: () => list.length > 0,
    servers: () => list,
    /* one server's page, for the right side (or a phone page) */
    view(id, right) { const s = list.find(x => x.id === id); return s ? page(s, right) : null; },
    nameOf(id) { const s = list.find(x => x.id === id); return s ? name(s) : id; },
    async load() {
      try {
        const r = await api("/api/truenas");
        const j = JSON.stringify(r.servers.map(s => ({ ...s, checked: 0 })));
        list = r.servers;
        if (j !== seen) { seen = j; render(); App.changed("truenas"); }
      } catch {}
    },
    start() { this.load(); clearInterval(timer); timer = setInterval(() => { if (!document.hidden) this.load(); }, 60_000); },
    stop() { clearInterval(timer); },
    click(t) {
      const rc = t.closest("[data-tn-recheck]");
      if (rc) {
        rc.disabled = true; rc.innerHTML = `<span class="spin"></span> Checking`;
        api("/api/truenas/recheck", {}).then(r => { list = r.servers; seen = ""; render(); toast("TrueNAS checked."); })
          .catch(e => { toast(e.message, true); render(); });
        return true;
      }
      return false;
    },
    loadConf, renderConf,
  };

  /* ---------- Settings → Integrations → TrueNAS: a list of servers, add / edit / remove ---------- */
  async function loadConf() {
    try { conf = (await api("/api/truenas/config")).servers; } catch { conf = []; }
    renderConf();
  }
  function renderConf(editing = null) {
    const box = $("tn-list");
    if (!box) return;
    box.innerHTML = conf.length ? conf.map(c => `<div class="tn-conf">
        <span class="tn-conf-ico">${ICON}</span>
        <span class="tn-conf-t"><b>${esc(c.label || c.host)}</b><span class="sub">${esc([c.label ? c.host : "", c.port !== 443 ? `port ${c.port}` : "", c.username ? `as ${c.username}` : "", c.verify ? "certificate checked" : "", c.often_off ? "often off" : "", c.has_shutdown_key ? "can be shut down" : ""].filter(Boolean).join(" · ") || "API key saved")}</span></span>
        <button class="ghost sm" data-tn-edit="${esc(c.id)}">Edit</button></div>`).join("")
      : `<div class="sub" style="font-size:12.5px">No TrueNAS servers yet.</div>`;
    $("tn-add").hidden = conf.length >= 8;
  }
  function form(c) {
    $("tn-form").hidden = false; $("tn-add").hidden = true;
    $("tn-form").dataset.id = c?.id || "";
    $("tn-f-title").textContent = c ? `Edit ${c.label || c.host}` : "Add a TrueNAS Server";
    $("tn-label").value = c?.label || "";
    $("tn-host").value = c ? c.host + (c.port !== 443 ? ":" + c.port : "") : "";
    $("tn-user").value = c?.username || "";
    $("tn-key").value = ""; $("tn-key").placeholder = c?.has_key ? "Saved (leave empty to keep it)" : "1-AbCd…";
    $("tn-verify").checked = !!c?.verify;
    $("tn-often-off").checked = !!c?.often_off;
    $("tn-s-user").value = c?.shutdown_user || "";
    $("tn-s-key").value = ""; $("tn-s-key").placeholder = c?.has_shutdown_key ? "Saved (leave empty to keep it)" : "";
    $("tn-s-clear").checked = false; $("tn-s-clear-l").hidden = !c?.has_shutdown_key;
    $("tn-sd-state").textContent = c?.has_shutdown_key ? "· key saved" : "(optional)";
    $("tn-sd").open = false;
    $("tn-remove").hidden = !c;
    $("tn-msg").className = "sub"; $("tn-msg").textContent = "";
    $("tn-host").focus();
  }
  const fbody = () => ({ id: $("tn-form").dataset.id || null, label: $("tn-label").value.trim(), host: $("tn-host").value.trim(),
    username: $("tn-user").value.trim(), api_key: $("tn-key").value.trim(), verify: $("tn-verify").checked,
    often_off: $("tn-often-off").checked, shutdown_user: $("tn-s-user").value.trim(), shutdown_key: $("tn-s-key").value.trim(),
    shutdown_clear: $("tn-s-clear").checked });
  function closeForm() { $("tn-form").hidden = true; renderConf(); }
  async function send(testOnly) {
    const btn = $(testOnly ? "tn-test" : "tn-save"), msg = $("tn-msg");
    btn.disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Asking TrueNAS…`;
    try {
      const r = await api(testOnly ? "/api/truenas/test" : "/api/truenas/save", fbody());
      const line = `Connected: ${r.hostname || "TrueNAS"}${r.version ? ` · TrueNAS ${r.version}` : ""} · ${plural(r.pools, "pool")}, ${plural(r.disks, "disk")}${r.alerts ? `, ${plural(r.alerts, "alert")}` : ""}.`;
      if (testOnly) {
        const sd = r.shutdown ? ` Shutdown key: ${r.shutdown}.` : "";
        msg.className = r.shutdown_ok === false ? "sub warn-t" : "sub good"; msg.textContent = line + sd;
      }
      else {
        toast(r.offline ? `${r.server.label || r.server.host} saved. It didn't answer just now, so it's read whenever it's on.`
          : `${r.server.label || r.hostname || r.server.host} saved. It shows on the Servers tab.`);
        await loadConf(); closeForm(); TN.load();
      }
    } catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; }
    finally { btn.disabled = false; }
  }
  document.addEventListener("click", async e => {
    const t = e.target;
    if (t.closest("#tn-add")) return form(null);
    const ed = t.closest("[data-tn-edit]");
    if (ed) return form(conf.find(c => c.id === ed.dataset.tnEdit));
    if (t.closest("#tn-cancel")) return closeForm();
    if (t.closest("#tn-test")) return send(true);
    if (t.closest("#tn-save")) return send(false);
    if (t.closest("#tn-remove")) {
      const id = $("tn-form").dataset.id, b = t.closest("#tn-remove");
      if (b.dataset.sure !== "1") { b.dataset.sure = "1"; b.textContent = "Click again to remove"; setTimeout(() => { b.dataset.sure = ""; b.textContent = "Remove"; }, 4000); return; }
      try { await api("/api/truenas/remove", { id }); toast("TrueNAS server removed."); b.dataset.sure = ""; b.textContent = "Remove"; await loadConf(); closeForm(); TN.load(); }
      catch (err) { toast(err.message, true); }
    }
  }, true);      // capture: Settings stops clicks from bubbling up to the page
  return out;
})();
