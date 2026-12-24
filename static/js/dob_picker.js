/**
 * dob_picker.js — 3-column scroll-wheel date-of-birth picker (QMDobWheel.create).
 *
 * Mirrors time_picker.js's own shape: a modal built entirely in JS, appended to the field's
 * own host element, with Cancel/OK and a backdrop. Day/Month/Year sit side by side, each a
 * tall list of rows inside a short (3-row) overflow:auto box with CSS scroll-snap; the centre
 * row is the picked value. The caller's native <select> elements (hidden, not removed -- see
 * register.html's dob-field block) are the single source of truth: this picker only reads them
 * when it opens and only writes them -- with real "change" events -- when Cancel/OK is pressed,
 * so every existing hook in register.js (populateDobDays, syncDobHidden, draft save/restore,
 * dobProblem validation, the review step) keeps working unchanged.
 */
(function (global) {
  "use strict";

  var ROW_H = 44;     // px, each row/pad slot in a column
  var VISIBLE = 3;     // rows shown at once (top dimmed, centre picked, bottom dimmed)
  var COL_H = ROW_H * VISIBLE;

  function create(opts) {
    var daySelect = opts.daySelect, monthSelect = opts.monthSelect, yearSelect = opts.yearSelect;
    var displayInput = opts.displayInput, trigger = opts.trigger, host = opts.host;

    function T(key, fallback) { return window.QM && QM.i18n ? QM.i18n.t(key, fallback) : fallback; }
    function esc(text) { return String(text).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }

    // Option lists read straight from the native selects register.js already built, so the
    // picker never needs its own copy of the month names or the year range to stay in sync with.
    function optionsOf(select) {
      return Array.prototype.slice.call(select.options, 1).map(function (o) { return { value: o.value, label: o.textContent }; });
    }
    var monthOptions = optionsOf(monthSelect);   // [{value:"1", label:"January"}, ...]
    var yearOptions = optionsOf(yearSelect);      // [{value:"2026", label:"2026"}, ...] (newest first)
    function daysInMonth(month, year) { return (month && year) ? new Date(year, month, 0).getDate() : 31; }

    var open = false;
    var state = { day: 1, month: 1, year: parseInt(yearOptions[0].value, 10) };

    var backdrop = document.createElement("div");
    backdrop.className = "qm-dp-backdrop"; backdrop.hidden = true;
    var pop = document.createElement("div");
    pop.className = "qm-dp";
    pop.hidden = true;
    pop.setAttribute("role", "dialog");
    pop.innerHTML =
      '<div class="qm-dp-heads">' +
        '<span>' + esc(T("register.dob_field.day", "Day")) + '</span>' +
        '<span>' + esc(T("register.dob_field.month", "Month")) + '</span>' +
        '<span>' + esc(T("register.dob_field.year", "Year")) + '</span>' +
      '</div>' +
      '<div class="qm-dp-wheels">' +
        '<div class="qm-dp-col" data-col="day" tabindex="0" role="spinbutton"></div>' +
        '<div class="qm-dp-col" data-col="month" tabindex="0" role="spinbutton"></div>' +
        '<div class="qm-dp-col" data-col="year" tabindex="0" role="spinbutton"></div>' +
        '<div class="qm-dp-highlight" aria-hidden="true"></div>' +
      '</div>' +
      '<div class="qm-dp-actions">' +
        '<button type="button" class="qm-btn qm-btn-ghost" data-act="cancel">' + esc(T("reg_dp_cancel", "Cancel")) + '</button>' +
        '<button type="button" class="qm-btn qm-btn-primary" data-act="ok">' + esc(T("reg_dp_ok", "OK")) + '</button>' +
      '</div>';
    host.appendChild(backdrop);
    host.appendChild(pop);

    var dayCol = pop.querySelector('[data-col="day"]');
    var monthCol = pop.querySelector('[data-col="month"]');
    var yearCol = pop.querySelector('[data-col="year"]');

    function reducedMotion() { return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches; }

    // Builds a column's rows: one pad slot, the values, one pad slot -- so the first and last
    // real value can still be scrolled all the way to the centre row.
    function buildCol(col, items, selectedValue) {
      col.innerHTML = "";
      var pad1 = document.createElement("div"); pad1.className = "qm-dp-pad"; col.appendChild(pad1);
      var selIndex = 0;
      items.forEach(function (it, i) {
        var row = document.createElement("div");
        row.className = "qm-dp-row";
        row.textContent = it.label;
        row.setAttribute("data-value", it.value);
        col.appendChild(row);
        if (String(it.value) === String(selectedValue)) selIndex = i;
      });
      var pad2 = document.createElement("div"); pad2.className = "qm-dp-pad"; col.appendChild(pad2);
      markCenter(col, selIndex + 1);
      scrollColTo(col, selIndex + 1, true);
    }

    function markCenter(col, index) {
      Array.prototype.forEach.call(col.children, function (row, i) { row.classList.toggle("is-center", i === index); });
    }

    // A column's child at `index` (0 = the top pad slot, 1 = the first real row, ...) sits
    // vertically centred in the 3-row viewport when the row above it is scrolled just out of
    // view -- i.e. at scrollTop (index - 1) * ROW_H, not index * ROW_H.
    function scrollColTo(col, index, instant) {
      col.scrollTo({ top: (index - 1) * ROW_H, behavior: instant || reducedMotion() ? "auto" : "smooth" });
    }

    function centerIndex(col) { return Math.round(col.scrollTop / ROW_H) + 1; }

    function valueAt(col, index) {
      var row = col.children[index];
      return row && row.classList.contains("qm-dp-row") ? row.getAttribute("data-value") : null;
    }
    // Whatever is centred in a column right now, read straight off the DOM -- not the (possibly
    // not-yet-settled) `state` -- so a month/year rebuild or an OK press mid-flick never loses a
    // value the visitor has already scrolled to but whose own debounce hasn't fired yet.
    function currentValue(col) { return valueAt(col, centerIndex(col)); }

    function renderDayCol(instant) {
      var count = daysInMonth(state.month, state.year);
      if (state.day > count) state.day = count;
      var items = []; for (var d = 1; d <= count; d++) items.push({ value: String(d), label: String(d) });
      buildCol(dayCol, items, String(state.day));
      if (instant) scrollColTo(dayCol, parseInt(state.day, 10), true);
    }

    // Debounced "scroll settled" handling per column: snap already lands it exactly on a row,
    // this just reads which one and (for month/year) rebuilds the day column to match.
    function wireCol(col, onSettle) {
      var t = null;
      col.addEventListener("scroll", function () {
        clearTimeout(t);
        t = setTimeout(function () {
          var idx = centerIndex(col);
          markCenter(col, idx);
          var v = valueAt(col, idx);
          if (v !== null) onSettle(v);
        }, 120);
      });
      col.addEventListener("click", function (e) {
        var row = e.target.closest(".qm-dp-row");
        if (!row) return;
        var idx = Array.prototype.indexOf.call(col.children, row);
        scrollColTo(col, idx);
      });
      col.addEventListener("keydown", function (e) {
        var idx = centerIndex(col);
        if (e.key === "ArrowUp") { e.preventDefault(); scrollColTo(col, Math.max(1, idx - 1)); }
        else if (e.key === "ArrowDown") { e.preventDefault(); scrollColTo(col, Math.min(col.children.length - 2, idx + 1)); }
        else if (e.key === "Home") { e.preventDefault(); scrollColTo(col, 1); }
        else if (e.key === "End") { e.preventDefault(); scrollColTo(col, col.children.length - 2); }
      });
    }
    wireCol(dayCol, function (v) { state.day = parseInt(v, 10); });
    wireCol(monthCol, function (v) {
      state.month = parseInt(v, 10);
      state.day = parseInt(currentValue(dayCol) || state.day, 10); // the day column's own debounce may not have settled yet
      renderDayCol(true);
    });
    wireCol(yearCol, function (v) {
      state.year = parseInt(v, 10);
      state.day = parseInt(currentValue(dayCol) || state.day, 10);
      renderDayCol(true);
    });

    function formatDisplay(d, m, y) {
      var mLabel = monthOptions[m - 1] ? monthOptions[m - 1].label : m;
      return d + " " + mLabel + " " + y;
    }

    function commit() {
      // Read every column's own current centre directly -- not `state` -- so pressing OK right
      // after a flick, before that column's 120ms debounce has settled, still commits what's
      // actually centred on screen rather than a stale value.
      var d = parseInt(currentValue(dayCol) || state.day, 10);
      var m = parseInt(currentValue(monthCol) || state.month, 10);
      var y = parseInt(currentValue(yearCol) || state.year, 10);
      daySelect.value = String(d);
      monthSelect.value = String(m);
      yearSelect.value = String(y);
      [daySelect, monthSelect, yearSelect].forEach(function (el) { el.dispatchEvent(new Event("change", { bubbles: true })); });
      displayInput.value = formatDisplay(d, m, y);
      displayInput.dispatchEvent(new Event("change", { bubbles: true }));
    }

    function syncDisplay() {
      displayInput.value = (daySelect.value && monthSelect.value && yearSelect.value)
        ? (parseInt(daySelect.value, 10) + " " + (monthOptions[parseInt(monthSelect.value, 10) - 1] || {}).label + " " + yearSelect.value)
        : "";
    }

    function openPop() {
      // Picks up wherever the native selects currently stand (typed by the old flow, restored
      // from a draft, or left over from a previous visit to this picker).
      if (daySelect.value && monthSelect.value && yearSelect.value) {
        state.day = parseInt(daySelect.value, 10); state.month = parseInt(monthSelect.value, 10); state.year = parseInt(yearSelect.value, 10);
      } else if (!state.month) {
        state.day = 1; state.month = 1; state.year = parseInt(yearOptions[0].value, 10) - 25;
      }
      buildCol(monthCol, monthOptions, String(state.month));
      buildCol(yearCol, yearOptions, String(state.year));
      renderDayCol(true);
      pop.querySelector('[data-act="cancel"]').textContent = T("reg_dp_cancel", "Cancel");
      pop.querySelector('[data-act="ok"]').textContent = T("reg_dp_ok", "OK");
      pop.hidden = false; backdrop.hidden = false;
      open = true;
      dayCol.focus();
    }
    function closePop() { pop.hidden = true; backdrop.hidden = true; open = false; }
    backdrop.addEventListener("click", closePop);

    pop.querySelector('[data-act="ok"]').addEventListener("click", function () { commit(); closePop(); });
    pop.querySelector('[data-act="cancel"]').addEventListener("click", closePop);
    displayInput.addEventListener("click", function () { open ? closePop() : openPop(); });
    trigger.addEventListener("click", function () { open ? closePop() : openPop(); });
    document.addEventListener("keydown", function (e) {
      if (!open) return;
      if (e.key === "Escape") closePop();
    });
    document.addEventListener("mousedown", function (e) {
      if (open && !host.contains(e.target)) closePop();
    });

    // Redraws the month column's labels after a language switch, same trigger as register.js's
    // own re-labelling of dobMonthSelect's <option> text (the "qm-lang" event).
    function refreshMonthNames() {
      monthOptions = optionsOf(monthSelect);
      if (!pop.hidden) buildCol(monthCol, monthOptions, String(state.month));
    }

    return { syncDisplay: syncDisplay, refreshMonthNames: refreshMonthNames };
  }

  global.QMDobWheel = { create: create };
})(window);
