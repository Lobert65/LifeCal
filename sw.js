const CACHE = "quick-start-v5";
const FILES = ["./", "index.html", "manifest.webmanifest", "icon-192.png", "icon-512.png", "apple-touch-icon.png", "可負擔房價試算.html"];

// 逐一快取，某個檔案抓不到也不影響其他檔案
self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE)
    .then(c => Promise.allSettled(FILES.map(f => c.add(new Request(f, { cache: "no-cache" })))))
    .then(() => self.skipWaiting()));
});

self.addEventListener("activate", e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k.startsWith("quick-start-") && k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

// 有網路就拿最新版，沒網路才用快取
self.addEventListener("fetch", e => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;

  const isHtml = req.mode === "navigate" || url.pathname.endsWith(".html") || url.pathname.endsWith("/");
  const netReq = isHtml ? fetch(req.url, { cache: "no-cache" }) : fetch(req);

  e.respondWith(netReq.then(res => {
    if (res.ok && res.status === 200) {
      const copy = res.clone();
      e.waitUntil(caches.open(CACHE).then(c => c.put(req, copy)));
    }
    return res;
  }).catch(async () =>
    (await caches.match(req, { ignoreSearch: true })) ||
    (isHtml && await caches.match("index.html")) ||
    Response.error()
  ));
});
