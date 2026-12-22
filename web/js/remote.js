/* Settings → Remote access: Tailscale on the dashboard's own VM. Install it (the root service does
   that), connect with a login link (also shown as a QR code, for a phone), optionally advertise this
   VM's network as a subnet router, and keep an eye on its login expiring. See server/tailscale.py. */
"use strict";
(() => {
  let st = null, timer = null, form = null;
  const ADMIN = "https://login.tailscale.com/admin/machines";
// the subnet route: carried by this machine, on standby behind another (Tailscale uses one at a time), or waiting
const routeTxt = st => {
  const who = st.route_carrier ? esc(st.route_carrier) : "another machine";
  switch (st.route_state) {
    case "active": return `<span class="good">approved · in use</span>`;
    case "standby": return `<span class="sub" title="Tailscale routes a network through one machine at a time; this one takes over if ${who} goes offline">on standby · ${who} is carrying it${st.route_carrier_online ? "" : " (offline)"}</span>${st.route_approved ? ` · <span class="good">approved</span>` : ""}`;
    case "approved": return `<span class="good">approved</span>`;
    case "not_approved": return `<span class="warn-t">not approved yet</span> <a href="${ADMIN}" target="_blank" rel="noopener">approve it</a>`;
    default: return st.route_approved ? `<span class="good">approved</span>` : "";
  }
};
  const TS_ICO = `<svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">${[[5, 5], [12, 5], [19, 5], [5, 12], [12, 12], [19, 12], [5, 19], [12, 19], [19, 19]]
    .map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="2.4" opacity="${[1, 4, 5, 7].includes(i) ? 1 : .35}"/>`).join("")}</svg>`;

  async function load() {
    clearTimeout(timer);
    try { st = await api("/api/tailscale"); } catch (e) { $("ts-main").innerHTML = `<div class="sub warn-t">${esc(e.message)}</div>`; return; }
    if (!document.activeElement?.matches?.("#ts-main input")) render();      // not while typing in it
    const busy = ["queued", "running"].includes(st.job?.state) || st.login?.waiting || st.state === "starting";
    if (App.current().page === "settings" && App.current().sub === "tailscale") timer = setTimeout(load, busy ? 2000 : 15000);
  }

  function badge() {
    const s = st.state;
    return s === "connected" ? `<span class="badge b-ok">Connected</span>` : s === "not_installed" ? `<span class="badge b-muted">Not installed</span>`
      : s === "logged_out" ? `<span class="badge b-muted">Not signed in</span>` : s === "stopped" ? `<span class="badge b-warn">Disconnected</span>`
      : s === "needs_approval" ? `<span class="badge b-warn">Waiting for approval</span>` : `<span class="badge b-muted">${esc(s || "")}</span>`;
  }

  function settingsForm(connected) {
    const f = form || { hostname: st.name || st.hostname, advertise: st.advertise, route: st.route || st.suggest_route };
    return `<div class="row2b">
        <div class="field"><label for="ts-host">Machine name <span class="sub">(in your tailnet)</span></label><input id="ts-host" value="${esc(f.hostname || "")}" spellcheck="false" maxlength="63"></div>
        <div class="field"><label for="ts-route">This VM's network</label><input id="ts-route" value="${esc(f.route || "")}" spellcheck="false" placeholder="192.168.1.0/24"${f.advertise ? "" : " disabled"}></div>
      </div>
      <label class="check"><input type="checkbox" id="ts-adv"${f.advertise ? " checked" : ""}> Subnet router: let your tailnet reach this network through this VM</label>
      <div class="sub ts-hint">Approve the route once in the Tailscale admin console (Machines → this machine → Edit route settings). Two subnet routers for the same network back each other up. This VM's own DNS isn't changed.</div>
      <div class="sub" id="ts-msg" style="font-size:12.5px;margin:6px 0"></div>
      <div class="form-actions" style="justify-content:flex-end">
        ${connected ? `<button class="danger" id="ts-logout">Log out</button><button id="ts-down">Disconnect</button><button class="primary" id="ts-save">Save</button>`
          : `<button class="primary" id="ts-connect">Connect</button>`}</div>`;
  }

  function render() {
    if (!st) return;
    const el = $("ts-main");
    const job = st.job || {};
    const busy = ["queued", "running"].includes(job.state);
    const head = `<div class="integ-h"><span class="sv-ic net">${TS_ICO}</span><span class="integ-t"><b>Tailscale</b><span class="sub">Reach the dashboard (and, as a subnet router, your network) from anywhere</span></span><span class="sp"></span>${badge()}</div>`;
    let body = "";
    if (st.state === "not_installed") {
      body = `<div class="note" style="margin-bottom:10px">Installs Tailscale on the dashboard's VM from Tailscale's own package source, and lets the dashboard run it.
        You then connect it to your Tailscale account with a login link. Nothing is exposed to the internet.</div>
        ${busy ? `<div class="sub"><span class="spin"></span> Installing Tailscale…</div>` : job.state === "failed" && job.action === "install" ? `<div class="tn-alerts bad"><div><b>Installing failed</b> · ${esc(job.error || "")}<details data-key="ts-log"${detailsOpen("ts-log", false)}><summary>Log</summary><pre>${esc(job.log || "")}</pre></details></div></div>` : ""}
        ${st.can_change ? `<div class="form-actions" style="justify-content:flex-end"><button class="primary" id="ts-install"${busy ? " disabled" : ""}>Install Tailscale</button></div>`
          : `<div class="sub warn-t">Changes from the web page are turned off, so Tailscale can't be installed from here. Run <code>sudo ./install.sh --reconfigure</code> on the dashboard's VM and allow them.</div>`}`;
    } else if (st.state === "connected") {
      const exp = st.key_expiry, days = exp ? Math.floor((exp - Date.now() / 1000) / 86400) : null;
      const rows = [
        ["Tailnet", esc(st.tailnet || "")],
        ["Name", `${esc(st.dns_name || st.name)}`],
        ["Addresses", esc((st.ips || []).join(", "))],
        ["Login expires", exp ? `<span class="${days < 14 ? (days <= 2 ? "bad-t" : "warn-t") : ""}">${esc(new Date(exp * 1000).toLocaleDateString())} · in ${plural(Math.max(0, days), "day")}</span>
          <span class="sub"> · turn off key expiry for this machine in the <a href="${ADMIN}" target="_blank" rel="noopener">admin console</a> so it never needs a new login</span>` : "never (key expiry is off)"],
        ...(st.advertise ? [["Subnet route", `${esc(st.route)} · ${routeTxt(st)}${st.forwarding ? "" : ` · <span class="warn-t">IP forwarding is off</span>`}`]] : []),
        ["Version", esc(st.version || "")],
      ];
      body = `<dl class="ts-facts">${rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join("")}</dl>${settingsForm(true)}`;
    } else if (st.login?.url) {
      body = `<div class="ts-login"><div class="ts-qr">${(() => { try { return QR.svg(st.login.url, 168); } catch { return ""; } })()}</div>
        <div class="ts-login-t"><b>Sign in to Tailscale</b><span class="sub">Scan the code with your phone, or open the link here. This page updates when you're done.</span>
          <a href="${esc(st.login.url)}" target="_blank" rel="noopener" class="ts-link">${esc(st.login.url)}</a>
          <span class="sub"><span class="spin"></span> Waiting for you to sign in…</span>
          <div><button id="ts-cancel" class="ghost sm">Cancel</button></div></div></div>`;
    } else {
      body = `${st.state === "needs_approval" ? `<div class="tn-alerts warn"><div>Signed in; this machine is waiting for approval in the <a href="${ADMIN}" target="_blank" rel="noopener">admin console</a>.</div></div>` : ""}
        ${st.state === "stopped" ? `<div class="note" style="margin-bottom:10px">Disconnected. Connect brings it back with the settings below.</div>` : `<div class="note" style="margin-bottom:10px">Connect, then sign in with the link (or QR code) it shows.</div>`}
        ${st.login?.error ? `<div class="tn-alerts bad"><div>${esc(st.login.error)}</div></div>` : ""}
        ${st.error ? `<div class="tn-alerts bad"><div>${esc(st.error)}</div></div>` : ""}
        ${settingsForm(false)}`;
    }
    el.innerHTML = `<div class="integ ts">${head}${body}</div>`;
  }

  const body = () => ({ hostname: $("ts-host").value.trim(), advertise: $("ts-adv").checked, route: $("ts-route").value.trim() });
  async function act(path, btn, payload, done) {
    const msg = $("ts-msg");
    if (btn) btn.disabled = true;
    if (msg) { msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Working…`; }
    try { st = await api(path, payload || {}); form = null; if (done) toast(done); render(); load(); }
    catch (e) { if (msg) { msg.className = "sub warn-t"; msg.textContent = e.message; } else toast(e.message, true); if (btn) btn.disabled = false; }
  }
  document.addEventListener("click", async e => {
    const t = e.target;
    if (!t.closest?.("#ts-main")) return;
    if (t.id === "ts-install") return act("/api/tailscale/install", t, {}, "Installing Tailscale…");
    if (t.id === "ts-connect") return act("/api/tailscale/connect", t, body());
    if (t.id === "ts-save") return act("/api/tailscale/routes", t, body(), "Tailscale settings saved.");
    if (t.id === "ts-down") return act("/api/tailscale/disconnect", t, {}, "Tailscale disconnected.");
    if (t.id === "ts-cancel") return act("/api/tailscale/disconnect", t, {});
    if (t.id === "ts-logout") {
      if (!(await ask({ title: "Log Out of Tailscale?", html: "The dashboard's VM leaves your tailnet until you connect and sign in again.", ok: "Log out", danger: true }))) return;
      return act("/api/tailscale/logout", t, {}, "Logged out of Tailscale.");
    }
  });
  document.addEventListener("input", e => {
    if (!e.target.closest?.("#ts-main")) return;
    if (["ts-host", "ts-route", "ts-adv"].includes(e.target.id)) form = body();
    if (e.target.id === "ts-adv") $("ts-route").disabled = !e.target.checked;
  });
  document.addEventListener("change", e => { if (e.target.id === "ts-adv") { form = body(); $("ts-route").disabled = !e.target.checked; } });

  App.registerSettings({ title: "Remote Access", items: [["tailscale", "Tailscale"]], onOpen: () => { form = null; load(); } });
})();
