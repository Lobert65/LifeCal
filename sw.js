const CACHE = "quick-start-v13";
const FILES = ["./", "index.html", "theme.js", "manifest.webmanifest", "icon-192.png", "icon-512.png", "apple-touch-icon.png", "財富階梯.html", "可負擔房價試算.html", "租購屋許願檢核表.html", "飲水機垃圾桶查詢.html", "data/places.json", "data/toilets.json"];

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

self.addEventListener("fetch", e => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;

  const isHtml = req.mode === "navigate" || url.pathname.endsWith(".html") || url.pathname.endsWith("/");
  // 所有同源檔案都向伺服器確認是否有新版，避免 theme.js 等沿用瀏覽器的舊快取
  const netReq = fetch(isHtml ? req.url : req, { cache: "no-cache" });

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
});const CACHE = "quick-start-v12";
const FILES = ["./", "index.html", "theme.js", "manifest.webmanifest", "icon-192.png", "icon-512.png", "apple-touch-icon.png", "財富階梯.html", "可負擔房價試算.html", "飲水機垃圾桶查詢.html", "data/places.json", "data/toilets.json"];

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

self.addEventListener("fetch", e => {
  const req = e.request;
  const url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== location.origin) return;

  const isHtml = req.mode === "navigate" || url.pathname.endsWith(".html") || url.pathname.endsWith("/");
  // 所有同源檔案都向伺服器確認是否有新版，避免 theme.js 等沿用瀏覽器的舊快取
  const netReq = fetch(isHtml ? req.url : req, { cache: "no-cache" });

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
