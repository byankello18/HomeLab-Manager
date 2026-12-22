/* HomeLab Manager: the Apps tab. Your own links to everything in the homelab, shown as
   an icon grid (like a phone's home screen), grouped cards, or tiles with search. Edit mode
   adds, changes, removes and drags links; Settings → Apps Page picks the layout. (It was the Home tab:
   #home still opens it.) */
"use strict";
(() => {
  // built-in icons (24×24 strokes); the names must match GLYPHS in server/links.py
  const GLYPHS = {
    server: "M3 4h18v6H3zM3 14h18v6H3zM7 7h.01M7 17h.01",
    storage: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
    network: "M2 9a15 15 0 0 1 20 0M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0M12 19.5h.01",
    globe: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3 12h18M12 3c3 3.5 3 14.5 0 18M12 3c-3 3.5-3 14.5 0 18",
    shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
    lock: "M6 11h12v10H6zM8 11V7a4 4 0 0 1 8 0v4",
    play: "M8 5v14l11-7z",
    music: "M9 18V5l12-2v13M9 18a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM21 16a3 3 0 1 1-6 0 3 3 0 0 1 6 0z",
    photo: "M3 5h18v14H3zM3 16l5-5 4 4 3-3 6 6M15.5 9.5h.01",
    camera: "M3 7h12v10H3zM15 10l6-3v10l-6-3",
    home: "M3 11l9-7 9 7M5 10v10h14V10M10 20v-5h4v5",
    download: "M12 3v12M7 10l5 5 5-5M4 20h16",
    cloud: "M7 18a5 5 0 1 1 1-9.9A6 6 0 0 1 19 10a4 4 0 0 1 0 8z",
    book: "M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2zM4 21V5",
    chart: "M3 12h4l3-8 4 16 3-8h4",
    sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
    printer: "M6 9V3h12v6M6 18H4V9h16v9h-2M6 14h12v7H6z",
    chat: "M4 5h16v11H9l-5 4z",
    terminal: "M3 4h18v16H3zM7 9l3 3-3 3M12 15h5",
    power: "M12 3v9M6.3 6.3a8 8 0 1 0 11.4 0",
    film: "M3 4h18v16H3zM7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4",
    tv: "M3 5h18v13H3zM8 21h8M12 18v3",
    game: "M6 8h12a4 4 0 0 1 0 8c-1.4 0-2.4-.8-3-2H9c-.6 1.2-1.6 2-3 2a4 4 0 0 1 0-8zM8 10.5v3M6.5 12h3M16 11h.01M18 13h.01",
    key: "M14.5 4a5.5 5.5 0 1 1 0 11 5.5 5.5 0 0 1 0-11zM10.6 13.4L3 21M6 18l2.5 2.5M8.5 15.5L11 18",
    mail: "M3 5h18v14H3zM3 6l9 7 9-7",
    calendar: "M3 5h18v16H3zM3 10h18M8 3v4M16 3v4",
    code: "M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16",
    box: "M12 2l9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10",
    cpu: "M6 6h12v12H6zM9.5 9.5h5v5h-5zM9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4",
    bolt: "M13 2L4 14h7l-1 8 9-12h-7z",
  };
  const COLORS = [["Red", "#d9475b"], ["Orange", "#e0703a"], ["Yellow", "#d6a336"], ["Green", "#3fb68b"], ["Teal", "#2aa3b8"],
                  ["Blue", "#3a7bd5"], ["Purple", "#8e6bd8"], ["Pink", "#c4527f"], ["Slate", "#5d6b7e"], ["White", "#eef1f5"], ["Black", "#14181d"]];
  const ICON_PX = 256, MAX_ICON = 300 * 1024;

  let st = null, up = {}, editing = false, timer = null, q = "";
  let form = null;            // the link being edited: { link, glyph, color, blob, blobUrl, removeIcon }
  let groupEditing = null, drag = null;

  const svg = d => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${d}"/></svg>`;
  const light = hex => { const n = parseInt(hex.slice(1), 16); return (0.299 * (n >> 16) + 0.587 * (n >> 8 & 255) + 0.114 * (n & 255)) > 170; };
  const iconStyle = color => `--c:${color};--g:${light(color) ? "#1c2128" : "#fff"}`;
  const shortUrl = u => u.replace(/^https?:\/\//i, "").replace(/\/$/, "");

  function iconHtml(l, dot = true) {
    const inner = l.icon_url ? `<img src="${esc(l.icon_url)}" alt="" draggable="false">` : svg(GLYPHS[l.glyph] || GLYPHS.globe);
    const s = st.status && up[l.id] !== undefined && dot ? `<span class="hm-dot ${up[l.id] ? "up" : "down"}" title="${up[l.id] ? "Answering" : "Not answering"}"></span>` : "";
    return `<span class="hm-icon${l.icon_url ? " has-img" : ""}" style="${iconStyle(l.color)}">${inner}${s}</span>`;
  }
  // in edit mode the link itself isn't draggable, so the whole icon is dragged rather than its address
  const linkAttrs = l => `href="${esc(l.url)}"${st.new_tab ? ` target="_blank" rel="noopener"` : ""}${editing ? ` draggable="false"` : ""}`;
  const removeBtn = l => `<button type="button" class="hm-x" data-hm-del="${esc(l.id)}" aria-label="Remove ${esc(l.name)}">−</button>`;
  const cellAttrs = l => `data-link="${esc(l.id)}"${editing ? ` draggable="true"` : ""}`;

  function appCell(l) {
    return `<div class="hm-cell" ${cellAttrs(l)}>${removeBtn(l)}
      <a class="hm-app" ${linkAttrs(l)}>${iconHtml(l)}<span class="hm-label">${esc(l.name)}</span></a></div>`;
  }
  function tileCell(l, big) {
    const known = st.status && up[l.id] !== undefined;
    const status = !known ? "" : big
      ? `<span class="hm-badge ${up[l.id] ? "up" : "down"}">${up[l.id] ? "Up" : "Not answering"}</span>`
      : `<span class="hm-sdot ${up[l.id] ? "up" : "down"}" title="${up[l.id] ? "Answering" : "Not answering"}"></span>`;
    return `<div class="hm-cell tile${big ? " big" : ""}" ${cellAttrs(l)}>${removeBtn(l)}
      <a class="hm-tile" ${linkAttrs(l)}>${iconHtml(l, false)}<span class="hm-tt"><b>${esc(l.name)}</b><span>${esc(shortUrl(l.url))}</span></span>${status}</a></div>`;
  }

  function render() {
    if (!st || !$("hm-main")) return;
    $("home-view").classList.toggle("hm-editing", editing);
    $("hm-edit").textContent = editing ? "Done" : "Edit";
    $("hm-edit").classList.toggle("primary", editing);
    document.querySelector(".hm-edit-tools").hidden = !editing;
    $("hm-add-group").hidden = st.layout !== "groups";
    $("hm-search-wrap").hidden = st.layout !== "tiles" || !st.links.length;
    if (!st.links.length && !(editing && st.layout === "groups" && st.groups.length)) {
      $("hm-main").innerHTML = `<div class="empty-state hm-empty"><h3>Your Links Go Here</h3>
        <p>Add the places you visit in your homelab: anything with a web page. Each one gets an icon you can pick or upload.</p>
        <button class="primary" data-hm-first>+ Add your first link</button></div>`;
      $("hm-edit").hidden = true;
      return;
    }
    $("hm-edit").hidden = false;
    if (st.layout === "groups") return renderGroups();
    if (st.layout === "tiles") return renderTiles();
    $("hm-main").innerHTML = `<div class="hm-grid">${st.links.map(appCell).join("")}</div>`;
  }

  function renderGroups() {
    const sections = st.groups.map(g => ({ id: g.id, name: g.name, links: st.links.filter(l => l.group === g.id) }));
    const other = st.links.filter(l => !l.group);
    if (other.length || !sections.length) sections.push({ id: "", name: sections.length ? "Other" : "Links", links: other });
    $("hm-main").innerHTML = `<div class="hm-groups">${sections.map(s => `
      <section class="hm-group" data-drop-group="${esc(s.id)}">
        <h2${editing && s.id ? ` draggable="true" data-gdrag="${esc(s.id)}"` : ""}>
          ${editing && s.id ? `<button type="button" class="hm-gname" data-hm-group="${esc(s.id)}" title="Rename or delete">${esc(s.name)} <span aria-hidden="true">✎</span></button>` : esc(s.name)}</h2>
        <div class="hm-grid">${s.links.map(appCell).join("")}
          ${!s.links.length ? `<div class="hm-gempty">${editing ? "Drag links here, or pick this group when you add one" : "No links yet"}</div>` : ""}</div>
      </section>`).join("")}</div>
      ${editing && !st.groups.length ? `<p class="sub hm-hint">Add a group to start sorting your links into cards.</p>` : ""}`;
  }

  function renderTiles() {
    const match = l => !q || (l.name + " " + l.url).toLowerCase().includes(q);
    const pinned = q ? [] : st.links.filter(l => l.pinned);
    const rest = st.links.filter(l => (q || !l.pinned) && match(l));
    $("hm-main").innerHTML = (pinned.length ? `<h2 class="hm-h">Pinned</h2><div class="hm-pinned">${pinned.map(l => tileCell(l, true)).join("")}</div>` : "")
      + (rest.length ? `${pinned.length ? `<h2 class="hm-h">All Links</h2>` : ""}<div class="hm-list">${rest.map(l => tileCell(l, false)).join("")}</div>`
         : q ? `<div class="empty-state" style="padding:40px 24px">Nothing matches “${esc(q)}”.</div>` : "");
  }

  /* ---------- loading ---------- */
  async function load() {
    clearTimeout(timer);
    // ask for the links and whether they're answering together, and draw once with both when the
    // answers come back quickly (they normally do: the server keeps the last check ready)
    const sp = api("/api/links/status").catch(() => null);
    try { st = await api("/api/links"); }
    catch (e) { $("hm-main").innerHTML = `<div class="empty-state">Couldn't load your links (${esc(e.message)})</div>`; return; }
    const got = st.status && st.links.length ? await Promise.race([sp, new Promise(r => setTimeout(r, 500))]) : null;
    if (got) up = got;
    render();
    if (st.status && st.links.length && !got) sp.then(r => { if (r) { up = r; render(); } });
    clearTimeout(timer);
    if (App.current().tab?.id === "apps" && !document.hidden) timer = setTimeout(loadStatus, 60000);
  }
  async function loadStatus() {
    clearTimeout(timer);
    if (st?.status && st.links.length) {
      try { up = await api("/api/links/status"); render(); } catch {}
    }
    if (App.current().tab?.id === "apps" && !document.hidden) timer = setTimeout(loadStatus, 60000);
  }
  async function post(path, body) {
    st = await api(path, body);
    render();
    return st;
  }

  /* ---------- add / change a link ---------- */
  function openLink(l = null, group = "") {
    if (form?.blobUrl) URL.revokeObjectURL(form.blobUrl);
    form = { link: l, glyph: l?.glyph || "globe", color: l?.color || "#3a7bd5", blob: null, blobUrl: null, removeIcon: false };
    $("lk-title").textContent = l ? `Change ${l.name}` : "Add Link";
    $("lk-save").textContent = l ? "Save" : "Add link";
    $("lk-delete").hidden = !l;
    $("lk-name").value = l?.name || "";
    $("lk-url").value = l?.url || "";
    $("lk-group-field").hidden = !st.groups.length;
    $("lk-group").innerHTML = `<option value="">Other</option>` + st.groups.map(g => `<option value="${esc(g.id)}">${esc(g.name)}</option>`).join("");
    $("lk-group").value = l ? l.group || "" : group;
    $("lk-pin-row").hidden = st.layout !== "tiles" && !l?.pinned;
    $("lk-pinned").checked = !!l?.pinned;
    $("lk-monitor").checked = l?.monitor !== false;
    $("lk-file").value = "";
    $("lk-glyphs").innerHTML = Object.entries(GLYPHS).map(([n, d]) =>
      `<button type="button" role="radio" data-glyph="${n}" aria-label="${n}" title="${n}">${svg(d)}</button>`).join("");
    $("lk-colors").innerHTML = COLORS.map(([n, c]) =>
      `<button type="button" role="radio" data-color="${c}" aria-label="${n}" title="${n}" style="background:${c}"></button>`).join("")
      + `<label class="lk-custom" title="Any color"><input type="color" id="lk-color" aria-label="Any color"><span class="sub">Any color</span></label>`;
    preview();
    openModal("link-modal");
    setTimeout(() => $(l ? "lk-url" : "lk-name").focus(), 0);
  }
  const hasPicture = () => !!form.blob || (!!form.link?.icon_url && !form.removeIcon);
  function preview() {
    const p = $("lk-preview");
    p.setAttribute("style", iconStyle(form.color));
    const src = form.blobUrl || (hasPicture() ? form.link.icon_url : null);
    p.classList.toggle("has-img", !!src);
    p.innerHTML = src ? `<img src="${esc(src)}" alt="">` : svg(GLYPHS[form.glyph]);
    $("lk-noupload").hidden = !hasPicture();
    document.querySelectorAll("#lk-glyphs [data-glyph]").forEach(b => {
      const on = !hasPicture() && b.dataset.glyph === form.glyph; b.classList.toggle("on", on); b.setAttribute("aria-checked", on); });
    document.querySelectorAll("#lk-colors [data-color]").forEach(b => {
      const on = b.dataset.color === form.color; b.classList.toggle("on", on); b.setAttribute("aria-checked", on); });
    $("lk-color").value = form.color;
  }

  /* any picture → a square PNG the size of the icon, so uploads stay small */
  async function shrink(file) {
    const url = URL.createObjectURL(file);
    try {
      const img = new Image(); img.src = url;
      try { await img.decode(); } catch { throw new Error("That file isn't a picture the browser can open"); }
      // the picture fills the whole square (a wide or tall one is trimmed at the edges, centered)
      const w = img.naturalWidth || ICON_PX, h = img.naturalHeight || ICON_PX, k = Math.max(ICON_PX / w, ICON_PX / h);
      const c = document.createElement("canvas"); c.width = c.height = ICON_PX;
      const ctx = c.getContext("2d"); ctx.imageSmoothingQuality = "high";
      ctx.drawImage(img, (ICON_PX - w * k) / 2, (ICON_PX - h * k) / 2, w * k, h * k);
      let blob = await new Promise(r => c.toBlob(r, "image/png"));
      if (blob && blob.size > MAX_ICON) blob = await new Promise(r => c.toBlob(r, "image/webp", 0.9));
      if (!blob || blob.size > MAX_ICON) throw new Error("Couldn't shrink that picture");
      return blob;
    } finally { URL.revokeObjectURL(url); }
  }

  async function saveLink(ev) {
    ev.preventDefault();
    const link = { id: form.link?.id, name: $("lk-name").value, url: $("lk-url").value, glyph: form.glyph, color: form.color,
                   group: $("lk-group").value, pinned: $("lk-pinned").checked, monitor: $("lk-monitor").checked, remove_icon: form.removeIcon && !form.blob };
    if (!link.name.trim()) { $("lk-name").focus(); return toast("Give the link a name.", true); }
    if (!link.url.trim()) { $("lk-url").focus(); return toast("Enter the address to open.", true); }
    $("lk-save").disabled = true;
    try {
      const r = await post("/api/links/save", { link });
      if (form.blob) {
        const res = await fetch(`/api/links/icon?id=${encodeURIComponent(r.saved.id)}`,
          { method: "POST", headers: { "X-Homelabmgr": "1", "Content-Type": form.blob.type }, body: form.blob });
        const j = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(res.status === 413 ? "That picture is too big" : j.error || res.statusText);
        st = j; render();
      }
      closeModalId("link-modal");
      toast(form.link ? `Saved ${r.saved.name}.` : `Added ${r.saved.name}.`);
      loadStatus();
    } catch (e) { toast(e.message, true); }
    finally { $("lk-save").disabled = false; }
  }

  async function removeLink(id) {
    const l = st.links.find(x => x.id === id); if (!l) return false;
    if (!await ask({ title: `Remove ${l.name}?`, ok: "Remove", danger: true,
        html: `<p>It comes off the Apps tab. Nothing changes on <b>${esc(shortUrl(l.url))}</b> itself.</p>` })) return false;
    try { await post("/api/links/delete", { id }); toast(`Removed ${l.name}.`); return true; }
    catch (e) { toast(e.message, true); return false; }
  }

  /* ---------- groups ---------- */
  function openGroup(g = null) {
    groupEditing = g;
    $("gp-title").textContent = g ? `Group: ${g.name}` : "Add Group";
    $("gp-save").textContent = g ? "Save" : "Add group";
    $("gp-delete").hidden = !g;
    $("gp-name").value = g?.name || "";
    openModal("group-modal");
    setTimeout(() => $("gp-name").focus(), 0);
  }
  async function saveGroup(ev) {
    ev.preventDefault();
    try {
      await post("/api/links/group-save", { group: { id: groupEditing?.id, name: $("gp-name").value } });
      closeModalId("group-modal");
    } catch (e) { toast(e.message, true); }
  }
  async function deleteGroup() {
    const g = groupEditing; if (!g) return;
    closeModalId("group-modal");
    const n = st.links.filter(l => l.group === g.id).length;
    if (!await ask({ title: `Delete the ${g.name} Group?`, ok: "Delete group", danger: true,
        html: n ? `<p>Its ${n === 1 ? "link moves" : `${n} links move`} to <b>Other</b>; no links are removed.</p>` : `<p>It has no links.</p>` })) return;
    try { await post("/api/links/group-delete", { id: g.id }); } catch (e) { toast(e.message, true); }
  }

  /* ---------- drag to arrange (edit mode) ---------- */
  function clearDrop() { document.querySelectorAll("#home-view .drop, #home-view .drop-after, #home-view .dragging").forEach(e => e.classList.remove("drop", "drop-after", "dragging")); }
  function moveLink(id, beforeId, after, group) {
    const list = st.links.filter(l => l.id !== id), me = st.links.find(l => l.id === id);
    if (!me) return;
    const target = list.find(l => l.id === beforeId);
    const g = st.layout === "groups" ? (group !== undefined ? group : target ? target.group : me.group) : me.group;
    let i = target ? list.indexOf(target) + (after ? 1 : 0) : -1;
    if (i < 0) {       // dropped on a group's empty space: after that group's last link
      const last = [...list].reverse().find(l => l.group === g);
      i = last ? list.indexOf(last) + 1 : list.length;
    }
    list.splice(i, 0, { ...me, group: g });
    st.links = list; render();
    post("/api/links/arrange", { order: list.map(l => ({ id: l.id, group: l.group })) }).catch(e => { toast(e.message, true); load(); });
  }
  const view = () => $("home-view");
  view().addEventListener("dragstart", e => {
    if (!editing) return;
    const gd = e.target.closest?.("[data-gdrag]");
    const cell = e.target.closest?.("[data-link]");
    if (gd) drag = { group: gd.dataset.gdrag };
    else if (cell) drag = { link: cell.dataset.link };
    else return;
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", drag.link || drag.group);
    if (cell) {        // the picture that follows the pointer: the whole icon or tile, as it looks
      const r = cell.getBoundingClientRect();
      e.dataTransfer.setDragImage(cell, e.clientX - r.left, e.clientY - r.top);
    }
    const el = cell || gd.closest(".hm-group");
    setTimeout(() => el.classList.add("dragging"), 0);     // after the browser has taken the drag picture
  });
  view().addEventListener("dragover", e => {
    if (!drag) return;
    const over = drag.link ? e.target.closest("[data-link]") || e.target.closest("[data-drop-group]") : e.target.closest(".hm-group");
    if (!over) return;
    e.preventDefault();
    document.querySelectorAll("#home-view .drop, #home-view .drop-after").forEach(x => { if (x !== over) x.classList.remove("drop", "drop-after"); });
    const r = over.getBoundingClientRect();
    const after = over.matches("[data-link]") && (over.classList.contains("tile") ? e.clientY > r.top + r.height / 2 : e.clientX > r.left + r.width / 2);
    over.classList.add("drop"); over.classList.toggle("drop-after", after);
  });
  view().addEventListener("drop", e => {
    if (!drag) return;
    e.preventDefault();
    const d = drag; drag = null;
    if (d.link) {
      const cell = e.target.closest("[data-link]"), grp = e.target.closest("[data-drop-group]");
      const after = !!cell?.classList.contains("drop-after");
      clearDrop();
      if (cell && cell.dataset.link === d.link) return;
      if (cell) moveLink(d.link, cell.dataset.link, after);
      else if (grp) moveLink(d.link, null, false, grp.dataset.dropGroup);
    } else {
      const sec = e.target.closest(".hm-group"); clearDrop();
      const to = sec?.dataset.dropGroup;
      if (!to || to === d.group) return;
      const ids = st.groups.map(g => g.id).filter(id => id !== d.group);
      ids.splice(ids.indexOf(to), 0, d.group);
      st.groups = ids.map(id => st.groups.find(g => g.id === id)); render();
      post("/api/links/group-order", { ids }).catch(err => { toast(err.message, true); load(); });
    }
  });
  view().addEventListener("dragend", () => { drag = null; clearDrop(); });

  /* ---------- clicks ---------- */
  view().addEventListener("click", async e => {
    const t = e.target;
    if (!(t instanceof Element)) return;
    const del = t.closest("[data-hm-del]");
    if (del) { e.preventDefault(); return removeLink(del.dataset.hmDel); }
    if (t.closest("[data-hm-first]")) { editing = true; render(); return openLink(); }
    const gn = t.closest("[data-hm-group]");
    if (gn) return openGroup(st.groups.find(g => g.id === gn.dataset.hmGroup));
    const cell = t.closest("[data-link]");
    if (cell && editing) { e.preventDefault(); return openLink(st.links.find(l => l.id === cell.dataset.link)); }
  });
  $("hm-edit").addEventListener("click", () => { editing = !editing; render(); });
  $("hm-add").addEventListener("click", () => openLink());
  $("hm-add-group").addEventListener("click", () => openGroup());
  $("hm-search").addEventListener("input", () => { q = $("hm-search").value.trim().toLowerCase(); render(); });

  $("link-form").addEventListener("submit", saveLink);
  $("lk-delete").addEventListener("click", async () => {
    const id = form?.link?.id; if (!id) return;
    closeModalId("link-modal");
    if (!await removeLink(id)) openLink(st.links.find(l => l.id === id));
  });
  $("lk-upload").addEventListener("click", () => $("lk-file").click());
  $("lk-file").addEventListener("change", async () => {
    const f = $("lk-file").files[0]; if (!f) return;
    try {
      const blob = await shrink(f);
      if (form.blobUrl) URL.revokeObjectURL(form.blobUrl);
      form.blob = blob; form.blobUrl = URL.createObjectURL(blob); form.removeIcon = false;
      if (!$("lk-name").value.trim()) $("lk-name").value = f.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " ").slice(0, 40);
      preview();
    } catch (err) { toast(err.message, true); }
    $("lk-file").value = "";
  });
  $("lk-noupload").addEventListener("click", () => {
    if (form.blobUrl) URL.revokeObjectURL(form.blobUrl);
    form.blob = form.blobUrl = null; form.removeIcon = true; preview();
  });
  $("lk-glyphs").addEventListener("click", e => {
    const b = e.target.closest("[data-glyph]"); if (!b) return;
    if (form.blobUrl) URL.revokeObjectURL(form.blobUrl);
    form.glyph = b.dataset.glyph; form.blob = form.blobUrl = null;
    if (form.link?.icon_url) form.removeIcon = true;
    preview();
  });
  $("lk-colors").addEventListener("click", e => { const b = e.target.closest("[data-color]"); if (b) { form.color = b.dataset.color; preview(); } });
  $("lk-colors").addEventListener("input", e => { if (e.target.id === "lk-color") { form.color = e.target.value.toLowerCase(); preview(); } });
  $("group-form").addEventListener("submit", saveGroup);
  $("gp-delete").addEventListener("click", deleteGroup);

  /* ---------- Settings → Apps Page ---------- */
  async function openHomeSettings() {
    try { if (!st) st = await api("/api/links"); } catch { return; }
    document.querySelectorAll("input[name=hm-layout]").forEach(r => r.checked = r.value === st.layout);
    $("hm-opt-status").checked = st.status; $("hm-opt-newtab").checked = st.new_tab;
  }
  async function saveOption(body, msg) {
    try { await post("/api/links/options", body); toast(msg); if (body.status) loadStatus(); }
    catch (e) { toast(e.message, true); openHomeSettings(); }
  }
  document.querySelectorAll("input[name=hm-layout]").forEach(r => r.addEventListener("change", () => {
    if (r.checked) saveOption({ layout: r.value }, `Apps uses the ${r.value[0].toUpperCase() + r.value.slice(1)} layout.`);
  }));
  $("hm-opt-status").addEventListener("change", e => saveOption({ status: e.target.checked }, "Saved."));
  $("hm-opt-newtab").addEventListener("change", e => saveOption({ new_tab: e.target.checked }, "Saved."));

  App.registerTab({
    id: "apps", aliases: ["home"], icon: "M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h6v6h-6z", label: "Apps", view: "home-view",
    start() {}, stop() { clearTimeout(timer); }, reset() { st = null; up = {}; editing = false; },
    refresh() { if (App.current().tab?.id === "apps") loadStatus(); },
    render, onShow: load,
  });
  App.registerSettings({ title: "Apps", items: [["home", "Apps Page"]], onOpen: openHomeSettings });
})();
