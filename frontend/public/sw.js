// Service worker: shows the incoming-call notification when the tab is closed.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (_) {}
  const callId = data.call_id || 0;
  event.waitUntil(
    self.registration.showNotification(data.title || "Incoming call", {
      body: data.body || "Incoming call",
      tag: "call-" + callId,
      requireInteraction: true,
      renotify: true,
      vibrate: [400, 200, 400, 200, 400],
      data: { call_id: callId },
    })
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const callId = event.notification.data && event.notification.data.call_id;
  const url = callId ? "/call/" + callId : "/";
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const client of list) {
        if ("focus" in client) {
          client.postMessage({ type: "open-call", call_id: callId });
          return client.focus();
        }
      }
      return self.clients.openWindow(url);
    })
  );
});
