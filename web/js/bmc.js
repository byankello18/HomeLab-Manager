/* Server hardware from each server's BMC (Supermicro IPMI, Dell iDRAC…): temperatures, fans, power supplies,
   power draw, and the power buttons. A BMC tied to an ESXi host shows as a Hardware section on that host's
   card; one that isn't gets its own entry on the Servers tab. Read by server/bmc.py every 2 minutes; set up in
   Settings → Integrations → Server Hardware. Power buttons are for super admins, and each asks first. */
"use strict";
const BMC = (() => {
  let list = [], seen = "", timer = null, conf = [], canPower = false, ipmitool = true;
  const icon = (s = 20) => svIcon("hw", s);
  const rank = { "": 0, ok: 0, warn: 1, bad: 2 };
  const worst = (...l) => l.reduce((a, b) => rank[b] > rank[a] ? b : a, "");
  const nameOf = s => s.name || s.label || s.host;
  // short sensor names for the tiles: "System Board Inlet Temp" → "Inlet", "PS2 Status" → "PS2" (the full name shows on hover)
  const short = n => n.replace(/^System Board\s+/i, "").replace(/\s*(Temp(erature)?|Status)$/i, "") || n;
  const url = s => `https://${s.host}${s.port && s.port !== 443 && s.port !== 623 ? ":" + s.port : ""}/`;

  function levelOf(s) {
    if (s.ok === false) return "warn";
    if (!s.ok) return "";
    return worst(s.health, ...(s.temps || []).map(t => t.level), ...(s.fans || []).map(f => f.level), ...(s.psus || []).map(p => p.level));
  }
  function issuesOf(s) {
    const out = [];
    if (s.ok === false) return [{ level: "warn", what: nameOf(s), text: `Can't read its BMC: ${s.error || "no answer"}` }];
    if (!s.ok) return out;
    (s.temps || []).filter(t => t.level).forEach(t => out.push({ level: t.level, what: `${t.name} ${Math.round(t.c)} °C`, text: (t.level === "bad" ? t.crit : t.warn) ? `limit ${Math.round(t.level === "bad" ? t.crit : t.warn)} °C` : "running hot" }));
    (s.fans || []).filter(f => f.level).forEach(f => out.push({ level: f.level, what: f.name, text: `${f.level === "bad" ? "failed" : "needs a look"} · ${f.value} ${f.unit}` }));
    (s.psus || []).filter(p => p.level).forEach(p => out.push({ level: p.level, what: p.name, text: p.state || "not healthy" }));
    if (!out.length && s.health) out.push({ level: s.health, what: "Hardware", text: "the BMC reports a problem (see its event log)" });
    return out.sort((a, b) => rank[b.level] - rank[a.level]);       // serious first
  }
  const hottest = s => (s.temps || []).filter(t => t.kind === "cpu").sort((a, b) => b.c - a.c)[0] || (s.temps || []).slice().sort((a, b) => b.c - a.c)[0];

  /* ---------- the tiles ---------- */
  function tiles(s) {
    const temps = (s.temps || []).map(t => {
      const top = t.crit || t.warn || 100, pct = Math.max(3, Math.min(100, t.c / top * 100));
      return `<div class="hw-t ${t.level || ""}" title="${esc(t.name)}${t.warn ? ` · attention at ${Math.round(t.warn)} °C` : ""}${t.crit ? ` · critical at ${Math.round(t.crit)} °C` : ""}">
        <span class="hw-n">${esc(short(t.name))}</span><b>${Math.round(t.c)}°</b>
        <span class="hw-bar"><i style="width:${pct.toFixed(0)}%"></i></span></div>`;
    }).join("");
    const fans = (s.fans || []).map(f => `<div class="hw-t fan ${f.level || ""}" title="${esc(f.name)}"><span class="hw-n">${esc(short(f.name))}</span><b>${esc(String(f.value))}<small>${f.unit === "%" ? "%" : " rpm"}</small></b></div>`).join("");
    const psus = (s.psus || []).map(p => `<div class="hw-t psu ${p.level || ""}" title="${esc(p.name)}"><span class="hw-n">${esc(short(p.name))}</span><b>${p.watts ? `${Math.round(p.watts)}<small> W</small>` : esc(p.state || "OK")}</b></div>`).join("");
    const watts = s.watts ? `<div class="hw-t pow"><span class="hw-n">Drawing</span><b>${s.watts}<small> W</small></b></div>` : "";
    const grp = (lbl, html) => html ? `<div class="hw-grp"><div class="vc2-lbl">${lbl}</div><div class="hw-tiles">${html}</div></div>` : "";
    return grp("Temperatures", temps) + grp("Fans", fans) + grp("Power", watts + psus)
      || `<span class="sub">The BMC didn't report any sensors${s.power === "off" ? " (some only read while the server is on)" : ""}.</span>`;
  }
  const powerBadge = s => s.power === "on" ? `<span class="badge b-ok">Powered on</span>` : s.power === "off" ? `<span class="badge b-muted">Powered off</span>` : "";
  function buttons(s) {
    if (!canPower || !s.ok) return "";
    return s.power === "off" ? `<button class="ghost sm" data-bmc-power="on" data-id="${esc(s.id)}">${fic("power")}Power on</button>`
      : `<button class="ghost sm" data-bmc-power="shutdown" data-id="${esc(s.id)}">${fic("power")}Shut down</button>
         <button class="ghost sm" data-bmc-power="reset" data-id="${esc(s.id)}">${fic("re")}Reset</button>
         <button class="ghost sm danger-t" data-bmc-power="off" data-id="${esc(s.id)}">Power off</button>`;
  }
  const meta = s => [s.model, s.via === "ipmi" ? "IPMI" : "Redfish", s.firmware ? `BMC ${s.firmware}` : "", s.bios ? `BIOS ${s.bios}` : "", s.checked ? `checked ${ago(s.checked)}` : ""].filter(Boolean).join(" · ");

  /* a Hardware section, for the ESXi host this BMC is tied to */
  function section(hostName) {
    const s = list.find(x => x.link && x.link === hostName);
    if (!s) return "";
    const body = s.ok === false ? `<div class="tn-alerts warn"><div>Can't read its BMC: ${esc(s.error || "no answer")}</div></div>`
      : !s.ok ? `<span class="sub"><span class="spin"></span> Reading…</span>` : tiles(s);
    return `<div class="section hw-sec"><div class="section-head">${secTitle("hw", `Hardware <span class="sub">${esc(meta(s))}</span>`)}
        <div class="actions">${s.stale ? `<span class="badge b-warn" title="${esc(s.stale)}">Last reading failed</span>` : ""}${buttons(s)}
        <a class="ghost sm tn-open" href="${esc(url(s))}" target="_blank" rel="noopener">Open BMC ↗</a></div></div>${body}</div>`;
  }

  /* its own card, for a server not tied to an ESXi host */
  function view(id) {
    const s = list.find(x => x.id === id);
    if (!s) return null;
    const lv = levelOf(s), h = s.ok ? hottest(s) : null;
    const badges = (s.ok === false ? `<span class="badge b-bad">Can't read it</span>` : powerBadge(s))
      + issuesOf(s).slice(0, 2).map(i => `<span class="badge b-${i.level}" title="${esc(i.what + " · " + i.text)}">${esc(short(i.what))}</span>`).join("")
      + (s.stale ? `<span class="badge b-warn" title="${esc(s.stale)}">Last reading failed</span>` : "");
    const right = `<a class="ghost sm tn-open" href="${esc(url(s))}" target="_blank" rel="noopener">Open BMC ↗</a>
      <button class="ghost sm" data-bmc-recheck>${fic("re")}Recheck</button>`;
    const okFans = (s.fans || []).filter(f => !f.level).length;
    const top = s.ok ? `<div class="vc2-top">${bigNums([
        h ? { k: "cpu", v: `${Math.round(h.c)}°`, sub: `${short(h.name)} · hottest`, lv: h.level } : null,
        s.watts ? { k: "disk", v: `${s.watts} W`, sub: "Drawing now" } : null,
        (s.fans || []).length ? { k: "mem", v: `${okFans}/${s.fans.length}`, sub: "Fans OK", lv: okFans < s.fans.length ? "warn" : "" } : null,
      ])}</div>` : "";
    const body = s.ok === false ? `<div class="tn-note err">${esc(s.error || "")}</div>` : !s.ok ? `<div class="tn-note sub"><span class="spin"></span> Reading…</div>`
      : `${top}<div class="section hw-sec"><div class="section-head">${secTitle("hw", "Hardware")}<div class="actions">${buttons(s)}</div></div>${tiles(s)}</div>`;
    return `<div class="sv-body sv-vmcard"><article class="card vc2 hw-card ${lv === "bad" ? "down" : lv === "warn" ? "attention" : ""}">
      ${vc2Head(icon(), esc(nameOf(s)), meta(s) || s.host, badges, right)}${body}</article></div>`;
  }

  /* for the Servers tab's lists and Health: own entries for the unlinked, and everyone's problems */
  function summary() {
    return list.map(s => ({ id: s.id, key: s.link ? "esx:" + s.link : "bmc:" + s.id, own: !s.link, name: nameOf(s), level: levelOf(s) || (s.power === "off" ? "off" : "ok"),
      note: s.ok === false ? "Can't read its BMC" : s.power === "off" ? "Powered off" : issuesOf(s)[0]?.what || (hottest(s) ? `${Math.round(hottest(s).c)}° · ${s.watts ? s.watts + " W" : ""}`.replace(/ · $/, "") : ""),
      issues: issuesOf(s) }));
  }

  async function press(b) {
    const s = list.find(x => x.id === b.dataset.id), what = b.dataset.bmcPower;
    if (!s) return;
    const nm = nameOf(s);           // the title is plain text
    const vms = s.link ? (data?.vsphere?.vms || []).filter(m => m.host === s.link && m.power === "poweredOn").length : 0;
    const vmLine = vms ? `<p class="warn-t">${plural(vms, "VM")} still running on it.</p>` : "";
    const Q = {
      on: [`Power on ${nm}?`, "", "Power on", false],
      shutdown: [`Shut down ${nm}?`, `<p>It's asked to shut down cleanly, like a short press of its power button.</p>${vmLine}`, "Shut down", false],
      reset: [`Reset ${nm}?`, `<p>It restarts at once, without shutting down: anything running stops.</p>${vmLine}`, "Reset", true],
      off: [`Power off ${nm}?`, `<p>It's cut off at once, like holding the power button: anything running stops without shutting down.</p>${vmLine}`, "Power off", true],
    }[what];
    if (!await ask({ title: Q[0], html: Q[1], ok: Q[2], danger: Q[3] })) return;
    b.disabled = true;
    try { const r = await api("/api/bmc/power", { id: s.id, action: what }); toast(r.text + "."); setTimeout(() => out.load(), 9000); }
    catch (e) { toast(e.message, true); }
    finally { b.disabled = false; }
  }

  const out = {
    summary, section, view, has: () => list.length > 0, servers: () => list,
    nameOf: id => { const s = list.find(x => x.id === id); return s ? nameOf(s) : id; },
    async load() {
      try {
        const r = await api("/api/bmc");
        canPower = !!r.can_power;
        const j = JSON.stringify(r.servers.map(s => ({ ...s, checked: 0 })));
        list = r.servers;
        if (j !== seen) { seen = j; render(); App.changed("bmc"); }
      } catch {}
    },
    start() { this.load(); clearInterval(timer); timer = setInterval(() => { if (!document.hidden) this.load(); }, 60_000); },
    stop() { clearInterval(timer); },
    click(t) {
      const p = t.closest("[data-bmc-power]");
      if (p) { press(p); return true; }
      const rc = t.closest("[data-bmc-recheck]");
      if (rc) {
        rc.disabled = true; rc.innerHTML = `<span class="spin"></span> Checking`;
        api("/api/bmc/recheck", {}).then(r => { list = r.servers; seen = ""; render(); toast("Hardware checked."); })
          .catch(e => { toast(e.message, true); render(); });
        return true;
      }
      return false;
    },
    loadConf, renderConf,
  };

  /* ---------- Settings → Integrations → Server Hardware ---------- */
  async function loadConf() {
    try { const r = await api("/api/bmc/config"); conf = r.servers; ipmitool = r.ipmitool; } catch { conf = []; }
    renderConf();
  }
  const PROTO = { auto: "Redfish, else IPMI", redfish: "Redfish", ipmi: "IPMI over LAN" };
  function renderConf() {
    const box = $("bmc-list");
    if (!box) return;
    box.innerHTML = conf.length ? conf.map(c => `<div class="tn-conf">
        <span class="tn-conf-ico">${icon()}</span>
        <span class="tn-conf-t"><b>${esc(c.label || c.link.split(".")[0] || c.host)}</b><span class="sub">${esc([c.host, c.link ? `shows on ${c.link.split(".")[0]}` : "its own entry", PROTO[c.protocol], `as ${c.username}`].filter(Boolean).join(" · "))}</span></span>
        <button class="ghost sm" data-bmc-edit="${esc(c.id)}">Edit</button></div>`).join("")
      : `<div class="sub" style="font-size:12.5px">No servers yet.</div>`;
    $("bmc-add").hidden = conf.length >= 16;
    $("bmc-notool").hidden = ipmitool;
  }
  function form(c) {
    $("bmc-form").hidden = false; $("bmc-add").hidden = true;
    $("bmc-form").dataset.id = c?.id || "";
    $("bmc-f-title").textContent = c ? `Edit ${c.label || c.link.split(".")[0] || c.host}` : "Add a Server";
    $("bmc-label").value = c?.label || "";
    $("bmc-host").value = c ? c.host + (c.port !== 443 && c.port !== 623 ? ":" + c.port : "") : "";
    $("bmc-user").value = c?.username || "";
    $("bmc-pass").value = ""; $("bmc-pass").placeholder = c?.has_password ? "Saved (leave empty to keep it)" : "";
    $("bmc-proto").value = c?.protocol || "auto";
    $("bmc-verify").checked = !!c?.verify;
    const hosts = (data?.vsphere?.hosts || []).map(h => h.name).sort();
    if (c?.link && !hosts.includes(c.link)) hosts.push(c.link);
    $("bmc-link").innerHTML = `<option value="">Its own entry on the Servers tab</option>` + hosts.map(h => `<option value="${esc(h)}"${h === c?.link ? " selected" : ""}>On ESXi host ${esc(h)}</option>`).join("");
    $("bmc-remove").hidden = !c;
    $("bmc-msg").className = "sub"; $("bmc-msg").textContent = "";
    $("bmc-host").focus();
  }
  const fbody = () => ({ id: $("bmc-form").dataset.id || null, label: $("bmc-label").value.trim(), host: $("bmc-host").value.trim(),
    username: $("bmc-user").value.trim(), password: $("bmc-pass").value, protocol: $("bmc-proto").value,
    verify: $("bmc-verify").checked, link: $("bmc-link").value });
  function closeForm() { $("bmc-form").hidden = true; renderConf(); }
  async function send(testOnly) {
    const btn = $(testOnly ? "bmc-test" : "bmc-save"), msg = $("bmc-msg");
    btn.disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Asking the BMC…`;
    try {
      const r = await api(testOnly ? "/api/bmc/test" : "/api/bmc/save", fbody());
      const line = `Connected over ${r.via === "ipmi" ? "IPMI" : "Redfish"}${r.model ? `: ${r.model}` : ""}${r.power ? ` · powered ${r.power}` : ""} · ${plural(r.temps, "temperature")}, ${plural(r.fans, "fan")}.`;
      if (testOnly) { msg.className = "sub good"; msg.textContent = line; }
      else { toast(`${r.server.label || r.model || r.server.host} saved.`); await loadConf(); closeForm(); BMC.load(); }
    } catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; }
    finally { btn.disabled = false; }
  }
  document.addEventListener("click", async e => {
    const t = e.target;
    if (t.closest("#bmc-add")) return form(null);
    const ed = t.closest("[data-bmc-edit]");
    if (ed) return form(conf.find(c => c.id === ed.dataset.bmcEdit));
    if (t.closest("#bmc-cancel")) return closeForm();
    if (t.closest("#bmc-test")) return send(true);
    if (t.closest("#bmc-save")) return send(false);
    if (t.closest("#bmc-remove")) {
      const id = $("bmc-form").dataset.id, c = conf.find(x => x.id === id);
      if (!await ask({ title: `Remove ${c?.label || c?.host || "this server"}?`, html: "Its hardware stops showing, and its saved password is deleted.", ok: "Remove", danger: true })) return;
      try { await api("/api/bmc/remove", { id }); toast("Server removed."); await loadConf(); closeForm(); BMC.load(); }
      catch (err) { toast(err.message, true); }
    }
  }, true);      // capture: Settings stops clicks from bubbling up to the page
  return out;
})();
