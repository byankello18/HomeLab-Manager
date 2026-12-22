/* Plex: Settings → Integrations → Plex (the server, its token, the VM it runs on), and Now Playing on the
   Dashboard tab and on that VM's card. server/plex.py asks Plex; the token never comes to the page, and posters
   come through /api/plex/thumb. While Now Playing is on screen it's refreshed every 10 seconds, in place. */
"use strict";
const PLEX = (() => {
  let conf = null, st = null, timer = null, loading = null, signing = null;

  /* ---------- the VMs it can be linked to: the Servers tab's VMs ---------- */
  function vmList() {
    const linked = new Set([...(typeof vsMap !== "undefined" ? vsMap.values() : [])].map(v => v?.id).filter(Boolean));
    const os = (data?.hosts || []).map(h => ({ key: h.host, name: typeof dn === "function" ? dn(h.host) : h.host }));
    const vc = (vs()?.vms || []).filter(m => !linked.has(m.id)).map(m => ({ key: "vc:" + m.id, name: m.name }));
    return [...os, ...vc].sort((a, b) => a.name.localeCompare(b.name));
  }
  const vmName = key => vmList().find(v => v.key === key)?.name || key;

  /* ---------- Now Playing ---------- */
  const left = s => {
    const r = Math.max(0, s.duration - s.pos);
    if (!s.duration) return "";
    const h = Math.floor(r / 3600), m = Math.ceil((r % 3600) / 60);
    return h ? `${h} h ${m} min left` : `${Math.max(1, m)} min left`;
  };
  const mbps = kb => kb ? (kb >= 1000 ? `${(kb / 1000).toFixed(kb >= 10000 ? 0 : 1)} Mbps` : `${kb} kbps`) : "";
  const DEC = { "direct play": ["b-ok", "Direct Play"], "direct stream": ["b-muted", "Direct Stream"], transcode: ["b-warn", "Transcode"] };

  function row(s) {
    const [cls, word] = DEC[s.decision] || DEC["direct play"];
    const pct = s.duration ? Math.min(100, 100 * s.pos / s.duration) : 0;
    const meta = [s.res, s.decision === "transcode" ? s.reason : "", mbps(s.bandwidth), s.local ? "" : "Remote"].filter(Boolean);
    const poster = s.thumb ? `<img class="px-poster${s.kind === "track" ? " sq" : ""}" src="/api/plex/thumb?p=${encodeURIComponent(s.thumb)}&amp;w=120" alt="" loading="lazy">`
      : `<span class="px-poster none${s.kind === "track" ? " sq" : ""}">${svIcon("play", 18)}</span>`;
    return `<div class="px-row ${s.state === "playing" ? "playing" : "paused"}">${poster}
      <div class="px-main">
        <div class="px-t"><b title="${esc(s.name)}">${esc(s.name)}</b>${s.state === "playing" ? `<span class="px-live" title="Playing"></span>` : `<span class="badge b-muted">${s.state === "buffering" ? "Buffering" : "Paused"}</span>`}</div>
        ${s.sub ? `<div class="px-sub" title="${esc(s.sub)}">${esc(s.sub)}</div>` : ""}
        <div class="px-who"><span><b>${esc(s.user)}</b>${s.device ? ` · ${esc(s.device)}` : ""}</span><span class="sub px-left">${esc(left(s))}</span></div>
        <div class="px-bar" role="progressbar" aria-valuenow="${Math.round(pct)}" aria-valuemin="0" aria-valuemax="100"><i style="width:${pct.toFixed(1)}%"></i></div>
        <div class="px-foot"><span class="badge ${cls}" title="${s.decision === "transcode" ? "Plex is converting it on the fly" + (s.hw ? ", with hardware acceleration" : "") : s.decision === "direct stream" ? "Repackaged for the device, picture untouched" : "Played as it is"}">${word}${s.decision === "transcode" && s.hw ? " · HW" : ""}</span>
          ${meta.length ? `<span class="sub">${esc(meta.join(" · "))}</span>` : ""}</div>
      </div></div>`;
  }
  function rows() {
    if (!st) return `<div class="sub px-empty"><span class="spin"></span> Asking Plex…</div>`;
    if (st.ok === false) return `<div class="warn-t px-empty">Plex isn't answering: ${esc(st.error || "no answer")}</div>`;
    const ss = st.sessions || [];
    return ss.length ? `<div class="px-list">${ss.map(row).join("")}</div>` : `<div class="sub px-empty">Nothing playing</div>`;
  }
  function meta() {
    if (!st || st.ok === false) return "";
    const ss = st.sessions || [], n = ss.filter(s => s.state === "playing").length, tc = ss.filter(s => s.decision === "transcode").length;
    if (!ss.length) return "Nothing playing";
    return [`${n} playing`, ss.length > n ? `${ss.length - n} paused` : "", tc ? `${tc} transcoding` : ""].filter(Boolean).join(" · ");
  }
  function patch() {
    document.querySelectorAll("[data-px]").forEach(el => {
      const h = el.dataset.px === "meta" ? esc(meta()) : rows();
      if (el._px !== h) { el._px = h; el.innerHTML = h; }
    });
  }
  const onScreen = () => [...document.querySelectorAll("[data-px]")].some(el => el.offsetParent !== null);
  async function poll(fresh = true) {
    if (!conf?.configured) return;
    try { st = await api("/api/plex" + (fresh ? "?fresh=1" : "")); } catch { return; }
    patch();
  }
  function tick() {
    clearInterval(timer);
    timer = setInterval(() => { if (!document.hidden && onScreen()) poll(); }, 10_000);
  }

  /* ---------- Settings → Integrations → Plex ---------- */
  function show() {
    const box = $("px-show");
    if (box) box.innerHTML = conf?.configured ? `<div class="tn-conf"><span class="tn-conf-ico">${svIcon("play", 20)}</span>
        <span class="tn-conf-t"><b>${esc(st?.server?.name || "Plex")}</b><span class="sub">${esc([conf.url, st?.server?.version ? "Plex " + st.server.version : "",
          conf.vm ? "on " + vmName(conf.vm) : "no VM linked"].filter(Boolean).join(" · "))}</span></span>
        <button class="ghost sm" id="px-edit">Edit</button></div>`
      : `<button id="px-add" type="button">Set up Plex</button>`;
    const b = $("integ-st-plex");
    if (b) { b.className = `badge integ-st ${conf?.configured ? "b-ok" : "b-muted"}`; b.textContent = conf?.configured ? "Connected" : "Not set up"; }
  }
  function form() {
    $("px-form").hidden = false; $("px-show").hidden = true;
    $("px-url").value = conf?.url || "";
    acct();
    const vms = vmList();
    $("px-vm").innerHTML = `<option value="">Not linked</option>` + vms.map(v => `<option value="${esc(v.key)}">${esc(v.name)}</option>`).join("")
      + (conf?.vm && !vms.some(v => v.key === conf.vm) ? `<option value="${esc(conf.vm)}">${esc(conf.vm)} (not on the Servers tab)</option>` : "");
    $("px-vm").value = conf?.vm || "";
    $("px-verify").checked = !!conf?.verify; verifyShown();
    $("px-remove").hidden = !conf?.configured; $("px-msg").className = "sub"; $("px-msg").textContent = "";
    $("px-url").focus();
  }
  function acct() {
    const on = !!conf?.signed_in;
    $("px-acct").innerHTML = on ? `<span class="sdot ok"></span> Signed in to Plex. <span class="sub">Sign in again only to use a different account.</span>`
      : `<span class="sdot off"></span> Not signed in yet. <span class="sub">Fill in the address, then sign in: a Plex page opens to approve it.</span>`;
    $("px-signin").className = on ? "" : "primary"; $("px-signin").textContent = on ? "Sign in again" : "Sign in with Plex";
    $("px-save").hidden = $("px-test").hidden = !on;
  }
  const verifyShown = () => { $("px-verify-l").hidden = !/^https:/i.test($("px-url").value.trim()); };
  function closeForm() { stopSignin(); $("px-form").hidden = true; $("px-show").hidden = false; show(); }
  const body = () => ({ url: $("px-url").value.trim(), vm: $("px-vm").value, verify: !$("px-verify-l").hidden && $("px-verify").checked });

  /* Sign in with Plex: plex.tv gives a code, you approve it on Plex's page, the dashboard waits for that */
  function stopSignin() { if (signing) { clearTimeout(signing.t); signing = null; } $("px-signin").disabled = false; }
  async function startSignin() {
    const msg = $("px-msg");
    const win = window.open("", "_blank");             // opened now, while it's still your click (else it's blocked)
    $("px-signin").disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Asking plex.tv…`;
    let r;
    try { r = await api("/api/plex/signin", body()); }
    catch (e) { win?.close(); stopSignin(); msg.className = "sub warn-t"; msg.textContent = e.message; return; }
    if (win) { win.opener = null; win.location.href = r.link; }
    msg.innerHTML = `<span class="spin"></span> Approve it on the Plex page${win ? " that opened" : ""}, then come back here.
      <a href="${esc(r.link)}" target="_blank" rel="noopener">Open the Plex page</a>`;
    const until = Date.now() + r.expires * 1000;
    signing = { t: 0 };
    const check = async () => {
      if (!signing) return;
      let c;
      try { c = await api("/api/plex/signin-check", {}); }
      catch (e) { stopSignin(); msg.className = "sub warn-t"; msg.textContent = e.message; return; }
      if (c.state === "done") {
        stopSignin(); conf = c.conf; st = null; toast(`Signed in to ${c.server?.name || "Plex"}.`);
        closeForm(); await poll(false); show(); App.changed("plex"); return;
      }
      if (c.state === "failed" || c.state === "expired" || c.state === "none" || Date.now() > until) {
        stopSignin(); msg.className = "sub warn-t";
        msg.textContent = c.state === "failed" ? c.error : "The sign-in ran out of time. Try again."; return;
      }
      signing.t = setTimeout(check, 2000);
    };
    signing.t = setTimeout(check, 2000);
  }
  async function go(btn, fn) {
    const msg = $("px-msg");
    btn.disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Asking Plex…`;
    try { await fn(); } catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; }
    finally { btn.disabled = false; }
  }
  document.addEventListener("input", e => { if (e.target.id === "px-url") verifyShown(); });
  document.addEventListener("click", async e => {
    const t = e.target;
    if (t.closest("#px-add") || t.closest("#px-edit")) return form();
    if (t.closest("#px-cancel")) return closeForm();
    if (t.closest("#px-signin")) return startSignin();
    if (t.closest("#px-test")) return go($("px-test"), async () => {
      const r = await api("/api/plex/test", body());
      $("px-msg").className = "sub good"; $("px-msg").textContent = `Connected to ${r.name}${r.version ? ` (Plex ${r.version})` : ""}.`;
    });
    if (t.closest("#px-save")) return go($("px-save"), async () => {
      conf = await api("/api/plex/save", body());
      st = null; toast("Plex saved."); closeForm(); await poll(false); show(); App.changed("plex");
    });
    if (t.closest("#px-remove")) {
      if (!await ask({ title: "Remove Plex?", html: "The dashboard forgets its Plex sign-in and Now Playing goes away. Playback already recorded stays for the weekly summary.<br><br>To revoke its access completely, also remove it under <b>Authorized Devices</b> in Plex.", ok: "Remove", danger: true })) return;
      try { conf = await api("/api/plex/remove", {}); st = null; toast("Plex removed."); closeForm(); App.changed("plex"); }
      catch (err) { toast(err.message, true); }
    }
  }, true);      // capture: Settings stops clicks from bubbling up to the page

  /* ---------- what the other tabs draw ---------- */
  const out = {
    get: () => st,
    configured: () => !!conf?.configured,
    async loadConf() {
      try { conf = await api("/api/plex/config"); } catch { conf = conf || null; }
      show();
      return conf;
    },
    reset() { conf = null; st = null; loading = null; },
    /* the Dashboard tab's card */
    dashCard(card, head) {
      if (!conf?.configured) return "";
      return card("db-plex", "Now Playing", `${head("plex", "play", "Now Playing", `<span class="db-meta" data-px="meta">${esc(meta())}</span>`,
        conf.vm ? `#servers/${encodeURIComponent(conf.vm)}` : "")}<div data-px="list">${rows()}</div>`);
    },
    /* a section on the VM card Plex runs on (keys: that card's keys: its host name and its vCenter id) */
    vmSection(keys, secTitle) {
      if (!conf?.configured || !conf.vm || !keys.filter(Boolean).includes(conf.vm)) return "";
      return `<div class="section px-sec"><div class="section-head">${secTitle("play", "Now Playing")}<div class="actions"><span class="sub" data-px="meta">${esc(meta())}</span></div></div>
        <div data-px="list">${rows()}</div></div>`;
    },
  };
  // once signed in (the first data from the server), and again after signing in as someone else
  document.addEventListener("hlm:data", e => {
    if (conf || loading || e.detail === "plex") return;
    loading = (async () => { await out.loadConf(); if (conf?.configured) { await poll(false); App.changed("plex"); } })().finally(() => { if (!conf) loading = null; });
  });
  tick();
  return out;
})();
