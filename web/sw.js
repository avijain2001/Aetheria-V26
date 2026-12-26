/* Aetheria Service Worker — Offline Caching & Topic-Priority Web Push */
const SHELL_CACHE = 'aetheria-shell-v56';
const NEWS_CACHE = 'aetheria-news-v56';
const MEDIA_CACHE = 'aetheria-media-v56';

const MAX_NEWS_CACHE_ENTRIES = 30;
const MAX_MEDIA_CACHE_ENTRIES = 60;

const SHELL_ASSETS = [
  '/',
  '/index.html',
  '/app.js?v=54.0',
  '/manifest.webmanifest',
  '/icon-192.png',
  '/icon-512.png',
  '/icon-maskable-512.png',
  '/apple-touch-icon.png',
  '/favicon.svg?v=26.7'
];

const NEWS_API_PREFIXES = [
  '/api/bootstrap',
  '/api/news',
  '/api/articles',
  '/api/follow-up',
  '/api/event/',
  '/api/market',
  '/api/future',
  '/api/search'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL_ASSETS))
      .catch(() => {})
      .then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  const validCaches = new Set([SHELL_CACHE, NEWS_CACHE, MEDIA_CACHE]);
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.filter((k) => !validCaches.has(k)).map((k) => caches.delete(k))
      ))
      .then(() => self.clients.claim())
  );
});

async function trimCache(cacheName, maxEntries) {
  try {
    const cache = await caches.open(cacheName);
    const keys = await cache.keys();
    if (keys.length > maxEntries) {
      const removeCount = keys.length - maxEntries;
      await Promise.all(keys.slice(0, removeCount).map((req) => cache.delete(req)));
    }
  } catch (_) {}
}

async function networkFirstNews(request) {
  const cache = await caches.open(NEWS_CACHE);
  try {
    const networkResponse = await fetch(request);
    if (networkResponse && networkResponse.ok) {
      cache.put(request, networkResponse.clone()).then(() => trimCache(NEWS_CACHE, MAX_NEWS_CACHE_ENTRIES));
    }
    return networkResponse;
  } catch (_) {
    const cached = await cache.match(request);
    if (cached) return cached;
    return new Response(
      JSON.stringify({ ok: false, offline: true, error: 'Offline: cached feed unavailable' }),
      { status: 503, headers: { 'Content-Type': 'application/json; charset=utf-8' } }
    );
  }
}

async function networkFirstMedia(request) {
  const cache = await caches.open(MEDIA_CACHE);
  const cached = await cache.match(request);
  try {
    const networkResponse = await fetch(request);
    if (networkResponse && (networkResponse.ok || networkResponse.type === 'opaque')) {
      cache.put(request, networkResponse.clone()).then(() => trimCache(MEDIA_CACHE, MAX_MEDIA_CACHE_ENTRIES));
    }
    return networkResponse;
  } catch (_) {
    if (cached) return cached;
    return new Response('', { status: 504, statusText: 'Offline' });
  }
}

async function networkFirstShell(request) {
  const cache = await caches.open(SHELL_CACHE);
  try {
    const networkResponse = await fetch(request);
    if (networkResponse && networkResponse.ok) {
      cache.put(request, networkResponse.clone());
    }
    return networkResponse;
  } catch (_) {
    const cached = await cache.match(request, { ignoreSearch: false });
    if (cached) return cached;
    if (request.mode === 'navigate') {
      const fallback = await cache.match('/index.html');
      if (fallback) return fallback;
    }
    return new Response('Offline', { status: 503, headers: { 'Content-Type': 'text/plain' } });
  }
}

