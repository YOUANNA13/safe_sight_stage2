// Lets the installed app open without a connection. It keeps the app's own files and fonts only: the API is outside
// this folder, so alerts, pictures and sign-ins are never stored. Flutter's own worker fails under a path like /app/.
const CACHE = "ai-safesight-app-1";
const FONTS = "https://fonts.gstatic.com/";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

async function load(request) {
  const response = await fetch(request);
  if (response.ok) await (await caches.open(CACHE)).put(request, response.clone());
  return response;
}

self.addEventListener("fetch", (event) => {
  const { method, url } = event.request;
  if (method !== "GET") return;
  if (url.startsWith(FONTS)) {
    event.respondWith(caches.match(event.request).then((saved) => saved || load(event.request)));
  } else if (url.startsWith(self.registration.scope)) {
    // The server first, so a new version shows at once; the saved copy only when the server cannot be reached.
    event.respondWith(load(event.request).catch(async () => (await caches.match(event.request)) || Response.error()));
  }
});
