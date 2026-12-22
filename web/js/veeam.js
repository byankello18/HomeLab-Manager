/* Veeam Backup & Replication on the Servers tab: its row under Infrastructure, its page (jobs with
   their recent runs, each VM's last backup, the configuration backup), its Health card and issues,
   and the "Backup" line on each VM's page. The data comes with the status (status.json's "veeam"):
   the server asks Veeam's PowerShell module on the Windows VM picked in Settings (see
   server/veeam.py). Also Settings → Integrations → Veeam. */
"use strict";
const VEEAM = (() => {
  const servers = () => Object.values(data?.veeam || {});
  const host = s => (data?.hosts || []).find(h => h.host === s.host);
  const short = s => (s.host || "").split(".")[0];
  const nameOf = s => servers().length > 1 ? `Veeam · ${short(s)}` : "Veeam";
  const rank = { "": 0, ok: 0, warn: 1, bad: 2 };
  const worst = (...l) => l.reduce((a, b) => rank[b] > rank[a] ? b : a, "");
  const when = t => new Date(t * 1000).toLocaleString([], { weekday: "short", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  const WORD = { ok: "Success", warn: "Warning", bad: "Failed", running: "Running", unknown: "No result" };
  const lastDone = j => [...j.runs].reverse().find(r => r.result !== "running");
  const running = j => j.runs.find(r => r.result === "running");
  const lastAny = j => j.runs.length ? Math.max(...j.runs.map(r => r.start || r.end || 0)) : 0;
  const overdue = (v, now) => v.t && !v.paused && now - v.t > v.every;
  const until = t => { const s = t - Date.now() / 1000; return s < 60 ? "now" : `in ${dur(s)}`; };
  const norm = n => (n || "").toLowerCase().replace(/[^a-z0-9]/g, "");     // "Home Assistant" = "homeassistant"

  /* the problems worth knowing about one Veeam server, for Health and its page */
  function issues(s) {
    const now = Date.now() / 1000, out = [], where = nameOf(s);
    const h = host(s);
    if (h && !h.ok) out.push({ level: "warn", what: `Can't read ${short(s)}`, text: "Veeam's results are from its last check", cat: "backup" });
    if (s.log === "old") out.push({ level: "warn", what: `Re-run setup on ${short(s)}`, text: "its status script predates this version, so it isn't asking Veeam yet", cat: "backup" });
    if (s.log === "none") out.push({ level: "warn", what: `No Veeam on ${short(s)}`, text: "Veeam Backup & Replication isn't installed there. Pick another VM in Settings → Integrations", cat: "backup" });
    if (s.setup_old) out.push({ level: "warn", what: `Re-run setup on ${short(s)}`, text: "to show restore points and their size", cat: "backup" });
    if (s.joblist?.error) out.push({ level: "warn", what: "Can't list Veeam's jobs", text: s.joblist.error, cat: "backup" });
    const vmsOf = name => s.vms.filter(v => v.job === name);
    for (const j of s.jobs) {
      const r = lastDone(j);
      if (j.quiet) out.push({ level: "warn", what: `${j.name} hasn't run`, text: "no run in over a week", cat: "backup" });
      if (r?.result === "bad") out.push({ level: "bad", what: `${j.name} failed`, text: r.detail || `${ago(r.end)}`, cat: "backup" });
      else if (r?.result === "warn") out.push({ level: "warn", what: `${j.name} finished with a warning`, text: r.detail || `${ago(r.end)}`, cat: "backup" });
      else if (r?.result === "unknown") out.push({ level: "warn", what: `${j.name} didn't report a result`, text: `started ${ago(r.start)}`, cat: "backup" });
      // a job with no VMs known yet: judge the job itself
      if (j.runs.length && j.scheduled !== false && !vmsOf(j.name).length && !running(j) && now - lastAny(j) > j.every)
        out.push({ level: "warn", what: `${j.name} hasn't run`, text: `last run ${ago(lastAny(j))}`, cat: "backup" });
    }
    for (const v of s.vms) {
      if (v.result === "bad") out.push({ level: "bad", what: v.name, text: `backup failed · ${v.job}`, cat: "backup", vm: v.name });
      else if (overdue(v, now)) out.push({ level: "warn", what: v.name, text: `last backup ${ago(v.t)} · ${v.job}`, cat: "backup", vm: v.name });
    }
    if (s.config && (s.config.result === "warn" || s.config.result === "bad"))
      out.push({ level: s.config.result === "bad" ? "bad" : "warn", what: "Configuration backup", text: [(s.config.word || "").toLowerCase() || "no result", s.config.t ? ago(s.config.t) : ""].filter(Boolean).join(" · "), cat: "backup" });
    return out.map(i => ({ ...i, where }));
  }

  /* for the Servers tab's lists and Health */
  function summary() {
    return servers().map(s => {
      const iss = issues(s), now = Date.now() / 1000;
      const run = s.jobs.find(running);
      const okJobs = s.jobs.filter(j => (lastDone(j)?.result || "ok") === "ok").length;
      const level = worst(...iss.map(i => i.level)) || "ok";
      const lastBackup = Math.max(0, ...s.vms.map(v => v.t));
      // the worst problem first; then a running job; then "all OK"
      const bad = iss.find(i => i.level === "bad");
      const note = bad ? bad.what : run ? `${run.name} running` : iss[0] ? iss[0].what : s.jobs.length ? `${plural(s.jobs.length, "job")} · all OK` : s.log === "wait" ? "Waiting for its first check" : "No jobs yet";
      return { key: "veeam:" + s.host, host: s.host, name: nameOf(s), level, note, issues: iss, jobs: s.jobs, okJobs, lastBackup,
               protectedN: s.vms.length, overdueN: s.vms.filter(v => overdue(v, now)).length, running: !!run };
    });
  }

  /* a VM's "Backup" line on its page: matches Veeam's VM names (vCenter's names) */
  function vmFact(names) {
    const want = names.filter(Boolean).map(norm);
    if (!want.length) return "";
    for (const s of servers()) {
      const v = s.vms.find(x => want.includes(norm(x.name)));
      if (!v) continue;
      const now = Date.now() / 1000, bad = v.result === "bad", late = overdue(v, now);
      const txt = [v.t ? ago(v.t) : "no restore point yet", v.job, bad ? "last run failed" : late ? "overdue" : ""].filter(Boolean).join(" · ");
      return `<dt>Backup</dt><dd${bad ? ' class="bad-t"' : late ? ' class="warn-t"' : ""} title="Veeam${v.t ? `: last restore point ${esc(when(v.t))}` : ""}">${esc(txt)}</dd>`;
    }
    return "";
  }

  /* ---------- the page ---------- */
  const dot = r => `<i class="vb-run ${r.result}" title="${esc([r.start ? when(r.start) : r.end ? when(r.end) : "", WORD[r.result] || r.result,
      r.start && r.end ? `took ${dur(r.end - r.start)}` : "", r.vms?.length ? plural(r.vms.length, "VM") : ""].filter(Boolean).join(" · "))}"></i>`;
  /* "Weekdays at 10:00 PM", "Mon, Wed, Fri at 1:00 AM", "Monthly, first Sunday at 3:00 AM", "Every 4 hours"… */
  const clock = t => { const [H, M] = t.split(":").map(Number); return new Date(2000, 0, 1, H, M).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); };
  const ORD = { First: "first", Second: "second", Third: "third", Fourth: "fourth", Last: "last" };
  function schedText(x) {
    if (!x) return "";
    if (x.kind === "daily") {
      const FULL = { Mon: "Mondays", Tue: "Tuesdays", Wed: "Wednesdays", Thu: "Thursdays", Fri: "Fridays", Sat: "Saturdays", Sun: "Sundays" };
      const d = x.days === "WeekDays" ? "Weekdays" : x.days === "SelectedDays" && x.on.length === 1 ? FULL[x.on[0]]
        : x.days === "SelectedDays" && x.on.length && x.on.length < 7 ? x.on.join(", ") : "Every day";
      return `${d} at ${clock(x.time)}`;
    }
    if (x.kind === "monthly") return `Monthly, ${x.week === "OnDay" ? `on day ${x.date || "?"}` : `${ORD[x.week]} ${x.day}`} at ${clock(x.time)}`;
    if (x.kind === "periodic") {
      const h = x.unit === "Hours" && x.every < 60 ? x.every : x.every % 60 === 0 ? x.every / 60 : 0;
      return h ? `Every ${h === 1 ? "hour" : plural(h, "hour")}` : `Every ${plural(x.every, "minute")}`;
    }
    if (x.kind === "continuous") return "Continuously";
    if (x.kind === "after") return x.job ? `After ${x.job}` : "After another job";
    return "";
  }
  const CAL = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M8 3v4M16 3v4M4 10h16"/></svg>`;
  function jobCard(j, old) {
    const r = lastDone(j), run = running(j), lv = run ? "running" : r?.result || "none";
    const badge = run ? `<span class="badge b-info"><span class="spin"></span> Running</span>`
      : j.scheduled === false && !r ? `<span class="badge b-muted">Schedule off</span>`
      : r ? `<span class="badge b-${r.result === "ok" ? "ok" : r.result === "warn" ? "warn" : r.result === "bad" ? "bad" : "muted"}">${esc(r.word || WORD[r.result])}</span>`
      : `<span class="badge b-muted">Hasn't run yet</span>`;
    const last = run ? `started ${ago(run.start)}${run.by && run.by !== "schedule" ? ` by ${esc(run.by.split("\\").pop())}` : ""}`
      : r ? [`last run ${ago(r.end || r.start)}`, r.start && r.end ? `took ${dur(r.end - r.start)}` : "", r.by ? (r.by === "schedule" ? "on its schedule" : `started by ${esc(r.by.split("\\").pop())}`) : ""].filter(Boolean).join(" · ")
      : j.objects ? "no runs yet" : "no runs in the last 10 days";
    const next = run ? "" : j.scheduled === false ? "" : j.next ? `next ${until(j.next)}` : "";
    const st = schedText(j.sched);
    // when it's set to run, from Veeam itself (a helper before version 11 only knows the next run)
    const plan = j.scheduled === false ? `<div class="vb-sched off">${CAL}<span>Schedule turned off</span></div>`
      : st || next ? `<div class="vb-sched">${CAL}<span><b>${esc(st || "Scheduled")}</b>${next ? ` · ${esc(next)}` : ""}${!st && old
        ? ` · <span class="warn-t">Re-run setup on ${esc(old)} to see its days and time</span>` : ""}</span></div>` : "";
    const vms = (run || r)?.vms || [];
    const slots = Array.from({ length: Math.max(0, 14 - j.runs.length) }, () => `<i class="vb-run empty"></i>`).join("");
    return `<div class="vb-job ${lv}">
      <div class="vb-job-h"><span class="sv-ic backup">${svIcon("backup", 15)}</span><span class="vb-job-t"><b>${esc(j.name)}</b>
        <span class="sub">${esc([j.kind, !st && j.cadence ? `runs ${j.cadence}` : ""].filter(Boolean).join(" · "))}</span></span><span class="sp"></span>${badge}</div>
      ${plan}
      <div class="sub vb-last">${last}</div>
      ${r && r.result !== "ok" && r.detail ? `<div class="vb-detail ${r.result}">${esc(r.detail)}</div>` : ""}
      <div class="vb-runs" aria-label="Recent runs, oldest first">${slots}${j.runs.map(dot).join("")}</div>
      ${vms.length ? `<div class="vb-vms">${vms.map(v => `<span class="vb-vm ${v.result}"><span class="sdot ${v.result === "ok" ? "ok" : v.result}"></span>${esc(v.name)}</span>`).join("")}</div>` : ""}
    </div>`;
  }
  function page(s) {
    const now = Date.now() / 1000, iss = issues(s), h = host(s);
    const alerts = iss.length ? `<div class="tn-alerts ${worst(...iss.map(i => i.level))}">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M12 3l10 18H2z"/><path d="M12 10v5M12 18h.01"/></svg>
      <div>${iss.map(i => `<div><b>${esc(i.what)}</b> · ${esc(i.text)}</div>`).join("")}</div></div>` : "";
    const pts = s.vms.some(v => v.points != null), pc = pts ? " pts" : "";     // restore points come with Veeam's job list
    const totN = s.vms.reduce((a, v) => a + (v.points || 0), 0), totB = s.vms.reduce((a, v) => a + (v.size || 0), 0);
    const vms = s.vms.length ? `<div><div class="tn-h">Protected VMs · ${s.vms.length}${pts ? ` <span class="vb-tot">· ${plural(totN, "restore point")} · ${bytes(totB)} on disk</span>` : ""}</div><div class="tn-tbl">
      <div class="vb-vrow tn-dhead${pc}"><span>VM</span><span>Job</span><span>Last backup</span>${pts ? "<span>Restore points</span><span>Size on disk</span>" : ""}<span>Status</span></div>
      ${s.vms.map(v => {
        const bad = v.result === "bad", late = overdue(v, now);
        const st = bad ? `<span class="bad-t">Last run failed</span>` : late ? `<span class="warn-t">Overdue</span>` : v.result === "warn" ? `<span class="warn-t">Warning</span>`
          : !v.t ? `<span class="sub">None yet</span>` : v.paused ? `<span class="sub">Schedule off</span>` : `<span class="good">OK</span>`;
        return `<div class="vb-vrow${pc} ${bad ? "bad" : late ? "warn" : ""}"><span><span class="sdot ${bad ? "bad" : late ? "warn" : v.t && !v.paused ? "ok" : "off"}"></span> <b>${esc(v.name)}</b></span>
          <span class="sub">${esc(v.job)}</span><span title="${v.t ? esc(when(v.t)) : ""}">${v.t ? esc(ago(v.t)) : "—"}</span>${pts
          ? `<span class="vb-num">${v.points || "—"}</span><span class="vb-num">${v.size ? esc(bytes(v.size)) : "—"}</span>` : ""}<span title="${esc(v.reason || "")}">${st}</span></div>`;
      }).join("")}</div>
      <div class="sub vb-note">A VM counts as overdue after ${plural(2, "day")} without a backup when its job runs daily, ${plural(8, "day")} when it runs weekly.</div></div>` : "";
    const conf = s.config ? `<div class="vb-conf ${s.config.result}"><span class="sv-ic backup">${svIcon("storage", 14)}</span>
      <span class="vb-job-t"><b>Configuration Backup</b><span class="sub">Veeam's own settings, so the server can be rebuilt</span></span><span class="sp"></span>
      <span class="badge b-${{ ok: "ok", bad: "bad", warn: "warn", running: "info" }[s.config.result] || "muted"}">${esc(s.config.word || WORD[s.config.result])}</span>
      ${s.config.t ? `<span class="sub" title="${esc(when(s.config.t))}">${esc(ago(s.config.t))}</span>` : ""}</div>` : "";
    return `<div class="tn-page">
      <div class="tn-head"><span class="sub">${esc([s.host, s.version ? `Veeam ${s.version}` : "",
          h?.checked ? `checked ${ago(h.checked)}` : "",
          s.joblist && !s.joblist.ok && !s.joblist.error ? "reading Veeam's job list (old or deleted jobs may show until then)" : ""].filter(Boolean).join(" · "))}</span>
        <span class="tn-sum"><span class="badge b-${iss.some(i => i.level === "bad") ? "bad" : iss.length ? "warn" : "ok"}">${iss.length ? plural(iss.length, "thing") + " to look at" : "All backups OK"}</span></span></div>
      <div class="tn-body">${alerts}${s.jobs.length && !s.jobs.some(j => j.sched) && (h?.agent_version || 0) < 11
        ? `<div class="sub vb-note">To show each job's schedule, use <b>Re-run setup</b> on ${esc(short(s))} once (Servers tab).</div>` : ""}
        <div><div class="tn-h">Jobs · ${s.jobs.length}</div>${s.jobs.length ? `<div class="vb-jobs">${s.jobs.map(j => jobCard(j, (h?.agent_version || 0) < 11 ? short(s) : "")).join("")}</div>` : `<div class="sub">${s.log === "wait" ? `Waiting for ${esc(short(s))}'s first check (or Recheck it).` : s.log === "ok" ? (s.joblist?.ok ? "Veeam has no backup jobs." : "Asking Veeam (every 5 minutes)…") : "Nothing to show until Veeam answers."}</div>`}</div>
        ${vms}${conf}
      </div></div>`;
  }

  /* ---------- Settings → Integrations → Veeam: the VM it runs on ---------- */
  async function loadConf() {
    let conf;
    try { conf = await api("/api/veeam/config"); } catch { conf = { windows_servers: [] }; }
    const ws = conf.windows_servers || [];
    const label = w => w.name ? `${w.name} (${w.host})` : w.host;
    $("vb-host").innerHTML = `<option value="">Not linked</option>` + ws.map(w => `<option value="${esc(w.host)}">${esc(label(w))}</option>`).join("")
      + (conf.host && !ws.some(w => w.host === conf.host) ? `<option value="${esc(conf.host)}">${esc(conf.host)} (not on the Servers tab)</option>` : "");
    $("vb-host").value = conf.host || "";
    $("vb-remove").hidden = !conf.host;
    $("vb-msg").className = "sub"; $("vb-msg").textContent = "";
  }
  $("vb-save").addEventListener("click", async () => {
    const btn = $("vb-save"), msg = $("vb-msg");
    btn.disabled = true;
    try {
      await api("/api/veeam/config", { host: $("vb-host").value });
      await loadConf();
      toast($("vb-host").value ? "Veeam saved. It shows on the Servers tab." : "Veeam unlinked.");
      loadStatus();
    } catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; }
    finally { btn.disabled = false; }
  });
  $("vb-remove").addEventListener("click", async () => {
    try { await api("/api/veeam/remove", {}); await loadConf(); toast("Veeam disconnected."); loadStatus(); }
    catch (e) { toast(e.message, true); }
  });

  return {
    summary, vmFact, norm, loadConf,
    has: () => servers().length > 0,
    view(h) { const s = servers().find(x => x.host === h); return s ? page(s) : null; },
    nameOf(h) { const s = servers().find(x => x.host === h); return s ? nameOf(s) : "Veeam"; },
  };
})();
