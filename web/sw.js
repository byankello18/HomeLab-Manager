/* HomeLab Manager: the service worker. It only does alerts: the browser wakes it when an
   alert arrives (Web Push, even with the dashboard closed), it shows the notification, and a tap
   opens the right page. Nothing is cached; the dashboard always loads fresh. */
"use strict";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

self.addEventListener("push", e => {
  let m = {};
  try { m = e.data ? e.data.json() : {}; } catch { m = { title: "Alert", body: e.data ? e.data.text() : "" }; }
  const bad = m.level === "bad";
  e.waitUntil(self.registration.showNotification(m.title || "HomeLab Manager", {
    body: m.body || "",
    tag: m.tag || undefined,                 // a newer alert about the same thing replaces the older one
    renotify: !!m.tag,
    requireInteraction: bad,                 // red ones stay until you look
    icon: `/api/brand/icon?s=192${m.v ? "&v=" + m.v : ""}`,      // the logo (v: it changed since)
    badge: `/api/brand/icon?s=badge${m.v ? "&v=" + m.v : ""}`,  // its outline, in the status bar
    timestamp: m.t ? m.t * 1000 : Date.now(),
    data: { url: m.url || "/#monitoring" },
  }));
});

self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || "/#monitoring", self.location.origin).href;
  e.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const w = wins.find(c => new URL(c.url).origin === self.location.origin);
    if (w) { await w.focus(); return w.navigate(url).catch(() => null); }
    return self.clients.openWindow(url);
  })());
});
