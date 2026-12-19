/* ==========================================================================
   airshow-reader Service Worker (PWA Shell & Offline-Resilient Data Engine)
   ========================================================================== */

const CACHE_NAME = 'airshow-reader-v15';
const DATA_CACHE_NAME = 'airshow-reader-data-v1';
const KEEP_CACHES = new Set([CACHE_NAME, DATA_CACHE_NAME]);

const SHELL_ASSETS = [
  './',
  './index.html',
  './manifest.json',
  './favicon.svg',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './css/tokens.css',
  './css/layout.css',
  './css/components.css',
  './js/main.js',
  './js/state.js',
  './js/storage.js',
  './js/api.js',
  './js/theme.js',
  './js/player.js',
  './js/reader.js',
  './js/archive.js',
  './js/shortcuts.js',
  './js/utils.js'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return Promise.all(
        SHELL_ASSETS.map((asset) =>
          fetch(new Request(asset, { cache: 'reload' }))
            .then((res) => (res && res.ok ? cache.put(asset, res) : null))
            .catch(() => null)
        )
      );
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.filter((key) => !KEEP_CACHES.has(key)).map((key) => caches.delete(key))
      );
    }).then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET') {
    return;
  }

  const url = new URL(request.url);

  // 1. Audio streams & cross-origin requests: let browser handle natively (preserves iOS Range requests)
  if (
    request.destination === 'audio' ||
    url.pathname.endsWith('.mp3') ||
    url.pathname.endsWith('.m4a') ||
    url.origin !== self.location.origin
  ) {
    return;
  }

  // 2. Episode & catalog JSON (/data/**): Network-First with persistent offline cache fallback
  // Guarantees latest episodes appear immediately online while keeping already-read episodes readable offline
  if (url.pathname.includes('/data/')) {
    event.respondWith(
      fetch(request)
        .then((networkResponse) => {
          if (networkResponse && networkResponse.ok && networkResponse.type === 'basic') {
            const clone = networkResponse.clone();
            caches.open(DATA_CACHE_NAME).then((cache) => {
              cache.put(request.url, clone).catch(() => {});
            });
            return networkResponse;
          }
          if (networkResponse && networkResponse.status >= 500) {
            return caches.open(DATA_CACHE_NAME)
              .then((cache) => cache.match(request.url))
              .then((cached) => cached || networkResponse);
          }
          return networkResponse;
        })
        .catch(() =>
          caches.open(DATA_CACHE_NAME)
            .then((cache) => cache.match(request.url))
            .then((cached) => {
              if (cached) return cached;
              return new Response(
                JSON.stringify({ error: 'offline_not_cached' }),
                {
                  status: 503,
                  statusText: 'Offline',
                  headers: { 'Content-Type': 'application/json; charset=utf-8' }
                }
              );
            })
        )
    );
    return;
  }

  // 3. Navigation / Document requests: Network-First with shell fallback
  if (request.mode === 'navigate' || request.destination === 'document') {
    event.respondWith(
      fetch(request)
        .then((networkResponse) => {
          if (networkResponse && networkResponse.status === 200) {
            const clone = networkResponse.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
          }
          return networkResponse;
        })
        .catch(() => caches.match(request).then((res) => res || caches.match('./index.html')))
    );
    return;
  }

  // 4. Static shell code (CSS/JS/manifest/svg): Network-First with cache fallback
  // Prevents stale JS/CSS skew on iOS Safari / PWA after deployments while keeping offline resilience
  const isCodeShell =
    url.pathname.endsWith('.js') ||
    url.pathname.endsWith('.css') ||
    url.pathname.endsWith('.json') ||
    url.pathname.endsWith('.svg');

  const isLocalDev = url.hostname === 'localhost' || url.hostname === '127.0.0.1' || url.hostname === '[::1]';
  if (isLocalDev || isCodeShell) {
    event.respondWith(
      fetch(request)
        .then((networkResponse) => {
          if (networkResponse && networkResponse.status === 200 && networkResponse.type === 'basic') {
            const clone = networkResponse.clone();
            caches.open(CACHE_NAME).then((cache) => cache.put(request, clone));
          }
          return networkResponse;
        })
        .catch(() => caches.match(request))
    );
    return;
  }

  // 5. Static image/icon/artwork assets (including any dynamically added show covers): Cache-First with network fallback
  event.respondWith(
    caches.match(request).then((cachedResponse) => {
      if (cachedResponse) {
        return cachedResponse;
      }
      return fetch(request).then((networkResponse) => {
        if (!networkResponse || networkResponse.status !== 200 || networkResponse.type !== 'basic') {
          return networkResponse;
        }
        const clone = networkResponse.clone();
        caches.open(CACHE_NAME).then((cache) => {
          cache.put(request, clone);
        });
        return networkResponse;
      });
    })
  );
});
