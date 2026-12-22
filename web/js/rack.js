/* HomeLab Manager: the Rack tab. The rack itself is its own page, rack.html (the drawing, the editor and
   the phone views), shown here in a frame that fills the space under the top bar. The two talk by messages:
     from the page:  hlm-rack-ready, hlm-open {hash} (go somewhere in the app), hlm-linked, hlm-signin
     to the page:    hlm-rack-active {on} (asks for live readings only while the tab is open),
                     hlm-rack-select {src} (#rack/<source>, from "Show in rack" on the Servers tab)
   RACK.link(key) gives the Servers tab a "Show in rack" button for a UPS, ESXi host or TrueNAS that's in the rack. */
"use strict";
const RACK = (() => {
  let frame = null, ready = false, want = "", inRack = new Set(), checked = 0;

  const isOpen = () => App.current().page === "tab" && App.current().tab?.id === "rack";
  const post = m => { if (ready) frame?.contentWindow?.postMessage(m, location.origin); };

  // what's linked in the rack, for "Show in rack" (asked again at most once a minute, and when the rack says so)
  async function loadLinked(force = false) {
    if (!force && Date.now() - checked < 60000) return;
    checked = Date.now();
    try {
      const r = await api("/api/rack");
      const s = new Set();
      for (const d of r.devs || []) { if (d.src) s.add(d.src); for (const it of d.items || []) if (it.src) s.add(it.src); }
      const changed = s.size !== inRack.size || [...s].some(x => !inRack.has(x));
      inRack = s;
      if (changed && App.current().tab?.id === "servers") App.each(t => t.id === "servers" && t.render?.());
    } catch { /* signed out, or no rack yet */ }
  }

  // the frame fills the window under the top bar (and above the phone's tab bar). The top bar can still be
  // settling when the tab opens, so this runs again whenever the page around it changes size.
  function size() {
    if (!frame || $("rack-view").hidden) return;
    // measured on screen, then turned back into page units: the app can zoom the whole page (on phones)
    const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
    const top = frame.getBoundingClientRect().top + window.scrollY;
    const pad = (parseFloat(getComputedStyle(document.body).paddingBottom) || 0) * zoom;     // room the page keeps for the phone's tab bar
    const bar = Math.max(pad, App.isPhone() ? ($("tabnav")?.getBoundingClientRect().height || 0) : 0);
    const h = Math.max(320, Math.floor((window.innerHeight - top - bar) / zoom)) + "px";
    if (frame.style.height !== h) frame.style.height = h;
  }
  new ResizeObserver(() => size()).observe(document.body);

  function show() {
    if (!frame) {
      frame = document.createElement("iframe");
      frame.id = "rack-frame"; frame.title = "Rack";
      frame.src = "rack.html?v=" + encodeURIComponent(document.querySelector(".ver")?.textContent.replace(/^v/, "") || "");
      $("rack-view").appendChild(frame);
      frame.addEventListener("load", size);
    }
    // #rack/<source>: select that device once the page is up
    const m = location.hash.match(/^#rack\/(.+)$/);
    if (m) { want = decodeURIComponent(m[1]); history.replaceState(null, "", "#rack"); }
    size(); requestAnimationFrame(size); setTimeout(size, 400);
    post({ type: "hlm-rack-active", on: true });
    if (want && ready) { post({ type: "hlm-rack-select", src: want }); want = ""; }
  }

  window.addEventListener("message", e => {
    if (e.origin !== location.origin || !frame || e.source !== frame.contentWindow || !e.data || typeof e.data !== "object") return;
    const m = e.data;
    if (m.type === "hlm-rack-ready") {
      ready = true;
      post({ type: "hlm-rack-active", on: isOpen() });
      if (want) { post({ type: "hlm-rack-select", src: want }); want = ""; }
    }
    if (m.type === "hlm-open" && typeof m.hash === "string" && /^#[\w/:%.-]*$/.test(m.hash)) location.hash = m.hash;
    if (m.type === "hlm-linked") loadLinked(true);
    if (m.type === "hlm-signin") location.reload();
  });
  window.addEventListener("hashchange", () => post({ type: "hlm-rack-active", on: isOpen() }));
  window.addEventListener("resize", size);

  App.registerTab({
    id: "rack", label: "Rack", view: "rack-view",
    icon: "M5 3h14v18H5zM8 7h8M8 11h8M8 15h8M7 21v1M17 21v1",
    start() { loadLinked(); }, stop() { post({ type: "hlm-rack-active", on: false }); }, reset() { inRack = new Set(); checked = 0; },
    refresh() {}, render() { size(); }, onShow: show,
  });

  return {
    link(key) {
      if (App.hidden.has("rack")) return "";
      loadLinked();
      return inRack.has(key) ? `<button type="button" class="ghost sm" data-rack-show="${esc(key)}">Show in rack</button>` : "";
    },
  };
})();

document.addEventListener("click", e => {
  const b = e.target instanceof Element && e.target.closest("[data-rack-show]");
  if (b) location.hash = "rack/" + encodeURIComponent(b.dataset.rackShow);
});
