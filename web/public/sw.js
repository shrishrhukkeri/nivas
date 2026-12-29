// Shows alerts when the app is closed. Live data is never cached.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("push", (e) => {
  const d = e.data ? e.data.json() : {};
  const urgent = d.level === "critical";
  e.waitUntil(self.registration.showNotification(d.title || "NIVAS", {
    icon: "/icon-192.png", badge: "/icon-192.png", tag: `nivas-${d.id}`, requireInteraction: urgent,
    vibrate: urgent ? [400, 150, 400, 150, 400] : [120],
  }));
});
self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window" }).then((c) => (c[0] ? c[0].focus() : self.clients.openWindow("/"))));
});
