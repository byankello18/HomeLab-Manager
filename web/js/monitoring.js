/* HomeLab Manager: the Monitoring tab. Alerts (what's open, the rules, the phones and
   browsers they go to, and what was sent) and the shutdown plan (shut things down in stages as the
   UPS battery drains). The server does the watching (server/monitor.py, server/powerplan.py);
   this page shows it and edits the settings. */
"use strict";
(() => {
  let mon = null, plan = null, opts = null, optsErr = "", hist = null, draft = null, dirty = false, editing = false, rulesDirty = false, timer = null, myDevice = undefined;
  const PAGES = [["ov", "Overview"], ["rules", "Alert Rules"], ["devices", "Connected Devices"], ["weekly", "Weekly Summary"], ["plan", "Shutdown Plan"], ["history", "History"]];
  const CAT = {
    vm: ["VMs", "unreachable, failed services, unhealthy containers, vCenter alarms", "vm"],
    web: ["Websites", "an Apps tab link stops answering or shows a server error", "dns"],
    backup: ["Backups", "a Veeam job or VM failed, a VM overdue, TrueNAS backup tasks", "backup"],
    ups: ["UPS", "on battery, battery low, overloaded, replace the battery", "power"],
    storage: ["Storage", "disks, datastores and pools filling up, TrueNAS alerts, old snapshots", "storage"],
    host: ["ESXi Hosts", "disconnected, hardware sensors, vCenter alarms, vCenter unreachable", "host"],
    hw: ["Server Hardware", "temperatures past their limits, fans and power supplies failing (IPMI, iDRAC)", "hw"],
    updates: ["Updates", "updates waiting (security updates are serious), reboots needed", "vm"],
    settings: ["Settings", "a VM's time, DNS or NTP differ from your defaults", "dns"],
    remote: ["Remote Access", "Tailscale logged out or disconnected, its login expiring", "net"],
    plan: ["Shutdown Plan", "every step it takes, and the dry runs", "power"],
  };
  let moFilter = "";   // Overview: "" all, "bad" serious only, "warn" attention only
  const MODE = [["off", "Off"], ["serious", "Serious only"], ["all", "Everything"]];
  const STOP = { guest_off: "Shut down, then power off if still running", guest: "Shut down only (never force)", off: "Power off at once" };
  const page = () => { const p = location.hash.split("/")[1] || "ov"; return PAGES.some(x => x[0] === p) ? p : "ov"; };
  const go = p => { rulesDirty = false; history.replaceState(null, "", "#monitoring" + (p === "ov" ? "" : "/" + p)); render(); load(); };
  const ic = (c, s = 14) => svIcon(c, s);
  const BELL = '<path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9M10.3 21a1.94 1.94 0 0 0 3.4 0"/>';
  const bell = (s = 14) => `<svg width="${s}" height="${s}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${BELL}</svg>`;
  const lvDot = l => `<span class="sdot ${l === "bad" ? "bad" : l === "warn" ? "warn" : l === "ok" ? "ok" : "off"}"></span>`;
  const clock = t => new Date(t * 1000).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });

  async function load() {
    clearTimeout(timer);
    const p = page();
    try {
      mon = await api("/api/monitoring");
      if (p === "plan" || p === "ov") plan = await api("/api/plan");
      if (p === "history") hist = (await api("/api/alerts/history")).history;
      // never checked, or not in the last 10 minutes (the vCenter settings changing clears them): check now
      if (p === "plan" && plan && Date.now() / 1000 - (plan.checks_at || 0) > 600 && !load.checking) {
        load.checking = true;
        api("/api/plan/checks", {}).then(r => { plan = r; if (!dirty) render(); }).catch(() => {}).finally(() => { load.checking = false; });
      }
      if (p === "plan" && !opts && !optsErr) {
        try { opts = await api("/api/plan/options"); } catch (e) { optsErr = e.message; }
      }
      if (p === "devices" && myDevice === undefined) await findMine();
      if (p === "weekly" && !MAIL.get()) await MAIL.load();
    } catch (e) { if (!mon) $("mo-main").innerHTML = `<div class="empty-state">Couldn't load monitoring (${esc(e.message)})</div>`; }
    badge();
    if (App.current().tab?.id === "monitoring") {
      // don't redraw under someone editing: unsaved plan or rules, or a field they're in
      const a = document.activeElement, inField = /^(INPUT|SELECT|TEXTAREA)$/.test(a?.tagName) && $("mo-main").contains(a);
      if (!((p === "plan" && dirty) || (p === "rules" && rulesDirty) || inField)) render();
      const busy = plan?.run?.active || plan?.dry?.active || plan?.hand?.active;
      timer = setTimeout(load, busy ? 3000 : 15000);
    }
  }

  // from the other tabs, just the badge's numbers (the whole Monitoring state only while it's open)
  function pollBadge() { api("/api/monitoring/badge").then(showBadge).catch(() => {}); }
  function badge() {
    if (!mon) return;
    const open = (mon.open || []).filter(a => a.alerting);
    showBadge({ n: open.length, bad: open.some(a => a.level === "bad"), plan_active: !!mon.plan?.active });
  }
  function showBadge({ n, bad, plan_active }) {
    const btn = document.querySelector('[data-apptab="monitoring"]');
    if (!btn) return;
    let b = btn.querySelector(".tab-badge");
    n += plan_active ? 1 : 0;
    if (!n) { b?.remove(); return; }
    if (!b) { b = document.createElement("span"); btn.appendChild(b); }
    b.className = `tab-badge ${bad || plan_active ? "bad" : "warn"}`;
    b.textContent = n;
  }

  /* ---------- the side menu ---------- */
  function side(p) {
    const open = (mon?.open || []).filter(a => a.alerting);
    const worst = open.some(a => a.level === "bad") ? "bad" : open.length ? "warn" : "";
    const on = mon ? Object.values(mon.conf.rules).filter(x => x !== "off").length : 0;
    const pl = mon?.plan || {};
    const item = (k, icon, name, note, lv = "") => `<button type="button" class="sv-unit ${lv}${p === k ? " on" : ""}" data-mo-page="${k}">
      <span class="sv-u-h">${icon}<b>${name}</b><span class="sp"></span><span class="sv-note ${lv}">${esc(note)}</span></span></button>`;
    return `<aside class="mo-side">
      ${item("ov", `<span class="sv-hd-ic">${ic("health", 16)}</span>`, "Overview", open.length ? plural(open.length, "open alert") : "All quiet", worst)}
      <div class="sv-head"><span class="sv-lbl">Alerts</span></div>
      ${item("rules", `<span class="sv-ic attn">${bell()}</span>`, "Alert Rules", `${on} of ${Object.keys(CAT).length} on`)}
      ${item("devices", `<span class="sv-ic net">${ic("net")}</span>`, "Connected Devices", mon ? plural(mon.devices.length, "device") : "", mon && !mon.devices.length ? "warn" : "")}
      ${item("weekly", `<span class="sv-ic web">${svIcon("mail", 16)}</span>`, "Weekly Summary", !MAIL.get() ? "" : !MAIL.get().smtp ? "Email not set up" : MAIL.get().weekly.on ? `${MAIL.get().weekly.day} ${fmtTime(MAIL.get().weekly.time)}` : "Off", MAIL.get()?.last_error ? "warn" : "")}
      <div class="sv-head"><span class="sv-lbl">Power</span></div>
      ${item("plan", `<span class="sv-ic power">${ic("power")}</span>`, "Shutdown Plan", pl.active ? "Running" : pl.armed ? "Armed" : pl.stages?.length ? "Not armed" : "Not set up", pl.active ? "bad" : "")}
      <div class="sv-head"><span class="sv-lbl">Record</span></div>
      ${item("history", `<span class="sv-ic backup">${ic("backup")}</span>`, "History", "")}
    </aside>`;
  }
  const head = (t, meta, dot, extra = "") => `<div class="sv-vhead"><span class="sdot ${dot}"></span><span class="sv-vt"><b>${t}</b><span>${meta}</span></span><span class="sp"></span>${extra}</div>`;

  /* ---------- Weekly Summary: the email, when it goes, and a preview of this week's ---------- */
  let preview = null;
  const fmtTime = t => { const [h, m] = t.split(":").map(Number); return `${h % 12 || 12}${m ? ":" + String(m).padStart(2, "0") : ""} ${h < 12 ? "AM" : "PM"}`; };
  function weeklyPage() {
    const m = MAIL.get(), w = m?.weekly || {}, set = !!m?.smtp;
    const days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"], full = { Mon: "Monday", Tue: "Tuesday", Wed: "Wednesday", Thu: "Thursday", Fri: "Friday", Sat: "Saturday", Sun: "Sunday" };
    const times = Array.from({ length: 48 }, (_, i) => `${String(i >> 1).padStart(2, "0")}:${i % 2 ? "30" : "00"}`);
    const status = !set ? "" : m.last_error ? `<div class="tn-alerts warn"><div>The last one couldn't be sent: ${esc(m.last_error)}</div></div>`
      : `<div class="sub">${w.on && m.next ? `Next one: ${esc(new Date(m.next * 1000).toLocaleString([], { weekday: "long", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }))}` : "It's off."}${m.last_sent ? ` · last sent ${esc(ago(m.last_sent))}` : ""}</div>`;
    return `${head("Weekly Summary", "an email once a week: what happened, what changed and what's coming", w.on && set ? "ok" : "",
      `<label class="mo-armed wk-toggle"><span class="sub">${w.on && set ? "On" : "Off"}</span><input type="checkbox" class="mo-switch big" id="wk-on" aria-label="Send the weekly summary"${w.on ? " checked" : ""}${set ? "" : " disabled"}></label>`)}
    <div class="sv-body">
      ${!set ? `<div class="tn-alerts warn"><div>Set up the mail server first, in <a href="#settings/integrations">Settings → Integrations → Email</a>.</div></div>` : ""}
      <div class="integ">
        <div class="wk-grid">
          <div class="field"><label for="wk-day">Day</label><select id="wk-day"${set ? "" : " disabled"}>${days.map(d => `<option value="${d}"${d === w.day ? " selected" : ""}>${full[d]}</option>`).join("")}</select></div>
          <div class="field"><label for="wk-time">Time</label><select id="wk-time"${set ? "" : " disabled"}>${times.map(t => `<option value="${t}"${t === w.time ? " selected" : ""}>${fmtTime(t)}</option>`).join("")}</select></div>
        <div class="field"><label for="wk-mode">Light or dark</label><select id="wk-mode"${set ? "" : " disabled"}>
          <option value="auto"${w.mode === "auto" ? " selected" : ""}>Match my mail app</option><option value="light"${w.mode === "light" ? " selected" : ""}>Always light</option><option value="dark"${w.mode === "dark" ? " selected" : ""}>Always dark</option></select></div>
        </div>
        <div class="note" style="margin:6px 0 10px">It uses the dashboard's theme (Settings → Appearance), and covers the 7 days before it's sent. A section with nothing to say is left out: a quiet week is a short email.</div>
        ${status}
        <div class="form-actions" style="margin-top:12px"><button id="wk-preview">${preview ? "Refresh the preview" : "Preview this week's"}</button>${set ? `<button id="wk-send">Send it now</button>` : ""}</div>
      </div>
      ${preview ? `<div class="wk-prev"><div class="wk-subj"><span class="sub">Subject</span> <b>${esc(preview.subject)}</b></div><iframe id="wk-frame" title="Preview of the weekly summary" sandbox="allow-same-origin"></iframe></div>` : ""}
    </div>`;
  }
  function showPreview() {
    const f = $("wk-frame");
    if (!f || !preview) return;
    f.srcdoc = preview.html;
    f.onload = () => { try { f.style.height = f.contentDocument.documentElement.scrollHeight + "px"; } catch {} };
  }
  async function loadPreview(btn) {
    btn.disabled = true; btn.innerHTML = `<span class="spin"></span> Building it`;
    try { preview = await api(`/api/mail/preview?mode=${encodeURIComponent(MAIL.get()?.weekly?.mode || "auto")}`); render(); }
    catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = "Preview this week's"; }
  }
  async function saveWeekly() {
    const b = { on: $("wk-on").checked, day: $("wk-day").value, time: $("wk-time").value, mode: $("wk-mode").value };
    try { await api("/api/mail/weekly", b); await MAIL.load(); toast(b.on ? "Weekly summary on." : "Weekly summary off."); render(); }
    catch (e) { toast(e.message, true); await MAIL.load(); render(); }
  }

  /* ---------- Overview ---------- */
  function overview() {
    const open = mon.open || [], al = open.filter(a => a.alerting), pl = mon.plan || {};
    const on = Object.values(mon.conf.rules).filter(x => x !== "off").length;
    const q = mon.conf.quiet;
    const lastOk = Math.max(0, ...mon.devices.map(d => d.last_ok || 0));
    const status = a => !a.alerting ? "no alert (rule)" : a.sent ? `sent ${ago(a.sent)}` : a.held ? "held for quiet hours"
      : a.baseline ? "was open before alerts started" : `sends in ${Math.max(0, Math.ceil((a.first + mon.conf.wait_min * 60 - Date.now() / 1000) / 60))} min`;
    const firstStage = pl.stages?.[0];
    const openRow = a => {
      const tag = a.url ? "a" : "div", st = a.alerting && a.sent ? "" : status(a);
      return `<${tag} class="mo-al ${a.level === "bad" ? "bad" : "warn"}"${a.url ? ` href="${esc(a.url)}"` : ""}>
        <span class="mo-al-t"><b>${esc(a.title)}</b><span>${esc(a.text)}</span></span>
        <span class="mo-al-m"><span>${a.first ? `for ${esc(dur(Date.now() / 1000 - a.first))}` : ""}</span>${st ? `<span class="sub">${esc(st)}</span>` : ""}</span>
        ${a.url ? `<span class="sv-chev">›</span>` : ""}</${tag}>`;
    };
    // open alerts, grouped by kind (Websites, Storage…), serious first; the two count tiles filter them
    const nBad = al.filter(a => a.level === "bad").length, nWarn = al.length - nBad;
    if (moFilter === "bad" && !nBad || moFilter === "warn" && !nWarn) moFilter = "";
    const shown = al.filter(a => !moFilter || (moFilter === "bad") === (a.level === "bad"));
    const groups = {};
    shown.forEach(a => (groups[CAT[a.cat] ? a.cat : "other"] ||= []).push(a));
    const gl = Object.entries(groups).map(([k, list]) => {
      list.sort((x, y) => (y.level === "bad") - (x.level === "bad") || (y.first || 0) - (x.first || 0));
      return { k, list, bad: list.filter(a => a.level === "bad").length };
    }).sort((x, y) => (y.bad > 0) - (x.bad > 0) || y.list.length - x.list.length);
    const group = g => {
      const [name, , icon] = CAT[g.k] || ["Other", "", "health"], w = g.list.length - g.bad;
      return `<details class="mo-grp" data-key="mo-g:${g.k}"${detailsOpen("mo-g:" + g.k, true)}><summary>
        <span class="sv-ic ${icon}">${ic(icon, 14)}</span><b>${name}</b>
        ${g.bad ? `<span class="mo-cnt bad">${g.bad} serious</span>` : ""}${w ? `<span class="mo-cnt warn">${w} attention</span>` : ""}
        <span class="sp"></span><span class="mo-caret"></span></summary>
        <div class="mo-als">${g.list.map(openRow).join("")}</div></details>`;
    };
    const fTile = (k, n, label, lv) => `<button type="button" class="mo-tile mo-ft ${lv}${moFilter === k ? " on" : ""}" data-mo-filter="${k}"${n ? "" : " disabled"}>
      <span class="mo-tl">${lvDot(n ? lv : "ok")}${label}</span><b>${n || "None"}</b><span class="sub">${moFilter === k ? "showing only these · tap again for all" : n ? "tap to show only these" : "nothing open"}</span></button>`;
    const planLine = pl.active ? `<span class="badge b-bad">Running</span><span>On battery · lowest ${pl.run?.lowest ?? "?"}%</span><span class="sp"></span><button class="sm" data-mo-page="plan">Open</button>`
      : pl.stages?.length ? `<span class="badge ${pl.armed ? "b-ok" : "b-muted"}">${pl.armed ? "Armed" : "Not armed"}</span><span>${plural(pl.stages.length, "stage")}: <b>${pl.stages.map(s => s.on_batt ? "on battery" : s.pct + "%").join(" · ")}</b></span><span class="sp"></span><span class="sub">${pl.last ? `last ${pl.last.dry ? "dry run" : pl.last.hand ? "run by hand" : "run"} ${ago(pl.last.ended || pl.last.started)}` : "never run"}</span>`
      : `<span class="sub">No shutdown plan yet.</span><span class="sp"></span><button class="sm" data-mo-page="plan">Set one up</button>`;
    return `${head("Monitoring", `alerts and the shutdown plan · checked ${mon.checked ? ago(mon.checked) : "soon"}`, al.some(a => a.level === "bad") ? "bad" : al.length ? "warn" : "ok")}
    <div class="sv-body">
      <div class="mo-tiles mo-tiles4">
        ${fTile("bad", nBad, "Serious", "bad")}
        ${fTile("warn", nWarn, "Need Attention", "warn")}
        <div class="mo-tile"><span class="mo-tl">${lvDot(mon.devices.length ? "ok" : "warn")}Delivery</span><b>${mon.devices.length ? plural(mon.devices.length, "device") : "No devices"}</b><span class="sub">${mon.devices.length ? (lastOk ? `last alert delivered ${ago(lastOk)}` : "nothing sent yet") : "add your phone in Connected devices"}</span></div>
        <div class="mo-tile"><span class="mo-tl">${lvDot(pl.active ? "bad" : pl.armed ? "ok" : "")}Shutdown Plan</span><b>${pl.active ? "Running" : pl.armed ? "Armed" : pl.stages?.length ? "Not armed" : "Not set up"}</b><span class="sub">${firstStage ? `first stage ${firstStage.on_batt ? "as soon as it's on battery" : `at ${firstStage.pct}%`}` : "shuts things down as the UPS battery drains"}</span></div>
      </div>
      ${mon.push ? "" : `<div class="tn-alerts warn"><b>Phone alerts need python3-cryptography</b> on the dashboard's VM. Upgrading (or running the installer again) adds it.</div>`}
      <div><div class="tn-h">Open Alerts · ${moFilter ? `${shown.length} of ${al.length}` : al.length}<span class="sub mo-rules">${on} of ${Object.keys(CAT).length} rules on${q.on ? ` · quiet ${esc(q.from)}–${esc(q.to)}${mon.quiet_now ? " (now)" : ""}` : ""}</span></div>
        ${al.length ? `<div class="mo-grps">${gl.map(group).join("")}</div>`
        : `<div class="mo-allok">${lvDot("ok")}<span>${open.length ? "Nothing your rules alert on." : "Nothing's wrong right now."}</span></div>`}
        ${open.length > al.length ? `<details class="mo-quiet" data-key="mo-quiet"${detailsOpen("mo-quiet", false)}><summary>${plural(open.length - al.length, "more problem")} your rules don't alert on</summary>
          <div class="mo-list">${open.filter(a => !a.alerting).map(openRow).join("")}</div></details>` : ""}</div>
      <div><div class="tn-h">Shutdown Plan</div><div class="mo-list"><div class="mo-row">${planLine}</div></div></div>
      <div><div class="tn-h">Recent Alerts</div>${recent(6)}</div>
    </div>`;
  }
  function recent(n) {
    const h = (mon.recent || []);
    return h.length ? `<div class="mo-list">${h.slice(0, n).map(histRow).join("")}</div>` : `<div class="sub">No alerts sent yet.</div>`;
  }
  function histRow(e) {
    const kind = { problem: "", reminder: "reminder", worse: "worse", resolved: "resolved", test: "test", held: "held", digest: "", plan: "" }[e.kind] ?? "";
    const del = e.note ? e.note : e.sent ? (e.failed?.length ? `sent to ${e.sent}, ${e.failed.length} failed` : `sent to ${plural(e.sent, "device")}`)
      : e.failed?.length ? `not delivered: ${e.failed[0][1]}` : "no devices";
    return `<div class="mo-row">${lvDot(e.kind === "resolved" ? "ok" : e.level)}<b>${esc(e.title)}</b><span class="sub mo-trunc">${esc(e.text || "")}</span>
      ${kind ? `<span class="badge b-muted">${kind}</span>` : ""}<span class="sp"></span><span class="sub" title="${esc(del)}">${esc(del)} · ${esc(clock(e.t))}</span></div>`;
  }

  /* ---------- Alert rules ---------- */
  function rules() {
    const c = mon.conf;
    const row = k => `<div class="mo-row"><span class="sv-ic ${CAT[k][2] === "vm" ? "vm" : CAT[k][2]}">${ic(CAT[k][2], 13)}</span><span class="mo-col"><b>${CAT[k][0]}</b><span class="sub">${CAT[k][1]}</span></span><span class="sp"></span>
      <span class="mo-seg" role="radiogroup" aria-label="${CAT[k][0]}">${MODE.map(([v, l]) => `<button type="button" role="radio" aria-checked="${c.rules[k] === v}" class="${c.rules[k] === v ? "on" : ""}" data-mo-rule="${k}" data-v="${v}">${l}</button>`).join("")}</span></div>`;
    return `${head("Alert Rules", "what sends an alert, from what the Servers tab already watches", "")}
    <div class="sv-body">
      <div class="mo-list">${(mon.cats || Object.keys(CAT)).filter(k => CAT[k]).map(row).join("")}</div>
      <div class="sub mo-foot">Serious only = red. Everything = orange too.</div>
      <div class="mo-two">
        <div><div class="tn-h">Timing</div><div class="mo-list">
          <div class="mo-row"><label for="mo-wait">Wait before sending</label><span class="sp"></span><input id="mo-wait" type="number" min="0" max="120" value="${c.wait_min}" class="mo-num"> <span class="sub">min</span></div>
          <div class="mo-row"><label for="mo-remind">Remind while it's still open</label><span class="sp"></span><input id="mo-remind" type="number" min="0" max="168" value="${c.remind_h}" class="mo-num"> <span class="sub">hours</span></div>
          <div class="mo-row"><label for="mo-resolved">Say when it's back to normal</label><span class="sp"></span><input id="mo-resolved" type="checkbox" class="mo-switch"${c.resolved ? " checked" : ""}></div>
        </div><div class="sub mo-foot">The wait skips blips, like a VM rebooting after its updates. UPS and shutdown plan alerts never wait. 0 hours: no reminders.</div></div>
        <div><div class="tn-h">Quiet Hours</div><div class="mo-list">
          <div class="mo-row"><label for="mo-q-on">Hold alerts at night</label><span class="sp"></span><input id="mo-q-on" type="checkbox" class="mo-switch"${c.quiet.on ? " checked" : ""}></div>
          <div class="mo-row"><label for="mo-q-from">From</label><span class="sp"></span><input id="mo-q-from" type="time" value="${esc(c.quiet.from)}"></div>
          <div class="mo-row"><label for="mo-q-to">To</label><span class="sp"></span><input id="mo-q-to" type="time" value="${esc(c.quiet.to)}"></div>
          <div class="mo-row"><label for="mo-q-red">Red still comes through</label><span class="sp"></span><input id="mo-q-red" type="checkbox" class="mo-switch"${c.quiet.red ? " checked" : ""}></div>
        </div><div class="sub mo-foot">Held alerts arrive together when quiet hours end. UPS and shutdown plan alerts always come through.</div></div>
      </div>
      <div class="sub" id="mo-rules-msg"></div>
      <div class="form-actions"><button id="mo-test">Send a test alert</button><button class="primary" id="mo-rules-save">Save</button></div>
    </div>`;
  }
  async function saveRules() {
    const msg = $("mo-rules-msg"), btn = $("mo-rules-save");
    const rulesNow = {};
    document.querySelectorAll("[data-mo-rule].on").forEach(b => { rulesNow[b.dataset.moRule] = b.dataset.v; });
    btn.disabled = true;
    try {
      mon = Object.assign(mon, await api("/api/alerts/rules", { rules: rulesNow, wait_min: $("mo-wait").value, remind_h: $("mo-remind").value,
        resolved: $("mo-resolved").checked, quiet: { on: $("mo-q-on").checked, from: $("mo-q-from").value, to: $("mo-q-to").value, red: $("mo-q-red").checked } }));
      rulesDirty = false; toast("Alert rules saved."); render();
    } catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; }
    finally { btn.disabled = false; }
  }

  /* ---------- Connected devices ---------- */
  const agentName = () => {
    const ua = navigator.userAgent;
    const os = /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Windows/.test(ua) ? "Windows" : /Mac OS/.test(ua) ? "macOS" : /Linux/.test(ua) ? "Linux" : "";
    const br = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Browser";
    return { os, br, text: `${br}${os ? " on " + os : ""}` };
  };
  const PHONE_ICO = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M11 18h2"/></svg>';
  const PC_ICO = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/></svg>';
  async function findMine() {
    myDevice = null;
    try {
      const reg = await navigator.serviceWorker?.getRegistration("/");
      const sub = await reg?.pushManager?.getSubscription();
      if (sub) myDevice = (await api("/api/alerts/devices/find", { endpoint: sub.endpoint })).id;
    } catch {}
  }
  function devices() {
    const why = !window.isSecureContext ? "This page isn't on HTTPS, so this browser can't get alerts. Turn on HTTPS in Settings → Web address & HTTPS."
      : !("serviceWorker" in navigator) || !("PushManager" in window) ? "This browser can't get push alerts." + (/iPhone|iPad/.test(navigator.userAgent) ? " On an iPhone, add the dashboard to your Home Screen first and open it from there." : "")
      : Notification.permission === "denied" ? "Notifications are blocked for this site in this browser. Allow them in the browser's site settings, then try again." : "";
    const rows = mon.devices.map(d => {
      const phone = /Android|iOS/.test(d.agent || "");
      const st = d.last_error ? `<span class="badge b-warn" title="${esc(d.last_error)}">Not delivering</span>` : d.last_ok ? `<span class="badge b-ok">Working</span>` : `<span class="badge b-muted">Not tried yet</span>`;
      return `<div class="mo-row"><span class="mo-dev-ic">${phone ? PHONE_ICO : PC_ICO}</span><span class="mo-col"><b><span data-mo-name="${esc(d.id)}">${esc(d.name)}</span>${d.id === myDevice ? ` <span class="sub">· this device</span>` : ""}</b>
        <span class="sub">${esc(d.agent || "")}${d.added ? ` · added ${esc(clock(d.added))}` : ""}${d.by ? ` by ${esc(d.by)}` : ""}${d.last_error ? ` · <span class="warn-t">${esc(d.last_error)}</span>` : ""}</span></span><span class="sp"></span>
        <span class="sub">${d.last_ok ? `last delivered ${ago(d.last_ok)}` : ""}</span>${st}
        <button class="sm" data-mo-dev-test="${esc(d.id)}">Send test</button><button class="sm ghost" data-mo-dev-rename="${esc(d.id)}">Rename</button><button class="sm ghost" data-mo-dev-remove="${esc(d.id)}">Remove</button></div>`;
    }).join("");
    return `${head("Connected Devices", "phones and browsers that get alerts, through Web Push", mon.devices.length ? "ok" : "warn")}
    <div class="sv-body">
      ${rows ? `<div class="mo-list">${rows}</div>` : `<div class="sub">No devices yet: alerts are only kept in History until you add one.</div>`}
      ${why ? `<div class="tn-alerts warn"><div>${esc(why)}</div></div>`
        : myDevice ? `<div class="note" style="margin:0">This ${esc(agentName().text)} gets alerts. To add your phone, open the dashboard on it (at home, or over Tailscale), go to <b>Monitoring → Connected devices</b> and tap <b>Enable on this device</b>.</div>`
        : `<div class="mo-enable"><div class="field" style="margin:0;flex:1;max-width:320px"><label for="mo-dev-name">Name for this device</label><input id="mo-dev-name" maxlength="40" value="${esc(/Android|iOS/.test(agentName().os) ? "Phone" : "This computer")}"></div>
            <button class="primary" id="mo-enable">Enable on this device</button></div>
          <div class="note" style="margin:0">The browser asks to allow notifications. After that, alerts arrive anywhere the device has internet, even with the dashboard closed. They go through the browser's push service (Google's for Chrome on Android), encrypted so only this device can read them. On a phone, the dashboard's certificate must be installed first (Settings → Web address & HTTPS).</div>`}
      <div class="sub" id="mo-dev-msg"></div>
    </div>`;
  }
  async function enable() {
    const msg = $("mo-dev-msg"), btn = $("mo-enable");
    btn.disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Asking the browser…`;
    try {
      const perm = await Notification.requestPermission();
      if (perm !== "granted") throw new Error("Notifications weren't allowed.");
      const { key } = await api("/api/push/key");
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      await navigator.serviceWorker.ready;
      const raw = Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/") + "===".slice((key.length + 3) % 4)), c => c.charCodeAt(0));
      let sub = await reg.pushManager.getSubscription();
      if (sub && sub.options?.applicationServerKey && new Uint8Array(sub.options.applicationServerKey).join() !== raw.join()) { await sub.unsubscribe(); sub = null; }
      sub = sub || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: raw });
      const r = await api("/api/alerts/devices/add", { sub: sub.toJSON(), name: $("mo-dev-name").value, agent: agentName().text });
      myDevice = r.id; mon.devices = r.devices;
      await api("/api/alerts/devices/test", { id: r.id }).catch(() => {});
      toast("This device gets alerts now. A test alert is on its way.");
      render();
    } catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; btn.disabled = false; }
  }

  /* ---------- Shutdown plan ---------- */
  const blank = () => ({ armed: false, self_vm: "", stages: [], logins: {} });
  function startDraft() {
    draft = JSON.parse(JSON.stringify(plan?.conf || blank()));
    for (const s of draft.stages) {         // every step a member is in has its settings
      s.steps = s.steps || [];
      const n = Math.max(1, ...s.members.map(m => (m.step || 0) + 1));
      while (s.steps.length < n) s.steps.push({ wait: 0 });
    }
    dirty = false;
  }
  // read-only until Edit; a plan with nothing in it yet opens ready to edit
  const isEditing = () => !plan?.run?.active && (editing || !plan?.conf?.stages?.length);
  const isMove = m => m.kind === "vm" && m.action === "move";
  const mkey = m => m.id + (isMove(m) ? ":move" : "");             // a member's key in a run's results
  const used = () => new Set(draft.stages.flatMap(s => s.members.map(m => (isMove(m) ? "move" : m.kind) + ":" + m.id)));
  const hostOf = id => opts?.hosts.find(h => h.id === id);
  const selfVm = () => draft.self_vm || opts?.self_vm || plan?.self_vm || "";
  const vcVm = () => draft.vc_vm || opts?.vc_vm || "";
  // in the plan being edited: does host h go down (or into maintenance mode) in a step before VM vm's own step?
  function downBefore(h, vm) {
    if (!h || !draft) return false;
    const order = draft.stages.flatMap((s, i) => Array.from({ length: Math.max(s.steps?.length || 1, ...s.members.map(m => (m.step || 0) + 1)) }, (_, k) => [i, k]));
    const pos = (i, m) => order.findIndex(([a, b]) => a === i && b === (m.step || 0));
    let mine = Infinity, first = Infinity;
    draft.stages.forEach((s, i) => s.members.forEach(m => {
      if (m.kind === "vm" && m.id === vm && !isMove(m)) mine = Math.min(mine, pos(i, m));
      if (m.kind === "host" && m.name === h) first = Math.min(first, pos(i, m));
    }));
    return first < mine;
  }
  function planPage() {
    if (!draft || (!dirty && plan)) startDraft();
    const ed = isEditing();
    const run = plan?.run || {}, dry = plan?.dry || {}, hand = plan?.hand || {};
    // results on the stages: this run while it runs, else the newest of the last run, dry run and step run by hand
    const src = run.active ? run : [dry, hand].reduce((a, b) => (b.started || 0) > (a.started || 0) ? b : a, run);
    const stepBusy = run.active || dry.active || hand.active;
    const saved = new Set((plan?.conf?.stages || []).map(s => s.id));
    // Dry run / Run now on one step, like testing an automation's action
    const stepBar = id => {
      const on = src.active && src.step === id;
      return `<div class="mo-sfoot mo-stepbar"><span class="sp">${on ? `<span class="spin"></span> ${src.dry ? "Dry run" : "Running"}…` : "Test this stage"}</span>
        <button class="ghost sm mo-dryrun" data-step="${esc(id)}" data-dry="1"${stepBusy ? " disabled" : ""}>Dry run</button><button class="ghost sm mo-runnow" data-step="${esc(id)}"${stepBusy ? " disabled" : ""}>Run now</button></div>`;
    };
    const live = run.active ? livePanel(run) : "";
    const short = n => esc(String(n || "").split(".")[0]);
    // a rough time for each stage, from the UPS's runtime at today's draw (it lasts longer as things shut down)
    const ups = UPS.get?.() || {};
    const onBatt = ups.status === "battery", R = ups.runtime, C = ups.charge;
    const full = R > 0 && C > 0 ? R * 100 / C : 0;         // runtime from a full battery, at this draw
    const mins = sec => { const m = Math.max(1, Math.round(sec / 60)); return m >= 60 ? `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}` : `${m} min`; };
    const estimate = s => {
      if (!full) return "";
      const st = run.active ? run.stages?.[s.id]?.state : "";
      if (st) return "";                                   // started already: no guess needed
      const p = s.on_batt ? 100 : Math.max(0, Math.min(100, Number(s.pct) || 0));
      const left = onBatt ? R * Math.min(p, C) / C : full * p / 100;
      const inS = onBatt ? Math.max(0, R * (C - p) / C) : full * (100 - p) / 100;
      const parts = onBatt ? [inS > 30 ? `in ~${mins(inS)}` : "about now", `~${mins(left)} of battery left`]
        : [s.on_batt || inS < 30 ? "as soon as the power goes out" : `~${mins(inS)} into an outage`, `~${mins(left)} of battery left`];
      return `<div class="mo-est" title="A rough guess from the UPS's runtime at the draw right now${ups.watts != null ? ` (${Math.round(ups.watts)} W)` : ""}: as things shut down the draw drops, so the battery lasts longer than this."><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg><span>${parts.join(" · ")}</span></div>`;
    };
    // where it is, and what it is when that isn't in its name already ("vCenter · vCenter · esx-a" said nothing)
    const vmSub = v => (v.id === selfVm() ? "this dashboard · " : v.id === vcVm() && !/vcenter/i.test(v.name) ? "vCenter · " : "") + (v.power === "poweredOn" ? v.host.split(".")[0] : "off");
    const stageCard = (s, i) => {
      const u = used();
      // a VM is either moved or shut down in a stage, not both
      for (const m of s.members) if (m.kind === "vm") u.add((isMove(m) ? "vm" : "move") + ":" + m.id);
      const avail = opts ? [
        ...opts.vms.filter(v => v.id !== selfVm()).map(v => ({ kind: "vm", id: v.id, name: v.name, sub: vmSub(v) })),
        ...opts.vms.filter(v => v.id !== vcVm()).map(v => ({ kind: "move", id: v.id, name: v.name, sub: vmSub(v) })),
        ...opts.hosts.map(h => ({ kind: "host", id: h.id, name: h.name })),
        ...(opts.truenas || []).map(n => ({ kind: "truenas", id: n.id, name: n.name, sub: n.host })),
        ...(opts.proxmox?.guests || []).filter(g => !g.self).map(g => ({ kind: "pveguest", id: g.id, name: g.name, sub: g.sub + (g.status === "running" ? "" : " · off") })),
        ...(opts.proxmox?.nodes || []).map(n => ({ kind: "pvenode", id: n.id, name: n.name, sub: n.sub + (n.online ? "" : " · offline") }))].filter(x => !u.has(x.kind + ":" + x.id)) : [];
      // what the badge shows: a stage being run or tested right now; a real outage's results while it
      // lasts; else the stage's last test, as long as the stage hasn't changed since (Verified / Test failed)
      const now = (run.active ? run : src.active ? src : null)?.stages?.[s.id];
      // its tests: the newest one failing wins; else Verified if it really ran (Run now, a real outage);
      // else "Dry run passed" (the plan makes sense, nothing was done)
      const vs = !now && !run.active ? plan?.verified?.[s.id] || {} : {};
      const newest = Object.entries(vs).sort((a, b) => b[1].at - a[1].at)[0];
      const did = vs.hand?.ok && vs.real?.ok ? (vs.hand.at > vs.real.at ? ["hand", vs.hand] : ["real", vs.real]) : vs.hand?.ok ? ["hand", vs.hand] : vs.real?.ok ? ["real", vs.real] : null;
      const said = ([k, t]) => `${{ hand: "Run now", dry: "Dry run", real: "Ran in a power outage" }[k]}${t.by && k !== "real" ? ` by ${t.by}` : ""}, ${clock(t.at)}`;
      const failed = newest && !newest[1].ok ? newest : null;
      const rs = now || (failed ? { members: failed[1].members } : null);
      const badgeTxt = now?.state === "running" ? `<span class="badge b-warn"><span class="spin"></span> ${src.dry && !run.active ? "Testing" : "Running"}</span>`
        : now?.state === "done" ? `<span class="badge b-ok">${run.active ? "Done" : src.dry ? "Dry run passed" : "Verified"}</span>`
        : now?.state === "failed" ? `<span class="badge ${run.active ? "b-bad" : "b-warn"}">${run.active ? "Problems" : "Test failed"}</span>`
        : failed ? `<span class="badge b-warn" title="${esc(said(failed))}">Test failed</span>`
        : did ? `<span class="badge b-ok" title="It really ran and worked: ${esc(said(did))}">Verified</span>`
        : vs.dry?.ok ? `<span class="badge b-okline" title="The plan makes sense as things stand, but nothing was done: ${esc(said(["dry", vs.dry]))}. Run now verifies it.">Dry run passed</span>`
        : !run.active && saved.has(s.id) && s.members.length ? `<span class="badge b-muted" title="Not tested since it was set up or last changed: use its Dry run">Not tested</span>` : "";
      // its steps: each starts once the one before has finished, then after its wait
      const nSteps = Math.max(s.steps?.length || 1, ...s.members.map(m => (m.step || 0) + 1));
      const myHost = (!dirty && opts?.then?.[selfVm()]) || opts?.vms.find(v => v.id === selfVm())?.host || "";
      const vcNow = opts?.vms.find(v => v.id === vcVm())?.host || "";
      // where vCenter is by its own step: an earlier maintenance mode or move may take it to another host
      const vcThen = !dirty ? opts?.then?.[vcVm()] || vcNow : downBefore(vcNow, vcVm()) ? "" : vcNow;
      const vcTxt = vcThen ? `Shut down through ${short(vcThen)}${vcThen !== vcNow && vcNow ? ` (it moves there from ${short(vcNow)} first)` : ""}, watched until it's off`
        : `Shut down through the host it's moved to (it leaves ${short(vcNow)} first), watched until it's off`;
      const STOPTXT = { guest_off: `Shut down, power off after ${s.wait_min} min`, guest: "Shut down (never forced)", off: "Power off at once" };
      const ICO = {
        stop: '<path d="M12 3v8M6.3 7.3a8 8 0 1 0 11.4 0"/>', move: '<path d="M5 12h14M13 6l6 6-6 6"/>',
        host: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18"/>',
        vc: '<rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/><path d="M7 7h.01M7 17h.01"/>',
        nas: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
        pven: '<path d="M12 3 3 7.5l9 4.5 9-4.5L12 3zM3 12l9 4.5 9-4.5M3 16.5 12 21l9-4.5"/>',
      };
      ICO.pveg = ICO.stop;
      // one member as a row: what it is, and what happens to it
      const mem = (m, j) => {
        const kind = m.kind === "host" ? "host" : m.kind === "truenas" ? "nas" : m.kind === "pvenode" ? "pven" : m.kind === "pveguest" ? "pveg" : isMove(m) ? "move" : m.id === vcVm() ? "vc" : "stop";
        const pvn = kind === "pven" ? (opts?.proxmox?.nodes || []).find(n => n.id === m.id) : null;
        const nasKey = kind === "nas" ? (opts?.truenas || []).find(n => n.id === m.id) : null;
        const res = rs?.members?.[mkey(m)];
        const what = kind === "move" ? `Move to ${esc(short(m.host_name) || "?")}${m.ds_name ? ` · ${esc(m.ds_name)}` : ""}`
          : kind === "vc" ? (vcNow ? vcTxt : "Shut down through its host, watched until it's off")
          : kind === "nas" ? `Clean shutdown through TrueNAS, watched until it's off${nasKey && !nasKey.has_shutdown_key ? " · needs a full admin's key" : ""}`
          : kind === "pven" ? `Shut down through Proxmox (it stops its guests first)${pvn?.self ? " · last: this dashboard runs on it" : pvn?.via ? " · after the other nodes: the dashboard reaches Proxmox through it" : ""}`
          : kind === "pveg" ? `${STOPTXT[s.mode] || "Shut down"}, through Proxmox`
          : kind === "host" ? `${m.maint ? `Maintenance mode first (up to ${m.maint_wait_min || 15} min), then shut down` : "Shut down"}${myHost && m.name === myHost ? " · last: this dashboard runs on it" : ""}`
          : STOPTXT[s.mode] || "Shut down";
        const opt = !ed ? "" : kind === "move" ? (() => { const h = hostOf(m.host); return `<div class="mo-mem-opt"><span>Move to</span>
            <select data-mm="${i}:${j}" data-f="host" aria-label="Host to move ${esc(m.name)} to"><option value="">Pick a host</option>${(opts?.hosts || (m.host ? [{ id: m.host, name: m.host_name, connected: true }] : [])).map(x => `<option value="${esc(x.id)}"${x.id === m.host ? " selected" : ""}>${esc(x.name)}${x.connected ? "" : " (not connected)"}</option>`).join("")}</select>
            <span>datastore</span><select data-mm="${i}:${j}" data-f="datastore" aria-label="Datastore"><option value="">keep its own</option>${(h?.datastores || (m.datastore ? [{ id: m.datastore, name: m.ds_name }] : [])).map(d => `<option value="${esc(d.id)}"${d.id === m.datastore ? " selected" : ""}>${esc(d.name)}${d.free != null ? ` · ${bytes(d.free)} free` : ""}</option>`).join("")}</select></div>`; })()
          : kind === "host" ? `<div class="mo-mem-opt"><label class="mo-inl"><input type="checkbox" data-hm="${i}:${j}" data-f="maint"${m.maint ? " checked" : ""}> Maintenance mode first (moves its VMs to other hosts)</label>
            ${m.maint ? `<span>wait up to</span><input type="number" min="1" max="120" class="mo-num" data-hm="${i}:${j}" data-f="maint_wait_min" value="${m.maint_wait_min || 15}"><span>min, then</span>
              <select data-hm="${i}:${j}" data-f="fallback"><option value="force"${m.fallback !== "skip" ? " selected" : ""}>shut it down anyway</option><option value="skip"${m.fallback === "skip" ? " selected" : ""}>leave it running</option></select>` : ""}</div>` : "";
        return `<div class="mo-mem" draggable="${ed}" data-chip="${i}:${j}">
          <span class="mo-ic ${kind}"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICO[kind]}</svg></span>
          <span class="mo-mem-t"><b>${esc(kind === "host" ? short(m.name) : m.name)}${kind === "host" ? `<span class="mo-tag host">host</span>` : kind === "vc" ? `<span class="mo-tag vc">vcenter</span>` : kind === "nas" ? `<span class="mo-tag nas">truenas</span>` : kind === "pven" ? `<span class="mo-tag pve">proxmox node</span>` : kind === "pveg" ? `<span class="mo-tag pve">proxmox</span>` : ""}</b>
            <span class="sub">${what}</span>${res ? `<span class="mo-res ${/^failed|^left/.test(res) ? "bad" : ""}" title="${esc(res)}">${esc(res)}</span>` : ""}</span>
          ${ed ? `<button class="mo-x" data-rm="${i}:${j}" aria-label="Take ${esc(m.name)} out">✕</button>` : ""}
          ${opt}</div>`;
      };
      const addSel = (k, label) => opts && ed ? `<select class="mo-add" data-add="${i}:${k}" aria-label="Add to this step"><option value="">${label}</option>
            ${opts.no_vcenter ? "" : `<optgroup label="Shut down a VM">${avail.filter(x => x.kind === "vm").map(x => `<option value="vm:${esc(x.id)}">${esc(x.name)} · ${esc(x.sub)}</option>`).join("")}</optgroup>
            <optgroup label="Move a VM to another host">${avail.filter(x => x.kind === "move").map(x => `<option value="move:${esc(x.id)}">${esc(x.name)} · ${esc(x.sub)}</option>`).join("")}</optgroup>
            <optgroup label="Shut down an ESXi host">${avail.filter(x => x.kind === "host").map(x => `<option value="host:${esc(x.id)}">${esc(x.name)}</option>`).join("")}</optgroup>`}
            ${avail.some(x => x.kind === "truenas") ? `<optgroup label="Shut down a TrueNAS server">${avail.filter(x => x.kind === "truenas").map(x => `<option value="truenas:${esc(x.id)}">${esc(x.name)} · ${esc(x.sub)}</option>`).join("")}</optgroup>` : ""}
            ${avail.some(x => x.kind === "pveguest") ? `<optgroup label="Shut down a Proxmox VM or container">${avail.filter(x => x.kind === "pveguest").map(x => `<option value="pveguest:${esc(x.id)}">${esc(x.name)} · ${esc(x.sub)}</option>`).join("")}</optgroup>` : ""}
            ${avail.some(x => x.kind === "pvenode") ? `<optgroup label="Shut down a Proxmox node">${avail.filter(x => x.kind === "pvenode").map(x => `<option value="pvenode:${esc(x.id)}">${esc(x.name)} · ${esc(x.sub)}</option>`).join("")}</optgroup>` : ""}</select>` : "";
      const CLOCK = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>';
      const thenRow = k => { const w = s.steps?.[k]?.wait || 0;
        return `<div class="mo-then"><span class="mo-then-dot"></span>${CLOCK}${ed ? `<span>Then, once step ${k + 1} has finished, wait</span><input type="number" min="0" max="60" class="mo-num" data-sw="${i}:${k}" value="${w}" aria-label="Minutes to wait"><span>min</span>`
          : `<span>Then, once step ${k + 1} has finished${w ? `, wait <b>${plural(w, "minute")}</b>` : ""}</span>`}</div>`; };
      const members = ms => `<div class="mo-mems${ed ? "" : " two"}">${ms.map(([m, j]) => mem(m, j)).join("")}</div>`;
      const stepHtml = k => {
        const ms = s.members.map((m, j) => [m, j]).filter(([m]) => (m.step || 0) === k);
        const node = `<span class="mo-node">${k + 1}</span>`;
        if (!ms.length && ed) return `<div class="mo-stp">${node}<div class="mo-stp-b empty" data-drop="${i}:${k}">
            <span class="mo-stp-t">Step ${k + 1}</span><span class="sub">Empty: add what goes here, or remove this step.</span>
            <span class="mo-stp-acts">${addSel(k, "+ Add a VM or host")}<button class="ghost sm" data-step-del="${i}:${k}">Remove step</button></span></div></div>`;
        return `<div class="mo-stp">${node}<div class="mo-stp-b" data-drop="${i}:${k}"><span class="mo-stp-t">Step ${k + 1}</span>${members(ms)}${addSel(k, `+ Add a VM or host to step ${k + 1}`)}</div></div>`;
      };
      const all = s.members.map((m, j) => [m, j]);
      const body = nSteps > 1
        ? `<div class="mo-steps">${Array.from({ length: nSteps }, (_, k) => stepHtml(k) + (k < nSteps - 1 ? thenRow(k) : "")).join("")}${ed ? `<button class="mo-addstep" data-add-step="${i}">+ Add a step</button>` : ""}</div>`
        : `<div class="mo-flat" data-drop="${i}:0">${all.length ? members(all) : ed ? "" : `<span class="sub">Nothing in this stage yet.</span>`}${addSel(0, "+ Add a VM or host")}
            ${ed && s.members.length ? `<button class="mo-addstep" data-add-step="${i}">+ Add a step <span class="sub">(starts once this one has finished)</span></button>` : ""}</div>`;
      const BATT = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><rect x="2" y="7" width="18" height="10" rx="2"/><path d="M22 11v2M6 10v4M10 10v4"/></svg>';
      const when = ed ? `<span class="mo-when">${BATT}<span>Starts</span><select data-st="${i}" data-f="when" aria-label="When it starts"><option value="batt"${s.on_batt ? " selected" : ""}>on battery</option><option value="pct"${s.on_batt ? "" : " selected"}>at</option></select>${s.on_batt ? "" : `<input type="number" min="1" max="100" data-st="${i}" data-f="pct" value="${s.pct}" aria-label="Battery level"><span>%</span>`}</span>`
        : `<span class="mo-when">${BATT}<span>${s.on_batt ? "Starts on battery" : `Starts at ${s.pct}%`}</span></span>`;
      const foot = ed ? (s.members.some(m => m.kind === "vm" && !isMove(m)) ? `<div class="mo-sfoot"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1"/></svg>
            <span>VMs in this stage:</span><select data-st="${i}" data-f="mode" aria-label="How its VMs are stopped">${Object.entries(STOP).map(([k, l]) => `<option value="${k}"${s.mode === k ? " selected" : ""}>${l}</option>`).join("")}</select>
            ${s.mode !== "off" ? `<span>waiting up to</span><input type="number" min="1" max="60" class="mo-num" data-st="${i}" data-f="wait_min" value="${s.wait_min}"><span>min</span>` : ""}</div>` : "")
        : s.id && saved.has(s.id) && s.members.length ? stepBar(s.id) : "";
      return `<section class="mo-stage" data-stage="${i}">
        <div class="mo-stage-h"><span class="mo-n">${i + 1}</span>${ed ? `<input class="mo-sname" data-st="${i}" data-f="name" value="${esc(s.name)}" maxlength="60" aria-label="Stage name">` : `<b class="mo-sname-t">${esc(s.name)}</b>`}
          <span class="sp"></span>${badgeTxt}${when}
          ${ed ? `<button class="ghost sm" data-st-up="${i}" aria-label="Earlier"${i ? "" : " disabled"}>↑</button><button class="ghost sm" data-st-down="${i}" aria-label="Later"${i < draft.stages.length - 1 ? "" : " disabled"}>↓</button><button class="ghost sm" data-st-del="${i}" aria-label="Remove this stage">✕</button>` : ""}</div>
        ${estimate(s)}
        ${body}${foot}
      </section>`;
    };
    // plan settings: the two special VMs, and an ESXi login per host (every host: vCenter's own, and
    // any VM's, may need to be reached directly once vCenter is off)
    const hostsUsed = [...new Set([...(opts?.hosts || []).map(h => h.name), ...draft.stages.flatMap(s => s.members.filter(m => m.kind === "host").map(m => m.name))])];
    const loginOf = h => draft.logins?.[h] || Object.entries(draft.logins || {}).find(([k]) => k.split(".")[0] === h.split(".")[0])?.[1] || {};
    const vcHostName = (!dirty && opts?.then?.[vcVm()]) || opts?.vms.find(v => v.id === vcVm())?.host || "";
    const pick = (id, label, found, val, hint) => `<div class="mo-set"><label for="${id}">${label}</label>
        ${ed ? `<select id="${id}"><option value="">${found ? `Found: ${esc(opts.vms.find(v => v.id === found)?.name || found)}` : "Not found: pick it"}</option>${opts.vms.map(v => `<option value="${esc(v.id)}"${val === v.id ? " selected" : ""}>${esc(v.name)}</option>`).join("")}</select>`
          : `<b>${esc(opts.vms.find(v => v.id === (val || found))?.name || "not found")}</b>`}
        <span class="sub">${hint}</span></div>`;
    const settingsPanel = (opts && !opts.no_vcenter) || hostsUsed.length ? `<div class="mo-psh"><span>Plan Settings</span><span class="mo-psh-l"></span></div>
      <div class="mo-pset">
        ${opts && !opts.no_vcenter ? `<div class="mo-pset-c"><h3>Special VMs</h3>
          ${pick("mo-self", "This dashboard runs on", opts.self_vm, draft.self_vm, "Never shut down by the plan: move it in a stage, or it goes down last, with its host.")}
          ${pick("mo-vc", "vCenter runs on", opts.vc_vm, draft.vc_vm, "Shut down through its own host, after the other VMs in its step.")}</div>` : ""}
        ${hostsUsed.length ? `<div class="mo-pset-c"><h3>ESXi Logins <span class="sub">· used once vCenter is off</span></h3>
          <div class="mo-logins">${hostsUsed.map(h => { const lg = draft.logins?.[h] || {};
            return `<b>${short(h)}</b>${ed ? `<input placeholder="user" value="${esc(lg.username || "")}" data-lg="${esc(h)}" data-f="username" autocomplete="off" spellcheck="false" aria-label="${esc(h)} user">
              <input type="password" placeholder="${lg.has_password ? "saved" : "password"}" title="${lg.has_password ? "Saved: type a new one to change it" : ""}" data-lg="${esc(h)}" data-f="password" autocomplete="new-password" aria-label="${esc(h)} password">`
              : `<span>${lg.username ? esc(lg.username) : `<span class="sub">not set</span>`}</span><span>${lg.has_password ? `<span class="good">✓ saved</span>` : ""}</span>`}`; }).join("")}</div>
          ${vcHostName && !loginOf(vcHostName).username ? `<span class="warn-t" style="font-size:12px">vCenter runs on ${short(vcHostName)}: its login is needed to shut vCenter down.</span>` : ""}</div>` : ""}
      </div>` : "";
    const ck = plan?.checks || [];
    const checks = `<div><div class="tn-h mo-ck-h"><span>Checks</span><span class="sp"></span>${plan?.checks_at ? `<span class="mo-ck-at">checked ${ago(plan.checks_at)}</span>` : ""}<button class="sm" id="mo-recheck">Check again</button></div>${ck.length ? `<div class="mo-list">${ck.map(c => `
      <div class="mo-row mo-wrap ${c.ok === false ? "bad" : c.ok === null ? "warn" : ""}"><span class="${c.ok ? "mo-ok" : c.ok === false ? "mo-no" : "mo-wn"}">${c.ok ? "✓" : c.ok === false ? "✕" : "!"}</span><span class="mo-col"><span>${esc(c.text)}</span>${c.hint ? `<span class="sub">${esc(c.hint)}</span>` : ""}</span></div>`).join("")}</div>
` : `<div class="sub">Not checked yet.</div>`}</div>`;
    const lg = src.log || [];
    const logBox = lg.length ? `<div><div class="tn-h">${run.active ? "This Run" : src.active ? (src.dry ? "Dry Run" : "Running by Hand") : src === run ? `Last Run · ${esc(clock(run.started))}` : `Last ${src.dry ? "Dry Run" : "Run by Hand"} · ${esc(clock(src.started))}`}</div>
      <div class="mo-log">${lg.slice(-40).reverse().map(e => `<div class="${e.level}"><span class="sub">${new Date(e.t * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit", second: "2-digit" })}</span> ${esc(e.text)}</div>`).join("")}</div></div>` : "";
    const armed = draft.armed;
    return `${head("Shutdown Plan", run.active ? `running since ${esc(clock(run.started))}` : "shuts things down in stages as the UPS battery drains", run.active ? "bad" : armed ? "ok" : "",
      run.active ? `<button class="danger" id="mo-stop">Stop the plan</button>`
      : ed ? `<label class="mo-armed"><span class="sub">${armed ? "Armed" : "Not armed"}</span><input type="checkbox" class="mo-switch" id="mo-armed"${armed ? " checked" : ""}></label>
        ${plan?.conf?.stages?.length ? `<button id="mo-cancel">Cancel</button>` : ""}<button class="primary" id="mo-plan-save"${dirty ? "" : " disabled"}>Save</button>`
      : `<span class="badge ${armed ? "b-ok" : "b-muted"}">${armed ? "Armed" : "Not armed"}</span>
        <button id="mo-dry"${dry.active || hand.active ? " disabled" : ""}>${dry.active && !dry.step ? `<span class="spin"></span> Dry run…` : "Dry run"}</button><button class="primary" id="mo-edit">Edit</button>`)}
    <div class="sv-body">
      ${live}
      ${optsErr || opts?.vc_error ? `<div class="tn-alerts warn"><div><b>vCenter can't be read</b> · ${esc(optsErr || opts.vc_error)}. Its VMs and hosts can't be picked until it can.</div></div>` : !opts ? `<div class="sub"><span class="spin"></span> Reading what can be shut down…</div>` : ""}
      <div class="sub" id="mo-plan-msg"></div>
      <div class="mo-two mo-plan">
        <fieldset class="mo-flow mo-edit${ed ? "" : " mo-ro"}">${draft.stages.map(stageCard).join("")}
          <button class="mo-addstage" id="mo-add-stage"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>Add a stage<span class="sub">runs after the ones above, at a lower battery level</span></button>
          ${settingsPanel}
        </fieldset>
        <div class="mo-flow">${checks}${logBox}
          <div><div class="tn-h">How It Works</div><div class="note" style="margin:0">When the UPS goes on battery, the plan starts. Each stage runs in order: as soon as the UPS is on battery, or once the battery is at or below its level. In a stage, VMs are moved first, then VMs and Proxmox guests are shut down, then TrueNAS servers, then hosts, then Proxmox nodes. If the UPS says the battery is low, every stage left runs at once. If power comes back first, later stages don't run, and an alert lists what was shut down. Nothing is turned back on automatically. A host that is the dashboard's own goes down last, after the final alert. The time under each stage is a rough guess from the UPS's runtime at the draw right now: as things shut down, the battery lasts longer. Click Edit to change it; drag VMs between stages.</div></div>
        </div>
      </div>
    </div>`;
  }
  function livePanel(run) {
    const u = UPS.get?.() || {};
    const pct = u.charge ?? run.lowest ?? 0;
    const stages = plan.conf.stages || [];
    const next = stages.find(s => !["done", "failed"].includes(run.stages?.[s.id]?.state));
    return `<div class="mo-live">
      <div class="mo-live-h"><span class="sv-ic power">${ic("power")}</span><b>On battery for ${dur(Date.now() / 1000 - run.started)}</b><span class="sub">${esc(u.label || u.model || "UPS")}${u.watts != null ? ` · ${Math.round(u.watts)} W` : ""}</span><span class="sp"></span><b class="mo-live-pct">${Math.round(pct)}%</b></div>
      <div class="mo-batt"><i style="width:${Math.max(0, Math.min(100, pct))}%"></i>${stages.filter(s => !s.on_batt).map(s => `<span class="mo-tick" style="left:${s.pct}%" title="${esc(s.name)} at ${s.pct}%"></span>`).join("")}</div>
      <div class="sub">${next ? `Next: <b>${esc(next.name)}</b>${next.on_batt ? ", now" : ` at ${next.pct}%`}.` : "Every stage has run."} <b>Stop the plan</b> keeps the next stages from running; what's already off stays off.</div>
    </div>`;
  }
  function readDraft(el) {
    if (el.dataset.st !== undefined) {
      const s = draft.stages[+el.dataset.st];
      if (el.dataset.f === "when") s.on_batt = el.value === "batt";
      else s[el.dataset.f] = el.type === "number" ? +el.value : el.value;
    } else if (el.dataset.sw) {
      const [i, k] = el.dataset.sw.split(":").map(Number), st = draft.stages[i];
      st.steps[k] = { ...(st.steps[k] || {}), wait: Math.max(0, Math.min(60, +el.value || 0)) };
    } else if (el.dataset.mm) {
      const [i, j] = el.dataset.mm.split(":").map(Number), m = draft.stages[i].members[j];
      if (el.dataset.f === "host") Object.assign(m, { host: el.value, host_name: hostOf(el.value)?.name || "", datastore: "", ds_name: "" });
      else Object.assign(m, { datastore: el.value, ds_name: hostOf(m.host)?.datastores.find(d => d.id === el.value)?.name || "" });
    } else if (el.dataset.hm) {
      const [i, j] = el.dataset.hm.split(":").map(Number), m = draft.stages[i].members[j];
      m[el.dataset.f] = el.type === "checkbox" ? el.checked : el.type === "number" ? +el.value : el.value;
    } else if (el.dataset.lg) {
      draft.logins = draft.logins || {};
      const l = draft.logins[el.dataset.lg] = draft.logins[el.dataset.lg] || {};
      l[el.dataset.f] = el.value;
    } else if (el.id === "mo-armed") draft.armed = el.checked;
    else if (el.id === "mo-self") draft.self_vm = el.value;
    else if (el.id === "mo-vc") draft.vc_vm = el.value;
    else return false;
    dirty = true;
    return true;
  }
  async function savePlan() {
    const msg = $("mo-plan-msg"), btn = $("mo-plan-save");
    btn.disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Saving and checking…`;
    try {
      const body = JSON.parse(JSON.stringify(draft));
      body.logins = Object.fromEntries(Object.entries(body.logins || {}).map(([h, l]) => [h, { username: l.username || "", password: l.password || "" }]));
      plan = await api("/api/plan/save", { plan: body });
      dirty = false; editing = false; startDraft(); msg.textContent = "";
      api("/api/plan/options").then(o => { opts = o; if (!dirty) render(); }).catch(() => {});   // where VMs will be by their steps
      toast(plan.conf.armed ? "Shutdown plan saved. It's armed." : "Shutdown plan saved. It isn't armed, so it won't do anything yet.");
      render();
    } catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; btn.disabled = false; }
  }

  /* ---------- History ---------- */
  function historyPage() {
    const runs = plan?.runs || [];
    return `${head("History", "alerts sent (90 days) and shutdown plan runs", "")}
    <div class="sv-body">
      <div><div class="tn-h">Alerts</div>${hist?.length ? `<div class="mo-list">${hist.slice(0, 200).map(histRow).join("")}</div>` : `<div class="sub">No alerts yet.</div>`}</div>
      ${runs.length ? `<div><div class="tn-h">Shutdown Plan Runs</div><div class="mo-list">${runs.map(r => `<div class="mo-row">${lvDot(r.dry ? "ok" : "warn")}<b>${r.dry ? "Dry run" : r.hand ? "Run by hand" : "Run"}</b><span class="sub">${esc(r.reason === "dry run" ? "whole plan" : (r.reason || "").replace(/^(dry run|run by hand): /, ""))}${r.by ? ` · ${esc(r.by)}` : ""}</span><span class="sp"></span><span class="sub">${esc(clock(r.started))}${r.ended ? ` · ${dur(r.ended - r.started)}` : ""}${r.lowest != null ? ` · lowest ${r.lowest}%` : ""}</span></div>`).join("")}</div></div>` : ""}
    </div>`;
  }

  /* ---------- drawing ---------- */
  function render() {
    if (App.current().tab?.id !== "monitoring") return;
    const el = $("mo-main");
    if (!mon) { el.innerHTML = `<div class="sub" style="padding:20px 24px"><span class="spin"></span> Loading…</div>`; return; }
    const p = page();
    if (p === "history" && plan === null) api("/api/plan").then(r => { plan = r; render(); }).catch(() => {});
    const view = p === "rules" ? rules() : p === "devices" ? devices() : p === "weekly" ? weeklyPage() : p === "plan" ? planPage() : p === "history" ? historyPage() : overview();
    const y = window.scrollY, focus = document.activeElement?.id;
    el.innerHTML = `<div class="mo">${side(p)}<section class="mo-view">${view}</section></div>`;
    el.querySelectorAll(".mo-ro input, .mo-ro select").forEach(x => { x.disabled = true; });
    if (App.isPhone()) $("mob-title").textContent = "Monitoring";
    if (p === "weekly") showPreview();
    window.scrollTo(0, y);
    if (focus && $(focus)) $(focus).focus();
  }

  /* ---------- events ---------- */
  document.addEventListener("click", async e => {
    if (App.current().tab?.id !== "monitoring") return;
    const t = e.target;
    const pg = t.closest("[data-mo-page]");
    if (pg) { if (dirty && page() === "plan" && pg.dataset.moPage !== "plan" && !(await ask({ title: "Leave Without Saving?", html: "Your changes to the shutdown plan aren't saved.", ok: "Leave" }))) return; if (pg.dataset.moPage !== "plan") { dirty = false; editing = false; draft = null; } return go(pg.dataset.moPage); }
    const fl = t.closest("[data-mo-filter]");
    if (fl) { moFilter = moFilter === fl.dataset.moFilter ? "" : fl.dataset.moFilter; return render(); }
    const rule = t.closest("[data-mo-rule]");
    if (rule) { rulesDirty = true; rule.parentElement.querySelectorAll("button").forEach(b => { b.classList.toggle("on", b === rule); b.setAttribute("aria-checked", b === rule); }); return; }
    if (t.id === "mo-rules-save") return saveRules();
    if (t.id === "mo-test") {
      t.disabled = true;
      try { const r = await api("/api/alerts/devices/test", {}); toast(r.sent ? `Test alert sent to ${plural(r.sent, "device")}.` : "No devices yet: add one in Connected devices."); }
      catch (err) { toast(err.message, true); } finally { t.disabled = false; }
      return;
    }
    if (t.id === "mo-enable") return enable();
    if (t.closest("#wk-preview")) { loadPreview(t.closest("#wk-preview")); return; }
    if (t.closest("#wk-send")) {
      const m = MAIL.get();
      if (!await ask({ title: "Send this week's summary now?", html: `It goes to ${esc((m?.smtp?.to || []).join(", "))}. The usual one still goes at its time.`, ok: "Send" })) return;
      const b = t.closest("#wk-send"); b.disabled = true;
      try { const r = await api("/api/mail/send-now", {}); toast(`Sent: ${r.subject}`); await MAIL.load(); render(); }
      catch (err) { toast(err.message, true); b.disabled = false; }
      return;
    }
    const dt = t.closest("[data-mo-dev-test]");
    if (dt) { dt.disabled = true; try { const r = await api("/api/alerts/devices/test", { id: dt.dataset.moDevTest }); mon.devices = r.devices; toast("Test alert sent."); render(); } catch (err) { toast(err.message, true); dt.disabled = false; } return; }
    const dr = t.closest("[data-mo-dev-remove]");
    if (dr) {
      const d = mon.devices.find(x => x.id === dr.dataset.moDevRemove);
      if (!(await ask({ title: `Remove ${d?.name || "this device"}?`, html: "It stops getting alerts. You can add it again from that device.", ok: "Remove", danger: true }))) return;
      try {
        if (d?.id === myDevice) { const reg = await navigator.serviceWorker?.getRegistration("/"); (await reg?.pushManager.getSubscription())?.unsubscribe(); myDevice = null; }
        mon.devices = (await api("/api/alerts/devices/remove", { id: dr.dataset.moDevRemove })).devices; render();
      } catch (err) { toast(err.message, true); }
      return;
    }
    const rn = t.closest("[data-mo-dev-rename]");
    if (rn) {
      const span = document.querySelector(`[data-mo-name="${CSS.escape(rn.dataset.moDevRename)}"]`);
      if (!span) return;
      const inp = document.createElement("input"); inp.value = span.textContent; inp.maxLength = 40; inp.className = "mo-rename";
      span.replaceWith(inp); inp.focus(); inp.select();
      const done = async ok => { if (!ok) return render(); try { mon.devices = (await api("/api/alerts/devices/rename", { id: rn.dataset.moDevRename, name: inp.value })).devices; } catch (err) { toast(err.message, true); } render(); };
      inp.addEventListener("keydown", ev => { if (ev.key === "Enter") done(true); if (ev.key === "Escape") done(false); });
      inp.addEventListener("blur", () => done(true), { once: true });
      return;
    }
    // shutdown plan
    if (t.id === "mo-plan-save") return savePlan();
    if (t.id === "mo-edit") { editing = true; startDraft(); return render(); }
    if (t.id === "mo-cancel") {
      if (dirty && !(await ask({ title: "Discard Your Changes?", html: "The shutdown plan goes back to what's saved.", ok: "Discard", danger: true }))) return;
      editing = false; startDraft(); $("mo-plan-msg") && ($("mo-plan-msg").textContent = ""); return render();
    }
    if (t.id === "mo-add-stage") {
      const last = [...draft.stages].reverse().find(x => !x.on_batt);
      draft.stages.push({ id: Math.random().toString(16).slice(2, 10), name: `Stage ${draft.stages.length + 1}`, on_batt: false, pct: Math.max(5, (last?.pct ?? 90) - 20), mode: "guest_off", wait_min: 5, steps: [{ wait: 0 }], members: [] });
      dirty = true; return render();
    }
    const addStep = t.closest("[data-add-step]"), delStep = t.closest("[data-step-del]");
    if (addStep) {
      const st = draft.stages[+addStep.dataset.addStep];
      st.steps = st.steps || [];
      while (st.steps.length < Math.max(1, ...st.members.map(m => (m.step || 0) + 1))) st.steps.push({ wait: 0 });
      st.steps.push({ wait: 0 }); dirty = true; return render();
    }
    if (delStep) {
      const [i, k] = delStep.dataset.stepDel.split(":").map(Number), st = draft.stages[i];
      (st.steps = st.steps || []).splice(k, 1); st.members.forEach(m => { if ((m.step || 0) > k) m.step--; }); dirty = true; return render();
    }
    const up = t.closest("[data-st-up]"), down = t.closest("[data-st-down]"), del = t.closest("[data-st-del]");
    if (up || down) { const i = +(up || down).dataset[up ? "stUp" : "stDown"], j = up ? i - 1 : i + 1; [draft.stages[i], draft.stages[j]] = [draft.stages[j], draft.stages[i]]; dirty = true; return render(); }
    if (del) { const s = draft.stages[+del.dataset.stDel]; if (s.members.length && !(await ask({ title: `Remove ${s.name}?`, html: `${esc(plural(s.members.length, "member"))} will be out of the plan.`, ok: "Remove", danger: true }))) return; draft.stages.splice(+del.dataset.stDel, 1); dirty = true; return render(); }
    const rm = t.closest("[data-rm]");
    if (rm) { const [i, j] = rm.dataset.rm.split(":").map(Number); draft.stages[i].members.splice(j, 1); dirty = true; return render(); }
    if (t.id === "mo-recheck") { t.disabled = true; t.textContent = "Checking…"; try { plan = await api("/api/plan/checks", {}); } catch (err) { toast(err.message, true); } return render(); }
    if (t.id === "mo-dry") {
      if (dirty) return toast("Save the plan first: the dry run uses what's saved.", true);
      try { plan = await api("/api/plan/dry", {}); toast("Dry run started: nothing will be shut down."); render(); load(); } catch (err) { toast(err.message, true); }
      return;
    }
    const sb = t.closest("[data-step]");
    if (sb) {
      if (dirty) return toast("Save the plan first: steps run from what's saved.", true);
      const id = sb.dataset.step, dryRun = !!sb.dataset.dry, conf = plan?.conf || {};
      const st = conf.stages?.find(x => x.id === id);
      if (!dryRun) {
        const stops = st.members.filter(m => !isMove(m));
        const chips = list => `<div class="mo-chips" style="margin:6px 0 10px;padding-left:0">${list.map(m => `<span class="mo-chip ${m.kind}${isMove(m) ? " move" : ""}">${m.kind === "host" ? `<span class="mo-chip-k">host</span>` : m.kind === "truenas" ? `<span class="mo-chip-k">truenas</span>` : m.kind === "pvenode" ? `<span class="mo-chip-k">proxmox node</span>` : m.kind === "pveguest" ? `<span class="mo-chip-k">proxmox</span>` : ""}${esc(m.name)}${isMove(m) ? `<span class="mo-to">→ ${esc((m.host_name || "").split(".")[0])}${m.ds_name ? ` · ${esc(m.ds_name)}` : ""}</span>` : ""}</span>`).join("")}</div>`;
        const nSt = Math.max(1, ...st.members.map(m => (m.step || 0) + 1));
        const part = ms => `${ms.some(isMove) ? `<div style="margin-top:6px">Moves</div>${chips(ms.filter(isMove))}` : ""}${ms.some(m => !isMove(m)) ? `<div style="margin-top:6px">Shuts down</div>${chips(ms.filter(m => !isMove(m)))}` : ""}`;
        const what = `Now, whatever the battery:${nSt === 1 ? part(st.members) : Array.from({ length: nSt }, (_, k) => {
          const w = st.steps?.[k]?.wait || 0;
          return `<div style="margin-top:10px"><b>Step ${k + 1}</b></div>${part(st.members.filter(m => (m.step || 0) === k))}${k < nSt - 1 ? `<div class="sub">then, once that's done${w ? `, wait ${plural(w, "minute")}` : ""}</div>` : ""}`;
        }).join("")}${stops.length ? `<div style="margin-top:8px">Nothing is turned back on automatically.</div>` : ""}`;
        if (!(await ask({ title: `Run ${st?.name || "this stage"} for Real?`, html: what, ok: "Run now", danger: stops.length > 0 }))) return;
      }
      try { plan = await api("/api/plan/step", { id, dry: dryRun }); toast(dryRun ? "Dry run started: nothing will be changed." : "Running it now."); render(); load(); } catch (err) { toast(err.message, true); }
      return;
    }
    if (t.id === "mo-stop") {
      if (!(await ask({ title: "Stop the Shutdown Plan?", html: "Stages that haven't started won't run. Anything already shut down stays off.", ok: "Stop it", danger: true }))) return;
      try { plan = await api("/api/plan/stop", {}); render(); } catch (err) { toast(err.message, true); }
    }
  });
  document.addEventListener("change", e => {
    if (["wk-on", "wk-day", "wk-time", "wk-mode"].includes(e.target.id)) { saveWeekly(); return; }
    if (App.current().tab?.id === "monitoring" && page() === "rules" && e.target.closest(".mo-view")) rulesDirty = true;
    if (App.current().tab?.id !== "monitoring" || page() !== "plan" || !draft) return;
    const t = e.target;
    if (t.dataset.add !== undefined) {
      if (!t.value) return;
      const [kind, id] = [t.value.split(":")[0], t.value.slice(t.value.indexOf(":") + 1)];
      const src = kind === "host" ? opts.hosts.find(h => h.id === id) : kind === "truenas" ? (opts.truenas || []).find(n => n.id === id)
        : kind === "pveguest" ? (opts.proxmox?.guests || []).find(g => g.id === id) : kind === "pvenode" ? (opts.proxmox?.nodes || []).find(n => n.id === id) : opts.vms.find(v => v.id === id);
      const [si, sk] = t.dataset.add.split(":").map(Number);
      const m = { kind: ["host", "truenas", "pveguest", "pvenode"].includes(kind) ? kind : "vm", id, name: src?.name || id, step: sk || 0 };
      if (kind === "host") Object.assign(m, { maint: false, maint_wait_min: 15, fallback: "force" });
      if (kind === "move") {          // to another connected host than the one it's on now
        const to = opts.hosts.find(h => h.connected && h.name !== src?.host) || opts.hosts[0];
        Object.assign(m, { action: "move", host: to?.id || "", host_name: to?.name || "", datastore: "", ds_name: "" });
      }
      draft.stages[si].members.push(m); dirty = true; return render();
    }
    if (readDraft(t) && (t.tagName === "SELECT" || t.type === "checkbox")) render();
    else if (dirty) $("mo-plan-save") && ($("mo-plan-save").disabled = false);
  });
  document.addEventListener("input", e => {
    if (App.current().tab?.id === "monitoring" && page() === "rules" && e.target.closest(".mo-view")) rulesDirty = true;
    if (App.current().tab?.id !== "monitoring" || page() !== "plan" || !draft) return;
    if (e.target.matches("input[type=text], input:not([type]), input[type=number], input[type=password]") && readDraft(e.target)) $("mo-plan-save").disabled = false;
  });
  // drag a member to another stage
  let drag = null;
  document.addEventListener("dragstart", e => { const c = e.target.closest?.("[data-chip]"); if (!c) return; drag = c.dataset.chip; e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", drag); });
  document.addEventListener("dragover", e => { const z = e.target.closest?.("[data-drop]"); if (z && drag) { e.preventDefault(); z.classList.add("over"); } });
  document.addEventListener("dragleave", e => { e.target.closest?.("[data-drop]")?.classList.remove("over"); });
  document.addEventListener("drop", e => {
    const z = e.target.closest?.("[data-drop]");
    if (!z || !drag) return;
    e.preventDefault();
    const [i, j] = drag.split(":").map(Number), [to, k] = z.dataset.drop.split(":").map(Number);
    drag = null;
    const m = draft.stages[i].members[j];
    if (i === to && (m.step || 0) === (k || 0)) return render();
    draft.stages[i].members.splice(j, 1); m.step = k || 0; draft.stages[to].members.push(m); dirty = true; render();
  });
  window.addEventListener("beforeunload", e => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });

  App.registerTab({
    id: "monitoring", icon: BELL.match(/d="([^"]+)"/)[1], label: "Monitoring", view: "monitoring-view",
    pages: PAGES.filter(([k]) => k !== "ov"),       // its sections, for quick search (#monitoring/<id>)
    // the tab's badge stays current from any tab: every 20 seconds, and on coming back to the app
    start() { pollBadge(); clearInterval(this._b); this._b = setInterval(() => { if (App.current().tab?.id !== "monitoring" && !document.hidden) pollBadge(); }, 20_000); },
    stop() { clearTimeout(timer); clearInterval(this._b); },
    reset() { mon = plan = opts = hist = draft = null; optsErr = ""; dirty = false; editing = false; rulesDirty = false; myDevice = undefined; },
    refresh() { if (App.current().tab?.id === "monitoring") { opts = null; optsErr = ""; load(); } else pollBadge(); },
    render,
    onShow() { render(); load(); UPS.refresh?.(); },
  });
})();
