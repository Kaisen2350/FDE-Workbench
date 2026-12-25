// Keeps the application files on the device so it opens without a connection. Never touches /api/.
// One cache per version, named by content. A new version is stored complete or not at all.
'use strict';
const FILES = {
  '/': 'text/html', '/app.js': 'javascript', '/store.js': 'javascript', '/style.css': 'text/css',
  '/manifest.webmanifest': 'manifest', '/icon.svg': 'svg',
};
const PREFIX = 'flood-files-', READY = '/__ready';

async function current() {
  for (const name of (await caches.keys()).filter(n => n.startsWith(PREFIX)).reverse()) {
    const cache = await caches.open(name);
    if (await cache.match(READY)) return { name, cache };
  }
  return null;
}

async function update() {
  const files = await Promise.all(Object.entries(FILES).map(async ([path, type]) => {
    const response = await fetch(path, { cache: 'no-cache', redirect: 'error' });
    if (!response.ok || !(response.headers.get('content-type') || '').includes(type)) throw new Error('No disponible: ' + path);
    return [path, response, await response.clone().arrayBuffer()];
  }));
  const digest = await crypto.subtle.digest('SHA-256', await new Blob(files.map(f => f[2])).arrayBuffer());
  const name = PREFIX + [...new Uint8Array(digest)].slice(0, 8).map(b => b.toString(16).padStart(2, '0')).join('');
  const old = await current();
  if (old && old.name === name) return false;
  await caches.delete(name); // a version that comes back moves to the end of the list
  const cache = await caches.open(name);
  await Promise.all(files.map(([path, response]) => cache.put(path, response)));
  await cache.put(READY, new Response('ok'));
  for (const other of await caches.keys()) if (other.startsWith(PREFIX) && other !== name) await caches.delete(other);
  return Boolean(old);
}

self.addEventListener('install', event => event.waitUntil(update().then(() => self.skipWaiting())));
self.addEventListener('activate', event => event.waitUntil(self.clients.claim()));

self.addEventListener('message', event => {
  if (event.data !== 'check') return;
  event.waitUntil(update().then(async changed => {
    if (changed) for (const client of await self.clients.matchAll()) client.postMessage('new-version');
  }).catch(() => {})); // no connection: keep what we have
});

self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  if (event.request.method !== 'GET' || url.origin !== self.location.origin || !(url.pathname in FILES)) return;
  event.respondWith((async () => {
    const stored = await current();
    return stored && await stored.cache.match(url.pathname) || fetch(event.request);
  })());
});
