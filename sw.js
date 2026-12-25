// 4P3X PreFlight™ · 4P3X AI™ · Kyzel Kreates™ · MIT
// Only the exact versioned public app shell is cached; never user data or API traffic.
const scope = new URL(self.registration.scope);
const prefix = 'repocleaner-shell-' + scope.pathname + '-';
const cacheName = prefix + 'v7.5.0-recovery';
const paths = ['./', './index.html', './manifest.json', './icon-192.png', './icon-512.png'];
const assets = new Set(paths.map((path) => new URL(path, scope).href));

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(cacheName);
      await cache.addAll(
        [...assets].map(
          (url) =>
            new Request(url, {
              cache: 'reload',
              credentials: 'omit',
              redirect: 'error',
            }),
        ),
      );
    })(),
  );
});
self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys()) {
        // The suffix must also match exactly. A nested installation may share a
        // textual prefix but must retain its own offline cache.
        if (
          key.startsWith(prefix) &&
          key !== cacheName &&
          /^v[0-9]+\.[0-9]+\.[0-9]+-(?:community|recovery)$/.test(key.slice(prefix.length))
        ) {
          await caches.delete(key);
        }
      }
      await self.clients.claim();
    })(),
  );
});
self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (request.method !== 'GET' || !assets.has(request.url) || request.headers.has('Authorization'))
    return;
  event.respondWith(
    (async () => {
      const cache = await caches.open(cacheName);
      return (await cache.match(request)) || fetch(request);
    })(),
  );
});
