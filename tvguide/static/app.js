"use strict";
if ("serviceWorker" in navigator && (location.protocol === "https:" || ["localhost","127.0.0.1"].includes(location.hostname))) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}
if (["#results","#filters","#main"].includes(location.hash)) {
  document.querySelector(location.hash)?.focus();
}

for (const area of document.querySelectorAll(".table-scroll")) {
  const update = () => { area.tabIndex = area.scrollWidth > area.clientWidth ? 0 : -1; };
  update();
  if ("ResizeObserver" in window) new ResizeObserver(update).observe(area);
}
