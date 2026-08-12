// AutoSu Studio Service Worker — for browser push notifications (A2 feature)
//
// Handles:
// - Push events from backend (when job completes)
// - Notification click events (open the job detail page)
// - Skip waiting for immediate activation
//
// Backend integration: the FastAPI app publishes to /api/notifications/push
// (a stub endpoint that can be wired to a real push service like OneSignal
// or FCM later). For now, browser-side Notification API is used directly.

const CACHE_NAME = 'autosu-v1';
const urlsToCache = [
  '/',
  '/static/index.html',
];

self.addEventListener('install', (event) => {
  // Activate immediately
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(urlsToCache).catch(() => {
        // Cache failures are non-fatal
      });
    })
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

// Handle push events from server (when wired up)
self.addEventListener('push', (event) => {
  let payload = {
    title: 'AutoSu Studio',
    body: 'You have a new notification',
    icon: '/static/favicon.ico',
    badge: '/static/favicon.ico',
    data: { url: '/#/jobs' },
  };

  if (event.data) {
    try {
      payload = { ...payload, ...event.data.json() };
    } catch (e) {
      payload.body = event.data.text();
    }
  }

  event.waitUntil(
    self.registration.showNotification(payload.title, {
      body: payload.body,
      icon: payload.icon,
      badge: payload.badge,
      data: payload.data,
      tag: payload.tag || 'autosu-default',
      requireInteraction: false,
    })
  );
});

// Handle notification click — open the relevant job
self.addEventListener('notificationclick', (event) => {
  event.notification.close();

  const data = event.notification.data || {};
  const url = data.url || '/#/jobs';

  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true }).then((clientList) => {
      // Focus existing window if one is open
      for (const client of clientList) {
        if ('focus' in client) {
          client.focus();
          if ('navigate' in client) {
            return client.navigate(url);
          }
          return client;
        }
      }
      // Open new window
      if (clients.openWindow) {
        return clients.openWindow(url);
      }
    })
  );
});
