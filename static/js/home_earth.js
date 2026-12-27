/**
 * home_earth.js -- places the homepage Earth so the light-yellow Indian sub-continent sits in its
 * own clear space (owner 2026-12-26): a band kept free in the layout directly above the Q icon
 * (.hm-band-above, default) or directly below it (.hm-band-below, body.hm-earth-below). The
 * yellow area is fitted inside that band, so it never touches the Q, the tagline, the header or
 * the sign-in. Recomputed on resize, on the on-screen keyboard and whenever the sign-in changes
 * layout. While the band is too small (typing layout with the keyboard up) the Earth fades out.
 *
 * Phones (owner 27 Dec 2026): the whole Earth stays on screen. It is sized to the screen width,
 * centred across the page, with the sub-continent still in the band where there is one.
 *
 * SUB is the sub-continent's box inside earth-subcontinent-colour.svg in its 1000 x 1000 units
 * (tests/test_home_earth_band.py checks it against the file).
 */
(function () {
  "use strict";
  var earth = document.querySelector(".hm-earth");
  var q = document.getElementById("hm-q");
  if (!earth || !q || !window.getComputedStyle) return;
  var SUB = { x0: 356.3, y0: 276.0, x1: 668.2, y1: 552.5 };
  var GAP = 8;           // px of clear space kept inside the band, above and below the yellow
  var MIN_H = 64;        // smaller than this the sub-continent cannot be read: hide the Earth

  function activeBand() {
    var bands = document.querySelectorAll(".hm-band"), i, r;
    for (i = 0; i < bands.length; i++) {
      if (getComputedStyle(bands[i]).display === "none") continue;
      r = bands[i].getBoundingClientRect();
      if (r.height > 0) return r;
    }
    return null;
  }

  function placePhone(band, qr) {
    var d = Math.min(innerWidth - 16, innerHeight * 0.62);
    var subCy = d * (SUB.y0 + SUB.y1) / 2000;          // sub-continent centre, from the Earth's top
    var cy = band && band.height > 0 ? band.top + band.height / 2 : qr.top - 8;
    var head = document.querySelector(".hm-time") || document.querySelector(".hm-top");
    var floor = head ? head.getBoundingClientRect().bottom + 4 : 4;   // never behind the header or clock
    var top = Math.max(floor, cy - subCy);
    earth.style.width = d + "px";
    earth.style.left = (innerWidth - d) / 2 + "px";
    earth.style.top = top + "px";
    earth.style.transform = "none";
    earth.classList.remove("is-hidden");
  }

  function place() {
    var band = activeBand(), qr = q.getBoundingClientRect();
    if (innerWidth <= 600 && qr.width && !document.body.classList.contains("hm-typing")) { placePhone(band, qr); return; }
    var h = band ? band.height - 2 * GAP : 0;
    if (!band || h < MIN_H || !qr.width) { earth.classList.add("is-hidden"); return; }
    var subW = (SUB.x1 - SUB.x0) / 1000, subH = (SUB.y1 - SUB.y0) / 1000;
    var d = h / subH;
    var maxW = Math.min(band.width, innerWidth) * 0.9;
    if (d * subW > maxW) { d = maxW / subW; h = d * subH; }
    var cx = qr.left + qr.width * 0.42;                // over the Q's face, not its feather
    var cy = band.top + band.height / 2;
    earth.style.width = d + "px";
    earth.style.left = (cx - d * (SUB.x0 + SUB.x1) / 2000) + "px";
    earth.style.top = (cy - d * (SUB.y0 + SUB.y1) / 2000) + "px";
    earth.style.transform = "none";
    earth.classList.remove("is-hidden");
  }

  var raf = 0;
  function soon() { cancelAnimationFrame(raf); raf = requestAnimationFrame(place); }
  window.addEventListener("resize", soon);
  if (window.visualViewport) window.visualViewport.addEventListener("resize", soon);
  if (window.MutationObserver) new MutationObserver(soon).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  if (window.ResizeObserver) new ResizeObserver(soon).observe(document.querySelector(".hm-main") || q);
  window.addEventListener("load", soon);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(soon);
  place();
})();
