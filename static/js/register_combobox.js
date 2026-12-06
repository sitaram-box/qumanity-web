/**
 * register_combobox.js — the one type-to-search menu used by the registration "Your places" step
 * (2026-12-02 redesign, commit 2): country, state, district, tehsil, village and mother tongue.
 *
 * An <input role="combobox"> with a listbox under it: type to filter (matches at the start of a
 * word rank first), arrow keys move, Enter picks, Escape closes. Optional extra:
 *   cantFind -- { label(), when(), onTick(query) }: while when() is true, the very last row of the
 *               list is a small "Can't find it?" tick box; choosing it closes the menu and calls
 *               onTick with whatever was typed (used for Tehsil and Village).
 * An item may carry `local`, its name in the page's language (localization plan Step 4): the menu
 * and the field then show "English / native", and typing either name finds it. `label` stays the
 * English name, which is what the rest of the form and the server use.
 * All item text goes in through textContent, never as HTML.
 *
 * Usage:
 *   var c = QMCombo.create(inputEl, { onSelect: function (item) {}, emptyText: "No matches" });
 *   c.setItems([{ id: "CS.DL", label: "Delhi", sub: "Central zone" }, ...]);
 *   c.setValue("CS.DL");  c.clear();  c.setDisabled(true, "Choose a district first");
 */
