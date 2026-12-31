// Shows notifications and an offline page. Financial data is never cached here.
const OFFLINE = '/offline.html';
const CACHE = 'offline-v2';

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.add(OFFLINE)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => event.waitUntil(
  caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()),
));

self.addEventListener('fetch', (event) => {
  if (event.request.mode !== 'navigate') return;
  event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)));
});

self.addEventListener('push', (event) => {
  let data = {};
  try { data = event.data.json(); } catch { /* still show something: iOS revokes silent pushes */ }
  event.waitUntil(self.registration.showNotification(data.title || 'Finance Tracker', {
    body: data.body || 'You have a new alert.',
    icon: '/icons/icon-192.png',
    tag: data.tag,
    data: { url: data.url || '/alerts' },
  }));
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url || '/alerts', self.location.origin);
  if (url.origin !== self.location.origin) return;
  event.waitUntil((async () => {
    const [open] = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    if (!open) return self.clients.openWindow(url.href);
    await open.focus();
    open.postMessage({ type: 'open', path: url.pathname });
  })());
});
