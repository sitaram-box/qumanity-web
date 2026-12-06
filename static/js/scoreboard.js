/**
 * scoreboard.js — homepage India live scoreboard (Zones + top States ranked by member count).
 * Shared data source (/api/scoreboard/india) with the phone app's own equivalent screen.
 */
(function () {
  "use strict";

  var totalEl = document.getElementById("sb-total-count");
  var zonesList = document.getElementById("sb-zones-list");
  var statesList = document.getElementById("sb-states-list");
  var statesMore = document.getElementById("sb-states-more");
  if (!totalEl) return;

  // Words come from the catalog (home.sb.*); zone and state names are location names, which get
  // their own translations in localization plan Step 5.
  function T(key, fallback, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, fallback, vars);
    return String(fallback).replace(/\{(\w+)\}/g, function (m, k) { return vars && k in vars ? fmt(vars[k]) : m; });
  }
  function fmt(n) { return window.QM && QM.i18n ? QM.i18n.fmtNum(n) : n.toLocaleString("en-IN"); }
  function members(n) {
    return n === 1 ? T("home.sb.member_one", "1 member") : T("home.sb.members_n", "{n} members", { n: n });
  }

  function countUp(el, target) {
    var start = null, dur = 1200;
    function step(ts) {
      if (start === null) start = ts;
      var t = Math.min(1, (ts - start) / dur);
      var eased = 1 - Math.pow(1 - t, 3);
      el.textContent = fmt(Math.round(target * eased));
      if (t < 1) requestAnimationFrame(step);
    }
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      el.textContent = fmt(target);
    } else {
      requestAnimationFrame(step);
    }
  }

  function renderList(container, rows, level) {
    container.innerHTML = "";
    var max = rows.length ? rows[0].total_users || 1 : 1;
    rows.forEach(function (row) {
      var li = document.createElement("li");
      li.className = "hm-sb-row";
      var a = document.createElement("a");
      a.className = "hm-sb-link";
      a.href = "/elements?level=" + encodeURIComponent(level) + "&id=" + encodeURIComponent(row.id) + "&name=" + encodeURIComponent(row.name);

      var rank = document.createElement("span");
      rank.className = "hm-sb-rank";
      rank.textContent = row.rank;
      a.appendChild(rank);

      var mid = document.createElement("span");
      mid.className = "hm-sb-mid";
      var name = document.createElement("span");
      name.className = "hm-sb-name";
      name.textContent = row.name;
      var track = document.createElement("span");
      track.className = "hm-sb-track";
      var fill = document.createElement("span");
      fill.className = "hm-sb-fill";
      fill.style.width = Math.max(4, Math.round(100 * (row.total_users || 0) / max)) + "%";
      track.appendChild(fill);
      mid.appendChild(name);
      mid.appendChild(track);
      a.appendChild(mid);

      var count = document.createElement("span");
      count.className = "hm-sb-count";
      count.textContent = members(row.total_users || 0);
      a.appendChild(count);

      li.appendChild(a);
      container.appendChild(li);
    });
  }

  var last = null;
  function render(data) {
    renderList(zonesList, data.zones || [], "zone");
    renderList(statesList, data.states || [], "state");
    if (data.states_total_count > (data.states || []).length) {
      statesMore.hidden = false;
      statesMore.textContent = T("home.sb.more_states", "+ {n} more States", { n: data.states_total_count - data.states.length });
    }
  }
  // A language switch redraws the lists and the total in the new language.
  document.addEventListener("qm-lang", function () {
    if (!last) return;
    totalEl.textContent = fmt(last.total_members || 0);
    render(last);
  });

  fetch("/api/scoreboard/india")
    .then(function (r) { return r.json(); })
    .then(function (data) {
      last = data;
      countUp(totalEl, data.total_members || 0);
      render(data);
    })
    .catch(function (err) { console.error("Failed to load the India scoreboard", err); });
})();