(function (global) {
  "use strict";

  var uid = 0;

  function shownText(it) { return it && it.local && it.local !== it.label ? it.label + " / " + it.local : (it ? it.label : ""); }
  function norm(s) { return String(s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, ""); }

  function create(input, opts) {
    opts = opts || {};
    var id = "qm-combo-" + (++uid);
    var items = [];
    var shown = [];        // rows currently in the list: items, then {cantFind: true} if offered
    var active = -1;
    var selected = null;
    var MAX = opts.max || 300;

    var wrap = document.createElement("div");
    wrap.className = "qm-combo";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    var list = document.createElement("ul");
    list.className = "qm-combo-list";
    list.id = id + "-list";
    list.setAttribute("role", "listbox");
    list.hidden = true;
    wrap.appendChild(list);

    input.setAttribute("role", "combobox");
    input.setAttribute("aria-autocomplete", "list");
    input.setAttribute("aria-expanded", "false");
    input.setAttribute("aria-controls", list.id);
    input.setAttribute("autocomplete", "off");
    input.setAttribute("spellcheck", "false");

    function query() { return input.value.trim(); }

    function filter(q) {
      var nq = norm(q);
      var pool = items;
      if (!nq || (selected && q === shownText(selected))) return pool.slice(0, MAX);
      var starts = [], inside = [];
      pool.forEach(function (it) {
        var l = norm(it.label), lo = norm(it.local);
        if (l.indexOf(nq) === 0 || l.indexOf(" " + nq) !== -1 || (lo && lo.indexOf(nq) === 0)) starts.push(it);
        else if (l.indexOf(nq) !== -1 || (lo && lo.indexOf(nq) !== -1) || norm(it.sub).indexOf(nq) !== -1) inside.push(it);
      });
      return starts.concat(inside).slice(0, MAX);
    }

    function render() {
      var q = query();
      shown = filter(q);
      var cant = opts.cantFind && opts.cantFind.when() ? { cantFind: true, q: selected && q === shownText(selected) ? "" : q } : null;
      list.textContent = "";
      if (!shown.length) {
        var none = document.createElement("li");
        none.className = "qm-combo-empty";
        none.textContent = opts.emptyText || "No matches";
        list.appendChild(none);
      }
      function row(it, i) {
        var li = document.createElement("li");
        li.id = id + "-opt-" + i;
        li.setAttribute("role", "option");
        if (it.cantFind) {
          li.className = "qm-combo-cant";
          var box = document.createElement("i");
          box.setAttribute("aria-hidden", "true");
          li.appendChild(box);
          li.appendChild(document.createTextNode(opts.cantFind.label()));
        } else {
          var b = document.createElement("span");
          b.textContent = shownText(it);
          li.appendChild(b);
          if (it.sub) { var s = document.createElement("small"); s.textContent = it.sub; li.appendChild(s); }
          if (selected && it.id === selected.id) li.setAttribute("aria-selected", "true");
        }
        li.addEventListener("mousedown", function (e) { e.preventDefault(); choose(i); });
        list.appendChild(li);
      }
      shown.forEach(row);
      if (items.length > MAX && shown.length >= MAX) {
        var more = document.createElement("li");
        more.className = "qm-combo-empty";
        more.textContent = opts.moreText || "Type to search the full list";
        list.appendChild(more);
      }
      // "Can't find it?" is always the very last row.
      if (cant) { shown.push(cant); row(cant, shown.length - 1); }
      var first = shown.length && !shown[0].cantFind ? 0 : -1;
      setActive(selected ? indexOfSelected() : first);
    }

    function indexOfSelected() {
      for (var i = 0; i < shown.length; i++) if (!shown[i].cantFind && shown[i].id === selected.id) return i;
      return shown.length && !shown[0].cantFind ? 0 : -1;
    }

    function rowEl(i) { return i >= 0 ? document.getElementById(id + "-opt-" + i) : null; }
    function setActive(i) {
      active = i;
      var li = rowEl(i);
      Array.prototype.forEach.call(list.children, function (c) { c.classList.toggle("is-active", c === li); });
      if (li) {
        input.setAttribute("aria-activedescendant", li.id);
        if (li.offsetTop < list.scrollTop) list.scrollTop = li.offsetTop;
        else if (li.offsetTop + li.offsetHeight > list.scrollTop + list.clientHeight) list.scrollTop = li.offsetTop + li.offsetHeight - list.clientHeight;
      } else input.removeAttribute("aria-activedescendant");
    }

    function open() {
      if (input.disabled) return;
      render();
      list.hidden = false;
      wrap.classList.add("is-open");
      // Bring the open list fully on screen when the field sits low on the page.
      var r = list.getBoundingClientRect();
      if (r.bottom > window.innerHeight) window.scrollBy({ top: Math.min(r.bottom - window.innerHeight + 12, r.top - 80), behavior: "smooth" });
      input.setAttribute("aria-expanded", "true");
    }
    function close() {
      list.hidden = true;
      wrap.classList.remove("is-open");
      input.setAttribute("aria-expanded", "false");
      input.removeAttribute("aria-activedescendant");
    }

    function choose(i) {
      var it = shown[i];
      if (!it) return;
      if (it.cantFind) {
        close();
        opts.cantFind.onTick(it.q);
        return;
      }
      selected = it;
      input.value = shownText(it);
      close();
      if (opts.onSelect) opts.onSelect(it);
    }

    input.addEventListener("focus", function () { input.select(); open(); });
    input.addEventListener("click", open);
    input.addEventListener("input", open);
    input.addEventListener("keydown", function (e) {
      if (e.key === "ArrowDown") { e.preventDefault(); if (list.hidden) open(); else setActive(Math.min(active + 1, shown.length - 1)); }
      else if (e.key === "ArrowUp") { e.preventDefault(); setActive(Math.max(active - 1, 0)); }
      else if (e.key === "Enter") { if (!list.hidden && active >= 0) { e.preventDefault(); choose(active); } }
      else if (e.key === "Escape") { if (!list.hidden) { e.preventDefault(); close(); input.value = shownText(selected); } }
      else if (e.key === "Tab") { close(); }
    });
    input.addEventListener("blur", function () {
      close();
      // Typed text that wasn't picked from the list never counts as an answer.
      input.value = shownText(selected);
    });

    return {
      input: input,
      setItems: function (list2) { items = list2 || []; if (selected && !items.some(function (it) { return it.id === selected.id; })) { selected = null; input.value = ""; } },
      setValue: function (itemId, fallbackItem) {
        selected = null;
        for (var i = 0; i < items.length; i++) if (items[i].id === itemId) { selected = items[i]; break; }
        if (!selected && fallbackItem) selected = fallbackItem;
        input.value = shownText(selected);
      },
      value: function () { return selected; },
      clear: function () { selected = null; input.value = ""; },
      setDisabled: function (off, placeholder) {
        input.disabled = !!off;
        if (placeholder !== undefined) input.placeholder = placeholder;
        wrap.classList.toggle("is-disabled", !!off);
        if (off) close();
      },
      focus: function () { input.focus(); },
    };
  }

  global.QMCombo = { create: create };
})(window);
