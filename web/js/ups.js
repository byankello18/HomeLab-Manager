/* The UPS: its row under Infrastructure and Power card on the Servers tab (servers.js draws those),
   its own page (power flow, 24-hour chart, power events, outlets) and its settings.
   The server reads it over NUT every 15 seconds; set up in Settings → Integrations → UPS. */
"use strict";
const UPS = (() => {
  let timer = null, st = null, conf = null, gid = 0;

  const fmtRun = s => {
    if (s == null) return "—";
    const m = Math.floor(s / 60);
    return m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : m >= 1 ? `${m} min` : `${Math.round(s)} s`;
  };
  const fmtW = w => w == null ? "—" : w >= 1000 ? `${(w / 1000).toFixed(2)} kW` : `${Math.round(w)} W`;
  const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });

  // only the Servers and Monitoring tabs show it; elsewhere skip until one of them opens (it reads again then)
  const shown = () => !document.hidden && ["dashboard", "servers", "monitoring"].includes(App.current().tab?.id) && App.current().page !== "settings";
  async function load() {
    if (st && !shown()) return;
    try { st = await api("/api/ups"); } catch { return; }
    if (typeof svUpsChanged === "function") svUpsChanged();
    App.changed("ups");
  }

  // hover the 24-hour line for the reading at that moment
  let tipIn = null;          // the chart whose reading is showing (the page-wide pointer handler then has nothing to look up)
  document.addEventListener("pointermove", e => {
    const sp = e.target.closest?.("[data-ups-spark]");
    if (tipIn && tipIn !== sp) { tipIn.querySelectorAll(".ups-tip, .ups-cross").forEach(x => x.hidden = true); tipIn = null; }
    if (!sp || !st?.history?.length) return;
    const r = sp.getBoundingClientRect(), f = (e.clientX - r.left) / r.width;
    const now = Date.now() / 1000, t = now - 86400 + f * 86400;
    let best = null;
    for (const p of st.history) if (!best || Math.abs(p[0] - t) < Math.abs(best[0] - t)) best = p;
    if (!best || Math.abs(best[0] - t) > 600) return;
    const tip = sp.querySelector(".ups-tip"), cr = sp.querySelector(".ups-cross");
    const x = ((best[0] - (now - 86400)) / 86400) * r.width;
    cr.hidden = false; cr.style.left = `${x}px`;
    tip.hidden = false; tip.textContent = `${fmtW(best[1])} · ${clock(best[0])}`;
    tip.style.left = `${Math.max(40, Math.min(r.width - 40, x))}px`;
    tipIn = sp;
  });
  document.addEventListener("pointerleave", () => document.querySelectorAll(".ups-tip, .ups-cross").forEach(x => x.hidden = true));

  /* ---------- Settings → Integrations → UPS ---------- */
  async function loadConf() {
    try { conf = await api("/api/ups/config"); } catch { conf = {}; }
    $("ups-host").value = conf.host ? (conf.port && conf.port !== 3493 ? `${conf.host}:${conf.port}` : conf.host) : "";
    $("ups-name").value = conf.name || "";
    $("ups-label").value = conf.label || "";
    if (st?.model) $("ups-label").placeholder = st.model;
    $("ups-user").value = conf.username || "";
    $("ups-pass").value = ""; $("ups-pass").placeholder = conf.has_password ? "Saved (leave empty to keep it)" : "";
    $("ups-remove").hidden = !conf.host;
    $("ups-msg").textContent = "";
  }
  const body = () => ({ host: $("ups-host").value.trim(), name: $("ups-name").value.trim(), label: $("ups-label").value.trim(),
                        username: $("ups-user").value.trim(), password: $("ups-pass").value });
  async function save(testOnly) {
    const btn = $(testOnly ? "ups-test" : "ups-save"), msg = $("ups-msg");
    btn.disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Asking the UPS…`;
    try {
      const r = await api(testOnly ? "/api/ups/test" : "/api/ups/config", body());
      const s = r.summary || {};
      msg.className = "sub good";
      $("ups-label").placeholder = r.model || "";
      msg.textContent = `Connected: ${r.model || r.name}${s.watts != null ? ` · ${s.watts} W` : ""}${s.charge != null ? ` · battery ${Math.round(s.charge)}%` : ""}${s.runtime != null ? ` · ${fmtRun(s.runtime)}` : ""}.`;
      if (!testOnly) { toast("UPS saved. It shows on the Servers tab."); await loadConf(); msg.className = "sub good"; load(); }
    } catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; }
    finally { btn.disabled = false; }
  }
  $("ups-test").addEventListener("click", () => save(true));
  $("ups-save").addEventListener("click", () => save(false));
  $("ups-remove").addEventListener("click", async () => {
    try { await api("/api/ups/remove", {}); await loadConf(); st = null; render(); toast("UPS disconnected."); }   // render(): the Servers tab drops it
    catch (e) { toast(e.message, true); }
  });

  /* ---------- the UPS page on the Servers tab ---------- */
  const PEN = `<svg class="ups-pen" viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/></svg>`;
  const OUT_COLORS = ["#2dd4bf", "#60a5fa", "#a78bfa", "#f472b6", "#a3e635", "#22d3ee", "#818cf8", "#e879f9"];
  const ICON = {
    plug: `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0V8zM12 18v4"/></svg>`,
    plugOff: `<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M9 2v6M15 2v6M6 8h12v4a6 6 0 0 1-12 0V8zM12 18v4M3 3l18 18"/></svg>`,
  };
  // a line between two nodes with dashes that flow toward the load; faster with more power
  function flow(on, tone, speed) {
    const dur = (2.6 - 1.9 * Math.min(1, speed)).toFixed(2);
    const delay = -((Date.now() / 1000) % dur).toFixed(2);      // keeps the motion smooth across refreshes
    // the dashes are a strip that slides (a transform, which the GPU moves without redrawing anything)
    return `<div class="ups-flow ${on ? "on" : "off"} ${tone}" aria-hidden="true"><i class="ups-flow-bg"></i>${on
      ? `<i class="ups-flow-dash"><b style="animation-duration:${dur}s;animation-delay:${delay}s"></b></i>` : ""}</div>`;
  }
  function loadRing(pct, tone) {
    const r = 46, c = 2 * Math.PI * r, arc = .75, p = Math.max(0, Math.min(100, pct ?? 0)) / 100;
    return `<svg class="ups-ring ${tone}" viewBox="0 0 120 120" aria-hidden="true">
      <defs><linearGradient id="ups-ring-g" x1="0" y1="1" x2="1" y2="0"><stop offset="0" class="ups-r1"/><stop offset="1" class="ups-r2"/></linearGradient></defs>
      <circle cx="60" cy="60" r="${r}" class="ups-ring-bg" stroke-dasharray="${(c * arc).toFixed(1)} ${c.toFixed(1)}" transform="rotate(135 60 60)"/>
      <circle cx="60" cy="60" r="${r}" class="ups-ring-fg" stroke="url(#ups-ring-g)" stroke-dasharray="${(c * arc * p).toFixed(1)} ${c.toFixed(1)}" transform="rotate(135 60 60)"/>
    </svg>`;
  }
  function bigBattery(c, charging, tone, onBatt) {
    const pct = c == null ? 0 : Math.max(0, Math.min(100, c));
    const cells = 5, lit = Math.ceil(pct / (100 / cells));
    return `<div class="ups-bbat ${tone}${charging ? " charging" : ""}${onBatt ? " draining" : ""}">
      <div class="ups-bbat-body">${Array.from({ length: cells }, (_, i) => `<i class="${i < lit ? "on" : ""}"></i>`).join("")}
        ${charging ? `<svg class="ups-bbat-bolt" viewBox="0 0 24 24" aria-hidden="true"><path d="M13 2L4 14h7l-1 8 9-12h-7z"/></svg>` : ""}</div>
      <div class="ups-bbat-cap"></div></div>`;
  }
  function chart24(pts, tone, evs = []) {
    const now = Date.now() / 1000, from = now - 86400;
    const p = pts.filter(x => x[0] >= from);
    if (p.length < 2) return `<div class="ups-c24 empty"><span>Collecting the last 24 hours…</span></div>`;
    const W = 1000, H = 100, ws = p.map(x => x[1]);
    const hi = Math.max(...ws), lo = Math.min(...ws), top = hi + Math.max(10, (hi - lo) * .2), bot = Math.max(0, lo - Math.max(10, (hi - lo) * .5));
    const X = t => ((t - from) / 86400) * W, Y = w => H - ((w - bot) / (top - bot || 1)) * H;
    let d = "", kwh = 0, secs = 0;
    p.forEach((x, i) => { const gap = i && x[0] - p[i - 1][0] > 300; d += `${i === 0 || gap ? "M" : "L"}${X(x[0]).toFixed(1)},${Y(x[1]).toFixed(1)}`; });
    for (let i = 1; i < p.length; i++) { const dt = p[i][0] - p[i - 1][0]; if (dt <= 300) { kwh += p[i][1] * dt / 3.6e6; secs += dt; } }
    const avg = secs ? kwh * 3.6e6 / secs : ws.reduce((a, b) => a + b, 0) / ws.length;
    const peak = p.reduce((a, b) => b[1] > a[1] ? b : a);
    const area = `${d}L${X(p[p.length - 1][0]).toFixed(1)},${H}L${X(p[0][0]).toFixed(1)},${H}Z`;
    const last = p[p.length - 1], g = `ups-g-${tone}-${++gid}`;
    const bands = evs.filter(e => (e.end || now) > from).map(e => {
      const a = Math.max(from, e.start), b = e.end || now;
      return `<rect class="ups-band ${e.kind}" x="${X(a).toFixed(1)}" y="0" width="${Math.max(2, X(b) - X(a)).toFixed(1)}" height="${H}"/>`;
    }).join("");
    const ticks = [24, 18, 12, 6].map(h => { const t = now - h * 3600; return `<span style="left:${((t - from) / 86400 * 100).toFixed(2)}%">${clock(t)}</span>`; }).join("");
    return `<div class="ups-big-head"><span class="sv-lbl">Last 24 Hours</span>
        <span class="ups-chips"><span><i>Average</i>${fmtW(avg)}</span><span><i>Peak</i>${fmtW(peak[1])} <em>${clock(peak[0])}</em></span><span><i>Low</i>${fmtW(lo)}</span>${kwh >= .05 ? `<span class="hl"><i>Energy</i>${kwh.toFixed(1)} kWh</span>` : ""}</span></div>
      <div class="ups-c24" data-ups-spark>
      <svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">
        <defs><linearGradient id="${g}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="ups-g1"/><stop offset="1" class="ups-g2"/></linearGradient></defs>
        ${bands}
        <line class="ups-avg" x1="0" x2="${W}" y1="${Y(avg).toFixed(1)}" y2="${Y(avg).toFixed(1)}" vector-effect="non-scaling-stroke"/>
        <path class="ups-area" d="${area}" fill="url(#${g})"/>
        <path class="ups-line" d="${d}" vector-effect="non-scaling-stroke"/>
      </svg>
      <i class="ups-now" style="left:${(X(last[0]) / W * 100).toFixed(2)}%;top:calc(2px + (100% - 22px) * ${(Y(last[1]) / H).toFixed(3)})"></i>
      <div class="ups-cross" hidden></div><div class="ups-tip" hidden></div>
      <div class="ups-ticks">${ticks}<span style="left:100%">now</span></div>
    </div>`;
  }

  /* power events: every time it went on battery, and every time it couldn't be read */
  let evAll = false;
  const when = t => new Date(t * 1000).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const EV_IC = {
    battery: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M13 2L4 14h7l-1 8 9-12h-7z"/></svg>`,
    offline: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M5 12.5a10 10 0 0 1 5-2.6M19 12.5a10 10 0 0 0-2.2-1.5M8.5 16a5 5 0 0 1 7 0M12 20h.01M3 3l18 18"/></svg>`,
  };
  function evSection(evs, onBatt) {
    const now = Date.now() / 1000, d30 = now - 30 * 86400;
    const batt = evs.filter(e => e.kind === "battery"), recent = batt.filter(e => (e.end || now) >= d30);
    const len = e => (e.end || now) - e.start;
    const total = recent.reduce((a, e) => a + len(e), 0), longest = recent.reduce((a, e) => Math.max(a, len(e)), 0);
    const offs30 = evs.filter(e => e.kind === "offline" && (e.end || now) >= d30).length;
    // 30 little day columns, today on the right
    const day0 = new Date(); day0.setHours(0, 0, 0, 0);
    const days = Array.from({ length: 30 }, (_, i) => {
      const a = day0.getTime() / 1000 - (29 - i) * 86400, b = a + 86400;
      const on = evs.filter(e => e.start < b && (e.end || now) > a);
      const secs = on.filter(e => e.kind === "battery").reduce((t, e) => t + Math.min(b, e.end || now) - Math.max(a, e.start), 0);
      const off = on.some(e => e.kind === "offline");
      const lvl = secs <= 0 ? 0 : secs < 300 ? 1 : secs < 1800 ? 2 : 3;
      const label = new Date(a * 1000).toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" });
      const tip = [label, secs > 0 ? `on battery ${dur(secs)}` : off ? "" : "no outages", off ? "couldn't reach the UPS" : ""].filter(Boolean).join(" · ");
      return `<i class="ups-day b${lvl}${off ? " off" : ""}${i === 29 ? " today" : ""}" title="${esc(tip)}"></i>`;
    }).join("");
    const list = [...evs].reverse(), shown = evAll ? list : list.slice(0, 6);
    const row = e => {
      const live = !e.end, L = len(e);
      const what = e.kind === "battery"
        ? [e.start_charge != null && e.min_charge != null ? `battery ${Math.round(e.start_charge)}% → ${Math.round(live ? e.min_charge : (e.end_charge ?? e.min_charge))}%` : "",
           e.peak_w != null ? `peak ${fmtW(e.peak_w)}` : "", e.reason ? esc(e.reason) : ""].filter(Boolean).join(" · ")
        : "Couldn't reach the UPS, so no readings";
      return `<div class="ups-ev ${e.kind}${live ? " live" : ""}">
        <span class="ups-ev-ic">${EV_IC[e.kind]}</span>
        <span class="ups-ev-main"><b>${e.kind === "battery" ? "On battery" : "UPS offline"}</b><span class="sub">${what}</span></span>
        <span class="ups-ev-when">${when(e.start)}${e.end ? ` <em>→ ${clock(e.end)}</em>` : ""}</span>
        <span class="ups-ev-dur">${live ? `<span class="ups-live">now · ${dur(L)}</span>` : (e.approx ? "about " : "") + dur(L)}</span></div>`;
    };
    const chips = recent.length
      ? `<span class="ups-chips"><span class="hl"><i>Outages</i>${recent.length}</span><span><i>On battery</i>${dur(total)}</span><span><i>Longest</i>${dur(longest)}</span>${offs30 ? `<span><i>UPS offline</i>${offs30}×</span>` : ""}</span>`
      : `<span class="ups-chips"><span class="good"><i>Outages</i>none</span>${offs30 ? `<span><i>UPS offline</i>${offs30}×</span>` : ""}</span>`;
    return `<div class="ups-events${onBatt ? " live" : ""}">
      <div class="ups-big-head"><span class="sv-lbl">Power Events</span><span class="sub">last 30 days</span>${chips}</div>
      <div class="ups-days" aria-label="Outages per day, last 30 days">${days}</div>
      <div class="ups-days-axis"><span>${new Date(d30 * 1000 + 86400000).toLocaleDateString([], { month: "short", day: "numeric" })}</span><span>today</span></div>
      ${list.length ? `<div class="ups-evlist">${shown.map(row).join("")}</div>
        ${list.length > 6 ? `<button type="button" class="ghost sm ups-evmore" data-ups-evall>${evAll ? "Show fewer" : `Show all ${list.length}`}</button>` : ""}`
        : `<div class="ups-evnone">No power outages recorded yet. Each time the UPS switches to battery, it'll show up here with how long it lasted and how far the battery dropped.</div>`}
    </div>`;
  }
  document.addEventListener("click", e => {
    if (!e.target.closest("[data-ups-evall]")) return;
    evAll = !evAll;
    if (typeof svUpsChanged === "function") svUpsChanged();
  });

  function detail() {
    if (!st?.configured) return `<div class="empty-state">No UPS set up. Add one in <a href="#settings/integrations">Settings → Integrations → UPS</a>.</div>`;
    if (!st.ok) return `<div class="sv-alert ${st.ok === false ? "warn" : ""}">${st.ok === false ? esc(st.error || "Can't read the UPS") : "Reading…"}</div>`;
    const onBatt = st.status === "battery", low = st.low || (onBatt && st.charge != null && st.charge < 25);
    const tone = low ? "bad" : onBatt || st.overload || st.replace ? "warn" : "ok";
    const loadTone = st.overload || (st.load ?? 0) >= 90 ? "bad" : (st.load ?? 0) >= 75 ? "warn" : "ok";
    const battTone = low ? "bad" : onBatt || st.replace || (st.charge ?? 100) < 50 ? "warn" : "ok";
    const loadPct = st.load ?? (st.watts != null && st.nominal ? st.watts / st.nominal * 100 : null);
    const speed = st.nominal && st.watts != null ? st.watts / st.nominal * 2.5 : .4;
    const outlets = (st.outlets || []).filter(o => o.watts != null || o.name);
    const busy = outlets.filter(o => (o.watts || 0) > 0), idle = outlets.filter(o => !((o.watts || 0) > 0));
    const sum = busy.reduce((a, o) => a + o.watts, 0) || 1, maxO = Math.max(1, ...busy.map(o => o.watts));
    const color = o => OUT_COLORS[(o.n - 1) % OUT_COLORS.length];
    const oname = o => o.name || "Outlet " + o.n;
    const alert = onBatt || st.overload || st.replace ? `<div class="sv-alert ${tone}">${esc([onBatt ? `On battery${st.since ? " for " + ago(st.since).replace(/ ago$/, "") : ""}` : "", st.overload ? "Overloaded" : "", st.replace ? "Replace the battery" : ""].filter(Boolean).join(" · "))}</div>` : "";

    const hero = `<div class="ups-hero ${tone}">
      <div class="ups-node src ${onBatt ? "lost" : ""}">
        <span class="ups-node-ic">${onBatt ? ICON.plugOff : ICON.plug}</span>
        <span class="sv-lbl">Mains</span>
        <b>${onBatt ? "Lost" : st.input_v ? Math.round(st.input_v) + " V" : "On"}</b>
        <span class="sub">${onBatt ? "running on battery" : st.status === "bypass" ? "bypass" : "power in"}</span>
      </div>
      ${flow(!onBatt, "ok", speed)}
      <div class="ups-node core">
        ${bigBattery(st.charge, st.charging, battTone, onBatt)}
        <div class="ups-core-txt"><b class="${battTone}-t">${st.charge == null ? "—" : Math.round(st.charge) + "%"}</b>
          <span class="sub">${st.charging ? "charging" : onBatt ? "draining" : "battery"}</span>
          <span class="ups-run"><i>Runtime</i>${fmtRun(st.runtime)}</span></div>
      </div>
      ${flow(true, onBatt ? "warn" : "ok", speed)}
      <div class="ups-node load">
        <div class="ups-ringwrap ${loadTone}">${loadRing(loadPct, loadTone)}
          <div class="ups-ring-c"><b>${fmtW(st.watts)}</b><span>${loadPct == null ? "" : Math.round(loadPct) + "% load"}</span></div></div>
        <span class="sub">${st.nominal ? `of ${fmtW(st.nominal)}` : "power out"}${st.output_v ? ` · ${Math.round(st.output_v)} V out` : ""}</span>
      </div>
    </div>`;

    const outs = outlets.length ? `<div class="ups-outs">
      <div class="ups-outs-head"><span class="sv-lbl">Outlets</span><span class="sub">${busy.length} drawing power${idle.length ? ` · ${idle.length} idle` : ""}</span><span class="hint">Click a name to rename it</span></div>
      ${busy.length ? `<div class="ups-share">${busy.map(o => `<i style="flex:${o.watts};background:${color(o)}" title="${esc(oname(o))} · ${Math.round(o.watts)} W"></i>`).join("")}</div>` : ""}
      <div class="ups-outlist">${[...busy].sort((a, b) => b.watts - a.watts).map(o => `<div class="ups-out" style="--oc:${color(o)}">
          <span class="ups-out-n">${o.n}</span>${nameCell(o, oname)}
          <span class="ups-out-bar"><i style="width:${(o.watts / maxO * 100).toFixed(1)}%"></i></span>
          <span class="ups-out-w">${Math.round(o.watts)} W</span><span class="ups-out-p">${Math.round(o.watts / sum * 100)}%</span></div>`).join("")}</div>
      ${idle.length ? `<div class="ups-idle">${idle.map(o => `<span><i class="ups-out-n">${o.n}</i>${nameCell(o, oname)} · idle</span>`).join("")}</div>` : ""}
    </div>` : "";

    return `${alert}${hero}<div class="ups-chartbox ${tone}">${chart24(st.history || [], tone, st.events || [])}</div>${evSection(st.events || [], onBatt)}${outs}`;
  }

  /* friendly outlet names: click a name, type, Enter to save (empty = the UPS's own name), Esc to cancel.
     The page redraws every few seconds, so the edit lives in `edit` and is put back after each redraw. */
  let edit = null;            // {n, val, saving}
  function redraw() { if (typeof svUpsChanged === "function") svUpsChanged(); }
  function nameCell(o, oname) {
    if (edit && edit.n === o.n) {
      queueMicrotask(wire);
      return `<b class="ups-oname editing" data-ups-oname="${o.n}"><input class="ups-oinput" maxlength="40" spellcheck="false" autocomplete="off"
        placeholder="${esc(o.ups_name || "Outlet " + o.n)}" value="${esc(edit.val)}" aria-label="Name for outlet ${o.n}"${edit.saving ? " disabled" : ""}></b>`;
    }
    return `<b class="ups-oname" data-ups-oname="${o.n}" title="Rename">${esc(oname(o))}${PEN}</b>`;
  }
  function wire() {
    const inp = document.querySelector(".ups-oinput");
    if (!inp || inp.dataset.wired) return;
    inp.dataset.wired = "1";
    if (document.activeElement !== inp && !edit?.saving) {
      inp.focus();
      const end = inp.value.length; inp.setSelectionRange(edit.fresh ? 0 : end, end); edit.fresh = false;
    }
    inp.addEventListener("input", () => { if (edit) edit.val = inp.value; });
    inp.addEventListener("keydown", ev => {
      if (ev.key === "Enter") { ev.preventDefault(); finish(true); }
      else if (ev.key === "Escape") { ev.preventDefault(); finish(false); }
    });
    // a redraw removes the box; only a real click elsewhere should save
    inp.addEventListener("blur", () => setTimeout(() => { if (inp.isConnected) finish(true); }, 0));
  }
  async function finish(save) {
    const cur = edit;
    if (!cur || cur.saving) return;
    const o = (st?.outlets || []).find(x => x.n === cur.n), val = cur.val.trim();
    if (!save || !o || val === (o.custom ? o.name : "")) { edit = null; redraw(); return; }
    cur.saving = true; redraw();
    try { st = await api("/api/ups/outlet", { n: cur.n, name: val }); }
    catch (err) { toast(err.message || "Couldn't rename the outlet", true); }
    if (edit === cur) edit = null;
    redraw();
  }
  document.addEventListener("click", e => {
    const t = e.target.closest("[data-ups-oname]");
    if (!t || t.classList.contains("editing")) return;
    const n = +t.dataset.upsOname, o = (st?.outlets || []).find(x => x.n === n);
    if (!o) return;
    if (edit) finish(true);
    edit = { n, val: o.custom ? o.name : "", fresh: true };
    redraw();
  });

  return {
    get: () => st,
    detail, fmtW, fmtRun,
    start() { load(); clearInterval(timer); timer = setInterval(load, 15_000); },
    stop() { clearInterval(timer); },
    refresh: load,
    loadConf,
  };
})();
