// NM Health AI — LGPD-First Minimal Service Worker
// Enables native PWA installation (Desktop & Mobile) while NEVER caching API or clinical patient data.

const SHELL_CACHE = "nm-health-shell-v1";
const STATIC_ASSETS = [
  "/manifest.webmanifest",
  "/icon-192x192.png",
  "/icon-512x512.png",
  "/brand/logo-full.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(STATIC_ASSETS)).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== SHELL_CACHE).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;

  const url = new URL(req.url);
  // STRICT LGPD RULE: Never cache API endpoints, patient secure links, or PDFs/ZIPs
  if (
    url.pathname.startsWith("/api/") ||
    url.pathname.startsWith("/p/") ||
    url.pathname.startsWith("/health")
  ) {
    return;
  }

  // Network-first for navigation (always fresh app), falling back to a clean offline message
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req).catch(
        () =>
          new Response(
            `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/><title>NM Health AI — Sem conexão</title><style>body{font-family:system-ui,sans-serif;background:#072B3E;color:#fff;display:flex;align-items:center;justify-content:center;min-height:100vh;margin:0;padding:20px;text-align:center}.card{max-width:380px;background:#0B415D;border:1px solid rgba(45,212,191,.35);border-radius:16px;padding:28px}h1{font-size:18px;margin:0 0 10px}p{font-size:13px;color:#cffafe;line-height:1.5;margin:0 0 18px}button{background:#10b981;color:#fff;border:0;border-radius:10px;padding:10px 18px;font-weight:700;cursor:pointer}</style></head><body><div class="card"><h1>Sem conexão com a internet</h1><p>Por segurança (LGPD), os prontuários não ficam gravados offline no dispositivo. Reconecte à internet para continuar.</p><button onclick="location.reload()">Tentar novamente</button></div></body></html>`,
            { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } }
          )
      )
    );
    return;
  }

  // Cache-first only for static brand/icon assets
  if (STATIC_ASSETS.includes(url.pathname)) {
    event.respondWith(
      caches.match(req).then((cached) => cached || fetch(req))
    );
  }
});
