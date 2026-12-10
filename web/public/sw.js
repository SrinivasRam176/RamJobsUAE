// Installability with an offline explanation. Private data and API responses stay online.
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (event.request.mode !== 'navigate' || url.origin !== self.location.origin || url.pathname !== '/') return;
  event.respondWith(fetch(event.request).catch(() => new Response(
    '<!doctype html><html lang="en"><meta name="viewport" content="width=device-width"><title>RamJobsUAE offline</title><main><h1>RamJobsUAE is offline</h1><p>Reconnect to open your private workspace.</p></main></html>',
    { headers: { 'Content-Type': 'text/html; charset=utf-8' } },
  )));
});
