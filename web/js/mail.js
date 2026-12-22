/* Email: Settings → Integrations → Email (the mail server), and what Monitoring → Weekly Summary needs to know
   about it. server/mailer.py sends; the password never comes back to the page. */
"use strict";
const MAIL = (() => {
  let conf = null;
  const out = {
    get: () => conf,
    async load() {
      try { conf = await api("/api/mail/config"); } catch { conf = conf || null; }
      show(); App.changed("mail");
      return conf;
    },
  };

  function show() {
    const box = $("ml-show");
    if (!box) return;
    const s = conf?.smtp;
    box.innerHTML = s ? `<div class="tn-conf"><span class="tn-conf-ico">${svIcon("mail", 20)}</span>
        <span class="tn-conf-t"><b>${esc(s.host)}</b><span class="sub">${esc([`port ${s.port}`, { starttls: "STARTTLS", ssl: "SSL/TLS", none: "no encryption" }[s.security],
          s.username ? `as ${s.username}` : "no sign-in", `from ${s.from}`, `to ${s.to.join(", ")}`].join(" · "))}</span></span>
        <button class="ghost sm" id="ml-edit">Edit</button></div>`
      : `<button id="ml-add" type="button">Set up email</button>`;
    const st = $("integ-st-mail");
    if (st) { st.className = `badge integ-st ${s ? "b-ok" : "b-muted"}`; st.textContent = s ? "Set up" : "Not set up"; }
  }
  function form() {
    const s = conf?.smtp;
    $("ml-form").hidden = false; $("ml-show").hidden = true;
    $("ml-host").value = s?.host || ""; $("ml-sec").value = s?.security || "starttls"; $("ml-port").value = s?.port || "";
    $("ml-user").value = s?.username || ""; $("ml-pass").value = ""; $("ml-pass").placeholder = s?.has_password ? "Saved (leave empty to keep it)" : "";
    $("ml-from").value = s?.from || ""; $("ml-to").value = (s?.to || []).join(", ");
    $("ml-remove").hidden = !s; $("ml-msg").className = "sub"; $("ml-msg").textContent = "";
    $("ml-host").focus();
  }
  function closeForm() { $("ml-form").hidden = true; $("ml-show").hidden = false; show(); }
  const body = () => ({ host: $("ml-host").value.trim(), security: $("ml-sec").value, port: $("ml-port").value.trim() || null,
    username: $("ml-user").value.trim(), password: $("ml-pass").value, from: $("ml-from").value.trim(), to: $("ml-to").value });
  async function go(btn, fn) {
    const msg = $("ml-msg");
    btn.disabled = true; msg.className = "sub"; msg.innerHTML = `<span class="spin"></span> Talking to the mail server…`;
    try { await fn(); } catch (e) { msg.className = "sub warn-t"; msg.textContent = e.message; }
    finally { btn.disabled = false; }
  }
  document.addEventListener("change", e => {
    if (e.target.id === "ml-sec" && !$("ml-port").value) $("ml-port").placeholder = e.target.value === "ssl" ? "465" : e.target.value === "none" ? "25" : "587";
  });
  document.addEventListener("click", async e => {
    const t = e.target;
    if (t.closest("#ml-add") || t.closest("#ml-edit")) return form();
    if (t.closest("#ml-cancel")) return closeForm();
    if (t.closest("#ml-test")) return go($("ml-test"), async () => {
      await api("/api/mail/test", body());
      $("ml-msg").className = "sub good"; $("ml-msg").textContent = `Sent. Check ${body().to.split(/[,;\s]+/)[0] || "the inbox"} (and its spam folder).`;
    });
    if (t.closest("#ml-save")) return go($("ml-save"), async () => {
      conf = await api("/api/mail/save", body()); toast("Email saved."); closeForm(); App.changed("mail");
    });
    if (t.closest("#ml-remove")) {
      if (!await ask({ title: "Remove the mail server?", html: "Its saved password is deleted, and the weekly summary stops.", ok: "Remove", danger: true })) return;
      try { conf = await api("/api/mail/remove", {}); toast("Email removed."); closeForm(); App.changed("mail"); }
      catch (err) { toast(err.message, true); }
    }
  }, true);      // capture: Settings stops clicks from bubbling up to the page
  return out;
})();
