/* Service worker: install/push/offline for the family app. */
const APP_SHELL = 'app-shell-v3';

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(APP_SHELL).then((c) => c.add('/')).then(() => self.skipWaiting())
  );
});

// La versión nueva espera hasta que el usuario pulse "Recargar".
self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((k) => k !== APP_SHELL && k !== 'share-inbox')
          .map((k) => caches.delete(k))
      )
    )
  );
  self.clients.claim();
});

// Share Target (Android): recibe lo compartido desde otras apps (contactos vCard,
// textos, URLs), lo guarda en un "buzón" en caché y manda al usuario a la app.
async function handleShare(request) {
  const data = { title: '', text: '', url: '', vcard: null };
  try {
    const form = await request.formData();
    data.title = form.get('title') || '';
    data.text = form.get('text') || '';
    data.url = form.get('url') || '';
    const file = form.get('share');
    if (file && typeof file.text === 'function') {
      data.vcard = await file.text();
    }
  } catch { /* cuerpo vacío o inválido: se comparte lo que haya */ }
  const cache = await caches.open('share-inbox');
  await cache.put(
    '/share-inbox.json',
    new Response(JSON.stringify(data), { headers: { 'Content-Type': 'application/json' } })
  );
  const target = '/?shared=' + Date.now();
  const list = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
  for (const client of list) {
    if ('focus' in client) {
      client.navigate(target);
      return client.focus();
    }
  }
  return Response.redirect(target, 303);
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  const url = new URL(req.url);
  if (req.method === 'POST' && url.origin === location.origin && url.pathname === '/share') {
    event.respondWith(handleShare(req));
    return;
  }
  if (req.method !== 'GET') return;
  if (url.origin !== location.origin) return;

  // API reads: network-first, fall back to cache when offline.
  if (url.pathname.startsWith('/api/')) {
    if (url.pathname.startsWith('/api/media/') || url.pathname.startsWith('/api/files/')) {
      // La media se reemplaza a veces con la misma URL (foto de perfil,
      // despensa, casa…): red primero para no servir una copia vieja para
      // siempre; la caché queda como respaldo sin conexión.
      event.respondWith(
        (async () => {
          const cache = await caches.open(APP_SHELL);
          try {
            const res = await fetch(req);
            if (res.ok) cache.put(req, res.clone());
            return res;
          } catch {
            const hit = await cache.match(req);
            return hit || new Response('offline', { status: 503 });
          }
        })()
      );
    } else {
      event.respondWith(
        (async () => {
          try {
            return await fetch(req);
          } catch {
            const hit = await caches.match(req);
            if (hit) return hit;
            return new Response(JSON.stringify({ detail: 'offline' }), {
              status: 503,
              headers: { 'Content-Type': 'application/json' },
            });
          }
        })()
      );
    }
    return;
  }

  // App shell / assets: cache-first, refresh in background.
  // La navegación va primero a la red: si no, un index.html viejo en caché
  // deja la app anclada en una versión antigua durante días.
  if (req.mode === 'navigate') {
    event.respondWith(
      (async () => {
        try {
          const res = await fetch(req);
          if (res.ok) {
            const cache = await caches.open(APP_SHELL);
            cache.put('/', res.clone());
          }
          return res;
        } catch {
          const hit = await caches.match('/', { ignoreSearch: true });
          return hit || new Response('offline', { status: 503 });
        }
      })()
    );
    return;
  }

  event.respondWith(
    caches.open(APP_SHELL).then(async (cache) => {
      const hit = await cache.match(req, { ignoreSearch: url.pathname === '/' });
      const fetchPromise = fetch(req)
        .then((res) => {
          if (res.ok) cache.put(req, res.clone());
          return res;
        })
        .catch(() => hit);
      return hit || fetchPromise;
    })
  );
});

// Web Push
self.addEventListener('push', (event) => {
  let data = { title: 'Mi Familia', body: '', url: '/' };
  try {
    data = { ...data, ...event.data.json() };
  } catch {
    if (event.data) data.body = event.data.text();
  }
  event.waitUntil(
    self.registration.showNotification(data.title, {
      body: data.body,
      icon: '/icons/icon-192.png',
      badge: '/icons/icon-192.png',
      data: { url: data.url || '/' },
    })
  );
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  const url = event.notification.data?.url || '/';
  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true }).then((list) => {
      for (const client of list) {
        if ('focus' in client) {
          client.navigate(url);
          return client.focus();
        }
      }
      return clients.openWindow(url);
    })
  );
});
