/* Quick search: Ctrl+K (Cmd+K on a Mac), "/" when not typing, or the Search button. Finds VMs, servers, Proxmox
   and vCenter hosts and clusters, TrueNAS, the UPS (everything on the Servers tab), the Apps tab's links, the
   tabs and their sections (a tab lists them as pages: [[id, label]] in App.registerTab, opened as #tab/id) and
   the Settings pages, and opens the one you pick. */
const QS = (() => {
  let items = [], shown = [], sel = 0, links = null;
  const TYPE = { vm: "VM", infra: "Server", app: "App", tab: "Tab", setting: "Settings" };

  // everything there is to find, gathered when the box opens (the page's own data: nothing is fetched but the apps)
  function gather() {
    const out = [], seen = new Set();
    try {
      vsMap = vsLinks();
      const { items: its, phys } = svItems();
      const M = svModel({ items: its, phys, q: "", now: Date.now() / 1000, nHidden: 0, pendingCards: "" });
      for (const x of [...M.infra, ...(M.phys || [])]) {
        if (!x.key || seen.has(x.key)) continue;
        seen.add(x.key);
        out.push({ kind: "infra", name: x.name, sub: [x.kind, x.note].filter(Boolean).join(" · "), level: x.level, go: () => { location.hash = "servers/" + encodeURIComponent(x.key); } });
      }
      for (const x of M.vms) {
        if (!x.key || seen.has(x.key)) continue;
        seen.add(x.key);
        out.push({ kind: "vm", name: x.name, sub: [x.where ? "on " + x.where : "", x.note].filter(Boolean).join(" · "), level: x.level, also: x.key,
                   go: () => { location.hash = "servers/" + encodeURIComponent(x.key); } });
      }
    } catch { /* the servers' data isn't loaded yet */ }
    for (const l of links || []) if (l.url) out.push({ kind: "app", name: l.name || l.url, sub: l.url.replace(/^https?:\/\//, "").replace(/\/$/, ""), also: l.url,
      go: () => window.open(l.url, "_blank", "noopener") });
    for (const t of App.shown()) {
      out.push({ kind: "tab", name: t.label, sub: "Tab", go: () => showTab(t.id) });
      for (const [id, label] of t.pages || []) out.push({ kind: "tab", name: label, sub: t.label, go: () => { location.hash = `${t.id}/${id}`; } });
    }
    for (const g of App.settingsGroups) for (const [id, label] of g.items || []) out.push({ kind: "setting", name: label, sub: `Settings · ${g.title}`, go: () => openSettingsPage(id) });
    return out;
  }

  // how well a name matches: its start, a word's start, anywhere, then the letters in order
  function score(text, q) {
    const t = String(text || "").toLowerCase();
    if (!q) return 1;
    if (t.startsWith(q)) return 100 - t.length / 100;
    const w = t.search(new RegExp("[\\s._:/-]" + q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
    if (w >= 0) return 80 - w / 100;
    const i = t.indexOf(q);
    if (i >= 0) return 60 - i / 100;
    let k = 0;
    for (const ch of t) if (ch === q[k]) k++;
    return k === q.length ? 20 : 0;
  }
  const ORDER = { vm: 0, infra: 1, app: 2, tab: 3, setting: 4 };
  function filter(q) {
    q = q.trim().toLowerCase();
    if (!q) return items.filter(x => x.kind === "tab" && x.sub === "Tab").concat(items.filter(x => x.kind === "vm" && x.level !== "ok" && x.level !== "off").slice(0, 6));
    return items.map(x => ({ x, s: Math.max(score(x.name, q), score(x.also, q) * 0.9, score(x.sub, q) * 0.5) }))
      .filter(r => r.s > 0).sort((a, b) => b.s - a.s || ORDER[a.x.kind] - ORDER[b.x.kind]).slice(0, 30).map(r => r.x);
  }
  const DOT = { ok: "green", warn: "yellow", bad: "red", off: "gray" };
  function draw() {
    const q = $("qs-input").value;
    shown = filter(q);
    sel = Math.min(sel, Math.max(0, shown.length - 1));
    $("qs-list").innerHTML = shown.length ? shown.map((x, i) => `<button type="button" class="qs-row${i === sel ? " on" : ""}" role="option" id="qs-o${i}" data-qs="${i}" aria-selected="${i === sel}">
        ${x.level ? `<span class="sdot ${DOT[x.level] || "gray"}"></span>` : `<span class="qs-dotgap"></span>`}
        <span class="qs-name"><b>${esc(x.name)}</b>${x.sub ? `<span class="sub">${esc(x.sub)}</span>` : ""}</span>
        <span class="qs-kind">${TYPE[x.kind]}</span></button>`).join("")
      : `<div class="qs-none sub">Nothing called “${esc(q)}”.</div>`;
    $("qs-input").setAttribute("aria-activedescendant", shown.length ? "qs-o" + sel : "");
    document.getElementById("qs-o" + sel)?.scrollIntoView({ block: "nearest" });
  }
  function pick(i) {
    const x = shown[i];
    if (!x) return;
    close();
    x.go();
  }
  async function open() {
    if (!$("app") || $("app").hidden) return;
    items = gather();
    sel = 0;
    $("qs-input").value = "";
    openModal("qs-modal");
    draw();
    setTimeout(() => $("qs-input").focus(), 0);
    if (links === null) {               // the Apps tab's links, once a visit (they change rarely)
      try { links = (await api("/api/links")).links || []; } catch { links = []; }
      items = gather();
      if ($("qs-modal").classList.contains("open")) draw();
    }
  }
  function close() { closeModalId("qs-modal"); }

  $("qs-btn").addEventListener("click", open);
  $("qs-close").addEventListener("click", close);
  $("qs-input").addEventListener("input", () => { sel = 0; draw(); });
  $("qs-input").addEventListener("keydown", e => {
    if (e.key === "ArrowDown") { e.preventDefault(); sel = Math.min(sel + 1, shown.length - 1); draw(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); sel = Math.max(sel - 1, 0); draw(); }
    else if (e.key === "Enter") { e.preventDefault(); pick(sel); }
  });
  $("qs-list").addEventListener("click", e => { const r = e.target.closest("[data-qs]"); if (r) pick(+r.dataset.qs); });
  $("qs-modal").addEventListener("click", e => { if (e.target.id === "qs-modal") close(); });
  if (/Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent)) { $("qs-kbd").textContent = "⌘K"; $("qs-btn").title = "Search (⌘K)"; }
  document.addEventListener("keydown", e => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName) || document.activeElement?.isContentEditable;
    if ((e.key === "k" || e.key === "K") && (e.ctrlKey || e.metaKey) && !e.altKey) {
      e.preventDefault();
      if ($("qs-modal").classList.contains("open")) close(); else open();
    } else if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey && !document.querySelector(".modal.open")) {
      e.preventDefault();
      open();
    }
  });
  return { open, close, reset() { links = null; items = []; } };   // reset: at sign-out (the next person's apps)
})();
