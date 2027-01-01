const version = 'srez-v5'
const files = ['/', '/manifest.json', '/styles/site.css', '/scripts/site.js', '/scripts/common.js', '/scripts/motion.js',
  '/assets/icons.svg', '/assets/chair.svg', '/assets/icon-192.png', '/assets/icon-512.png',
  ...['inter', 'jetbrains-mono'].flatMap(font => ['latin', 'cyrillic'].map(set =>
    '/assets/' + font + '-' + set + '-wght-normal.woff2'))]
self.addEventListener('install', event => {
  event.waitUntil(caches.open(version).then(cache => cache.addAll(files)))
})
self.addEventListener('activate', event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys
    .filter(key => key.startsWith('srez-') && key !== version)
    .map(key => caches.delete(key)))).then(() => self.clients.claim()))
})
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url)
  if (url.origin !== location.origin || event.request.method !== 'GET' || !files.includes(url.pathname)) return
  event.respondWith(fetch(event.request).catch(() => caches.match(url.pathname)))
})
