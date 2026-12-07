// Admin Database Viewer: table search for the sidebar (2026-12-02).
// By default the sidebar shows only `users` (plus whichever table is open). Typing in the
// search box shows every table whose name contains the text; Enter opens the first match.
(function () {
  var input = document.getElementById("dbv-table-search");
  var hint = document.getElementById("dbv-table-hint");
  if (!input) return;
  var links = Array.prototype.slice.call(document.querySelectorAll(".dbv-tables a[data-table]"));
  var defaultHint = hint ? hint.textContent : "";
  function T(key, english, vars) {
    if (window.QM && QM.i18n) return QM.i18n.t(key, english, vars);
    return vars ? String(english).replace(/\{(\w+)\}/g, function (m, n) { return n in vars ? String(vars[n]) : m; }) : english;
  }

  function isDefault(a) {
    return a.dataset.table === "users" || a.classList.contains("is-active");
  }

  function apply() {
    var q = input.value.trim().toLowerCase();
    var shown = 0;
    links.forEach(function (a) {
      var show = q ? a.dataset.table.toLowerCase().indexOf(q) !== -1 : isDefault(a);
      a.hidden = !show;
      if (show) shown++;
    });
    if (hint) {
      hint.textContent = q ? (shown ? T("office.db.matches", "{n} match(es)", { n: shown }) : T("office.db.no_match", "No table matches.")) : defaultHint;
    }
  }

  input.addEventListener("input", apply);
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter") {
      var first = links.filter(function (a) { return !a.hidden; })[0];
      if (first && input.value.trim()) window.location.href = first.href;
    } else if (e.key === "Escape") {
      input.value = "";
      apply();
    }
  });
})();
