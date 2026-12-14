const CACHE="tvguide-shell-v1";
const SHELL=["/offline","/static/style.css","/static/app.js","/static/icon-192.png","/static/icon-512.png"];
self.addEventListener("install",event=>event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(SHELL))));
self.addEventListener("activate",event=>event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(key=>key.startsWith("tvguide-shell-")&&key!==CACHE).map(key=>caches.delete(key))))));
self.addEventListener("fetch",event=>{
 if(event.request.method!=="GET"||new URL(event.request.url).origin!==self.location.origin)return;
 if(event.request.mode==="navigate"){
   event.respondWith(fetch(event.request).catch(()=>caches.match("/offline")));
 }else if(SHELL.includes(new URL(event.request.url).pathname)){
   event.respondWith(caches.match(event.request).then(cached=>cached||fetch(event.request)));
 }
});