async function staleWhileRevalidateShell(request) {
  const cache = await caches.open(SHELL_CACHE);
  const cached = await cache.match(request, { ignoreSearch: false });
  const networkPromise = fetch(request).then((response) => {
    if (response && response.ok) {
      cache.put(request, response.clone());
    }
    return response;
  }).catch(() => null);

  if (cached) {
    return cached;
  }
  const networkResponse = await networkPromise;
  if (networkResponse) return networkResponse;

  if (request.mode === 'navigate') {
    const fallback = await cache.match('/index.html');
    if (fallback) return fallback;
  }
  return new Response('Offline', { status: 503, headers: { 'Content-Type': 'text/plain' } });
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;

  const url = new URL(request.url);
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return;

  // 1. News API requests -> Network-First with Cache Fallback (20-30 responses)
  if (url.origin === self.location.origin && NEWS_API_PREFIXES.some((prefix) => url.pathname.startsWith(prefix))) {
    event.respondWith(networkFirstNews(request));
    return;
  }

  // Skip caching other non-news API endpoints (health, telemetry, push)
  if (url.origin === self.location.origin && url.pathname.startsWith('/api/')) {
    return;
  }

  // 2. Article thumbnails & images -> Network-First with Media Cache Fallback
  if (request.destination === 'image' || /\.(png|jpe?g|webp|gif|avif)(\?|$)/i.test(url.pathname)) {
    if (url.origin === self.location.origin && SHELL_ASSETS.some((a) => url.pathname === a.split('?')[0])) {
      event.respondWith(staleWhileRevalidateShell(request));
    } else {
      event.respondWith(networkFirstMedia(request));
    }
    return;
  }

  // 3. HTML Navigation -> Network-First (never serve stale index.html when online)
  if (url.origin === self.location.origin && (request.mode === 'navigate' || url.pathname === '/' || url.pathname === '/index.html')) {
    event.respondWith(networkFirstShell(request));
    return;
  }

  // 4. Static Shell & Fonts -> Stale-While-Revalidate
  if (url.origin === self.location.origin || url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com') {
    event.respondWith(staleWhileRevalidateShell(request));
  }
});

/* Web Push Notification Handler */
self.addEventListener('push', (event) => {
  let payload = {};
  if (event.data) {
    try {
      payload = event.data.json();
    } catch (_) {
      payload = { title: 'Aetheria Breaking Alert', body: event.data.text() };
    }
  }

  const title = payload.title || 'Aetheria Intelligence';
  const data = payload.data && typeof payload.data === 'object' ? payload.data : {};
  const topic = data.topic || payload.topic || 'Breaking';
  const targetUrl = data.url || payload.url || '/#Home';

  const options = {
    body: payload.body || 'New reporting is available on Aetheria.',
    icon: payload.icon || '/icon-192.png',
    badge: payload.badge || '/icon-192.png',
    tag: payload.tag || `aetheria-${topic.toLowerCase()}`,
    renotify: true,
    requireInteraction: false,
    timestamp: payload.timestamp || Date.now(),
    actions: [
      { action: 'open', title: 'Read Story' },
      { action: 'dismiss', title: 'Dismiss' }
    ],
    data: {
      url: targetUrl,
      topic,
      event_id: data.event_id || payload.event_id || ''
    }
  };
  if (payload.image) {
    options.image = payload.image;
  }

  event.waitUntil(
    Promise.all([
      self.registration.showNotification(title, options).then(() => {
        fetch('/api/push/ack', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ event_id: options.data.event_id, stage: 'notification_shown' })
        }).catch(() => {});
      }),
      fetch('/api/push/ack', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ event_id: options.data.event_id, stage: 'sw_received' })
      }).catch(() => {})
    ])
  );
});

/* Deep-Link Notification Click Handler */
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  if (event.action === 'dismiss') return;
  const data = event.notification.data || {};
  const targetUrl = new URL(data.url || '/#Home', self.location.origin).href;

  event.waitUntil(
    Promise.all([
      fetch('/api/push/ack', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ event_id: data.event_id || '', stage: 'notification_clicked' })
      }).catch(() => {}),
      self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then(async (clientList) => {
        for (const client of clientList) {
          if (client.url.startsWith(self.location.origin) && 'focus' in client) {
            await client.focus();
            client.postMessage({
              type: 'AETHERIA_DEEP_LINK',
              url: targetUrl,
              data
            });
            if ('navigate' in client && client.url !== targetUrl) {
              try { await client.navigate(targetUrl); } catch (_) {}
            }
            return;
          }
        }
        if (self.clients.openWindow) {
          return self.clients.openWindow(targetUrl);
        }
      })
    ])
  );
});

/* Automatic Push Subscription Renewal */
self.addEventListener('pushsubscriptionchange', (event) => {
  event.waitUntil((async () => {
    try {
      const keyRes = await fetch('/api/push/vapid-public-key', { cache: 'no-store' }).then((r) => r.json());
      if (!keyRes || !keyRes.publicKey) return;
      const padding = '='.repeat((4 - (keyRes.publicKey.length % 4)) % 4);
      const base64 = (keyRes.publicKey + padding).replace(/-/g, '+').replace(/_/g, '/');
      const rawData = atob(base64);
      const applicationServerKey = new Uint8Array(rawData.length);
      for (let i = 0; i < rawData.length; i++) applicationServerKey[i] = rawData.charCodeAt(i);
      const newSub = await self.registration.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey
      });
      await fetch('/api/push/subscribe', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify({
          subscription: newSub.toJSON ? newSub.toJSON() : newSub
        })
      });
    } catch (_) {}
  })());
});
