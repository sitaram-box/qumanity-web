// Q-Play (Phase 5, 2026-11-30): the bottom ribbon's state machine.
// Fetches GET /api/qplay/<level>/<location_id>/payload once per page load (no periodic
// re-poll yet -- out of this phase's scope) and rotates: Winners/News as the "base" layer,
// Announcements as a timed interrupt that pauses the base layer and resumes it afterward.
(function () {
  "use strict";

  function $(id) { return document.getElementById(id); }

  var SCROLL_CHARS_PER_SEC = 20;
  var ANNOUNCE_SECONDS = 75;          // within the spec's 60-90s range for one announcement
  var ANNOUNCE_CHECK_INTERVAL_MS = 30000;

  function init() {
    var root = $("qplay-ribbon");
    if (!root) return;
    var level = root.getAttribute("data-level");
    var locationId = root.getAttribute("data-location-id");
    if (!level || !locationId) { root.hidden = true; return; }

    var reduced = !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    var label = $("qplay-label");
    var scrollWrap = root.querySelector(".qplay-scroll-wrap"), scroll = $("qplay-scroll");
    var staticBox = $("qplay-static"), staticText = $("qplay-static-text"), staticNext = $("qplay-static-next");
    var announceBox = $("qplay-announce"), announceText = $("qplay-announce-text"), announceReadBtn = $("qplay-announce-read");

    var state = {
      streams: {},       // type -> {type, items}
      schedule: {},
      baseOrder: [],      // non-empty base stream types in rotation order, e.g. ["winner", "news"]
      baseIndex: 0,
      itemIndex: 0,
      announceActive: false,
      lastAnnounceAt: Date.now(),
    };
    var advanceTimer = null;
    var announceTimer = null;
    var checkTimer = null;

    function labelFor(type) {
      return type === "winner" ? "WINNERS" : type === "news" ? "NEWS" : "ANNOUNCEMENT";
    }

    function textFor(type, item) {
      if (type === "winner") {
        return item.no_election
          ? item.zodiac_sign + " " + item.role + " — no election held"
          : item.zodiac_sign + " " + item.role + ": " + item.name;
      }
      if (type === "news") {
        return (item.recent_fallback ? "Recent — " : "") + item.title + " — " + item.body;
      }
      return (item.title ? item.title + " — " : "") + item.body;
    }

    function realItems(type) {
      var items = (state.streams[type] && state.streams[type].items) || [];
      if (type === "winner") items = items.filter(function (i) { return !i.no_election; });
      return items;
    }

    function buildBaseOrder() {
      state.baseOrder = ["winner", "news"].filter(function (t) { return realItems(t).length > 0; });
      state.baseIndex = 0;
      state.itemIndex = 0;
    }

    function clearTimers() {
      if (advanceTimer) { clearTimeout(advanceTimer); advanceTimer = null; }
      scroll.removeEventListener("animationend", onScrollDone);
    }

    function showStatic(text, allowNext, onNext) {
      clearTimers();
      scrollWrap.hidden = true;
      staticBox.hidden = false;
      staticText.textContent = text;
      staticNext.hidden = !allowNext;
      staticNext.onclick = allowNext ? onNext : null;
    }

    function hideStatic() {
      staticBox.hidden = true;
      scrollWrap.hidden = false;
    }

    function onScrollDone() { advanceItem(); }

    function playCurrent() {
      if (state.announceActive) return;
      if (!state.baseOrder.length) {
        showStatic("Q-Play will return when there is news to share.", false);
        return;
      }
      var type = state.baseOrder[state.baseIndex];
      var items = realItems(type);
      if (!items.length) { advanceBase(); return; }
      if (state.itemIndex >= items.length) state.itemIndex = 0;
      var item = items[state.itemIndex];
      var text = textFor(type, item);
      label.textContent = labelFor(type);
      clearTimers();

      if (reduced) {
        showStatic(text, items.length > 1 || state.baseOrder.length > 1, advanceItem);
        return;
      }
      hideStatic();
      var duration = Math.max(3, Math.min(8, 2 * (text.length / SCROLL_CHARS_PER_SEC)));
      scroll.textContent = text;
      scroll.style.animation = "none";
      // Force reflow so re-setting the animation below actually restarts it for the new text.
      // eslint-disable-next-line no-unused-expressions
      scroll.offsetHeight;
      scroll.style.animation = "qplay-scroll-left " + duration + "s linear 1";
      scroll.addEventListener("animationend", onScrollDone, { once: true });
      advanceTimer = setTimeout(onScrollDone, (duration + 1) * 1000); // safety net if animationend never fires
    }

    function advanceItem() {
      state.itemIndex++;
      var items = realItems(state.baseOrder[state.baseIndex] || "");
      if (state.itemIndex >= items.length) { state.itemIndex = 0; advanceBase(); return; }
      playCurrent();
    }

    function advanceBase() {
      if (state.baseOrder.length > 1) {
        state.baseIndex = (state.baseIndex + 1) % state.baseOrder.length;
      }
      playCurrent();
    }

    function checkAnnouncement() {
      if (state.announceActive) return;
      var items = realItems("announcement");
      if (!items.length) return;
      var every = (state.schedule && state.schedule.interrupt_every) || 12;
      var minutesSince = (Date.now() - state.lastAnnounceAt) / 60000;
      if (minutesSince < every) return;
      showAnnouncement(items[0]);
    }

    function showAnnouncement(item) {
      state.announceActive = true;
      clearTimers();
      label.textContent = "ANNOUNCEMENT";
      hideStatic();
      scrollWrap.hidden = true;
      announceBox.hidden = false;
      announceText.textContent = textFor("announcement", item);
      announceReadBtn.onclick = function () { markReadAndResume(item); };
      announceTimer = setTimeout(function () { resumeAfterAnnouncement(item); }, ANNOUNCE_SECONDS * 1000);
    }

    function markReadAndResume(item) {
      fetch("/api/announcements/" + encodeURIComponent(item.id) + "/read", { method: "POST" }).catch(function () {});
      resumeAfterAnnouncement(item);
    }

    function resumeAfterAnnouncement(item) {
      if (announceTimer) { clearTimeout(announceTimer); announceTimer = null; }
      announceBox.hidden = true;
      scrollWrap.hidden = false;
      state.announceActive = false;
      state.lastAnnounceAt = Date.now();
      // Drop it from this page load's own queue either way, so it can't interrupt again this visit.
      if (state.streams.announcement) {
        state.streams.announcement.items = state.streams.announcement.items.filter(function (i) { return i.id !== item.id; });
      }
      playCurrent();
    }

    function load() {
      fetch("/api/qplay/" + encodeURIComponent(level) + "/" + encodeURIComponent(locationId) + "/payload")
        .then(function (r) { if (!r.ok) throw new Error("qplay payload " + r.status); return r.json(); })
        .then(function (d) {
          state.streams = {};
          (d.streams || []).forEach(function (s) { state.streams[s.type] = s; });
          state.schedule = d.schedule || {};
          buildBaseOrder();
          playCurrent();
          checkTimer = setInterval(checkAnnouncement, ANNOUNCE_CHECK_INTERVAL_MS);
        })
        .catch(function () { root.hidden = true; });
    }

    load();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
