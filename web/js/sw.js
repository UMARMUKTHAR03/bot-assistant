// Only handle navigation failures. Never write authenticated responses to a cache.
self.addEventListener("install", event => event.waitUntil(self.skipWaiting()));
self.addEventListener("activate", event => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", event => {
    if (event.request.mode !== "navigate" || new URL(event.request.url).pathname !== "/") return;
    event.respondWith(fetch(event.request).catch(() => new Response(
        '<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>ChatTPG offline</title>' +
        '<style>body{color-scheme:light dark;background:Canvas;color:CanvasText;font:1rem system-ui;margin:12vh auto;padding:2rem;max-width:32rem}</style>' +
        "<h1>ChatTPG is offline</h1><p>Connect to the internet to open your workspace.</p><a href='/'>Try again</a>",
        {status:503, headers:{"Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store"}})));
});
