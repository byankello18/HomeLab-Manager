/* HomeLab Manager: the Network tab. It holds two sections, DNS (dns.js) and Sites (sites.js), with
   a switch at the top; one shows at a time. Addresses: #network/dns and #network/sites. The old #dns and
   #sites still work and open their section. With no section in the address, the last one used opens. */
"use strict";
(() => {
  const KEY = "homelabmgr-net";
  const ORDER = ["dns", "sites"];
  const list = () => (App.sections.network || []).slice().sort((a, b) => ORDER.indexOf(a.id) - ORDER.indexOf(b.id));
  let last = "";
  try { last = localStorage.getItem(KEY) || ""; } catch {}

  // which section the address asks for, else the last one used, else the first
  function section() {
    const [a, b] = location.hash.replace(/^#\/?/, "").split("/");
    const ids = list().map(s => s.id);
    if (ids.includes(a)) return a;
    if (a === "network" && ids.includes(b)) return b;
    return ids.includes(last) ? last : ids[0];
  }
  const each = fn => list().forEach(s => { try { fn(s); } catch (e) { console.error(s.id, e); } });

  function bar() {
    const cur = section();
    $("net-seg").innerHTML = list().map(s => `<button type="button" role="tab" data-net="${esc(s.id)}" aria-selected="${s.id === cur}" class="${s.id === cur ? "on" : ""}">${esc(s.label)}</button>`).join("");
  }
  function show() {
    const cur = section();
    last = cur; try { localStorage.setItem(KEY, cur); } catch {}
    bar();
    for (const s of list()) $(s.view).hidden = s.id !== cur;
    $("network-view").dataset.on = cur;     // the switch lines up with the section's own width
    each(s => { if (s.id !== cur) s.stop?.(); });
    list().find(s => s.id === cur)?.onShow?.();
  }

  document.addEventListener("click", e => {
    const b = e.target instanceof Element && e.target.closest("[data-net]");
    if (!b) return;
    history.replaceState(null, "", "#network/" + b.dataset.net);
    show();
  });

  App.registerTab({
    id: "network", label: "Network", view: "network-view", aliases: ["dns", "sites"],
    pages: [["dns", "DNS"], ["sites", "Sites"]],     // for quick search (#network/<id>)
    icon: "M12 3v6M5 21v-4h14v4M12 13v4M9 9h6v4H9zM3 21h4M17 21h4",
    section,
    start() { each(s => s.start?.()); }, stop() { each(s => s.stop?.()); }, reset() { each(s => s.reset?.()); },
    refresh() { each(s => s.refresh?.()); },
    render() { each(s => s.render?.()); },
    onShow: show,
  });
})();
