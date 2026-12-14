"use strict";
if ("serviceWorker" in navigator && (location.protocol === "https:" || location.hostname === "localhost" || location.hostname === "127.0.0.1")) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
if (location.hash === "#results") {
  const heading = document.getElementById("results");
  if (heading) heading.focus({preventScroll:true});
}
