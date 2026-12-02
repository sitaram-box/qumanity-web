/**
 * register.js — registration wizard orchestration (4 steps).
 *
 * 2026-12-02 redesign, commit 1: the stepper now reads About you -> Your places -> Sign-in ->
 * Review. "About you" is screen-private (name, gender, birth date/time, spiritual path);
 * "Your places" is still the two location screens below (screen-global, then screen-public when
 * needed) until commit 2 merges them; "Sign-in" is the new screen-signin (PIN, email, phone,
 * referral), moved out of the old Step 1. Nothing sent to /api/auth/register changed.
 *
 * Older notes, still accurate for the location screens:
 * Step 2 (Global Account): Birth Location + Present Location, both on one
 * screen, Continent -> Country dropdowns (worldwide). The map is the Indian
 * Sub-continent as ONE highlighted region (no inner borders, no whole-Earth
 * view — see subcontinent.js); its 9 countries are also offered as quick-pick
 * chips under the map.
 * Step 3 (Public Account, conditional on the present location being in the
 * Indian Sub-continent: India, Nepal, Bhutan, Bangladesh, Myanmar, Sri Lanka,
 * Pakistan, Balochistan, Afghanistan): Birth/Present tabs, Zone/State/
 * District/Tehsil/Village dropdowns for whichever of the 9 countries is
 * selected. India additionally gets its clickable state map; the other 8 show
 * the Sub-continent map.
 * Step 4 (Review & Submit): shows everything collected, then POSTs the
 * whole thing to /api/auth/register in one call (which also sets the
 * session), and reveals the real Private ID / Account ID in place of the
 * Submit button. No Kundali screen here — that now lives on /dashboard.
 */
(function () {
  "use strict";

  var STEP_ORDER = ["private", "global", "public", "signin", "review"];
  // Which of the 4 stepper items each screen belongs to.
  var STEPPER_FOR = { private: "about", global: "places", public: "places", signin: "signin", review: "review" };
  var STEPPER_ORDER = ["about", "places", "signin", "review"];
  var STEPPER_FIRST_SCREEN = { about: "private", places: "global", signin: "signin", review: "review" };
  var state = {
    currentStep: "private",
    maxStepIndex: 0,
    form: null,
    birthLocation: null,
    presentLocation: null,
    birthPublic: { zone: null, state: null, district: null, tehsil: null, village: null },
    presentPublic: { zone: null, state: null, district: null, tehsil: null, village: null },
    registeredResult: null,
  };

  var worldData = null;
  var indiaStates = null; // { zones: [...all 9 countries' zones, each tagged with country_id] }
  var indiaDistricts = null; // { states: { <stateId>: { districts: [...] } } } for all 9 countries
  var countryLabels = {}; // country id -> tier names (Zone/State/District/Tehsil/Village for India, each country's own for the rest)
  var locationLanguages = { by_state: {}, by_country: {} }; // static/data/location_languages.json -- drives computeSuggestedLanguages()

  var screens = {
    private: document.getElementById("screen-private"),
    global: document.getElementById("screen-global"),
    public: document.getElementById("screen-public"),
    signin: document.getElementById("screen-signin"),
    review: document.getElementById("screen-review"),
  };
  var stepEls = Array.prototype.slice.call(document.querySelectorAll(".qm-stepper-item"));

  // ---- Language (2026-12-02): every new label carries a data-i18n key. A visitor who already
  // picked a language on the homepage (home_i18n.js, localStorage "qm_home_lang") sees it here
  // too; any key missing from that language's static/locales/<code>.json keeps its English. ----
  var T = {};
  function t(key, fallback) { return (T && T[key]) || fallback; }
  (function applySavedLanguage() {
    var lang = "en";
    try { lang = localStorage.getItem("qm_home_lang") || "en"; } catch (e) {}
    if (lang === "en") return;
    fetch("/static/locales/" + lang + ".json")
      .then(function (r) { if (!r.ok) throw new Error("no locale file"); return r.json(); })
      .then(function (data) {
        T = data || {};
        document.documentElement.setAttribute("lang", lang);
        Array.prototype.forEach.call(document.querySelectorAll("[data-i18n]"), function (el) {
          if (T[el.getAttribute("data-i18n")]) el.textContent = T[el.getAttribute("data-i18n")];
        });
        updateCompactStepper();
      })
      .catch(function () {});
  })();

  // ---- Shared lookups ----
  function findWorldEntry(qmCountryId) {
    if (!worldData || !qmCountryId) return null;
    for (var i = 0; i < worldData.continents.length; i++) {
      var c = worldData.continents[i];
      for (var j = 0; j < c.countries.length; j++) {
        if (c.countries[j].id === qmCountryId) return { continent: c, country: c.countries[j] };
      }
    }
    return null;
  }
  function findWorldEntryByCode(countryCode) {
    if (!worldData) return null;
    for (var i = 0; i < worldData.continents.length; i++) {
      var c = worldData.continents[i];
      for (var j = 0; j < c.countries.length; j++) {
        if (c.countries[j].code === countryCode) return { continent: c, country: c.countries[j] };
      }
    }
    return null;
  }
  function findContinentByCode(code) {
    if (!worldData) return null;
    for (var i = 0; i < worldData.continents.length; i++) {
      if (worldData.continents[i].code === code) return worldData.continents[i];
    }
    return null;
  }
  function findZoneById(id) {
    if (!indiaStates || !id) return null;
    return indiaStates.zones.filter(function (z) { return z.id === id; })[0] || null;
  }
  function findStateById(id) {
    if (!indiaStates || !id) return null;
    for (var i = 0; i < indiaStates.zones.length; i++) {
      var z = indiaStates.zones[i];
      for (var j = 0; j < z.states.length; j++) {
        if (z.states[j].id === id) return z.states[j];
      }
    }
    return null;
  }
  function findDistrictInState(stateId, districtId) {
    var stateData = indiaDistricts && indiaDistricts.states[stateId];
    if (!stateData || !districtId) return null;
    return stateData.districts.filter(function (d) { return d.id === districtId; })[0] || null;
  }
  function copyToClipboard(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text);
  }

  // ---- Step navigation ----
  function goToStep(stepName) {
    state.currentStep = stepName;
    var idx = STEP_ORDER.indexOf(stepName);
    if (idx > state.maxStepIndex) state.maxStepIndex = idx;

    Object.keys(screens).forEach(function (name) {
      screens[name].classList.toggle("is-active", name === stepName);
    });
    var current = STEPPER_FOR[stepName];
    var curIdx = STEPPER_ORDER.indexOf(current);
    stepEls.forEach(function (el) {
      var s = el.getAttribute("data-step");
      var sIdx = STEPPER_ORDER.indexOf(s);
      el.classList.toggle("is-active", s === current);
      el.classList.toggle("is-done", sIdx < curIdx);
      el.classList.toggle("is-reachable", STEP_ORDER.indexOf(STEPPER_FIRST_SCREEN[s]) <= state.maxStepIndex && s !== current);
      if (s === current) el.setAttribute("aria-current", "step"); else el.removeAttribute("aria-current");
    });
    updateCompactStepper();

    if (stepName === "global") enterGlobalStep();
    if (stepName === "public") enterPublicStep();
    if (stepName === "review") renderReview();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }
  // Phone stepper: "Step 2 of 4 · Your places".
  function updateCompactStepper() {
    var el = document.getElementById("qm-stepper-compact-text");
    var item = document.querySelector(".qm-stepper-item.is-active");
    if (!el || !item) return;
    var n = STEPPER_ORDER.indexOf(item.getAttribute("data-step")) + 1;
    var name = item.querySelector("[data-i18n^='reg_step_']").textContent;
    el.textContent = t("reg_step_of", "Step {n} of 4").replace("{n}", n) + " · " + name;
  }
  // A done step can be reopened by clicking it.
  stepEls.forEach(function (el) {
    el.addEventListener("click", function () {
      var first = STEPPER_FIRST_SCREEN[el.getAttribute("data-step")];
      if (STEP_ORDER.indexOf(first) <= state.maxStepIndex && STEPPER_FOR[state.currentStep] !== el.getAttribute("data-step")) goToStep(first);
    });
  });

  // ==================== Step 1: Private Account ====================
  var privateForm = document.getElementById("private-form");
  var privateFormError = document.getElementById("private-form-error");
  var signinForm = document.getElementById("signin-form");
  var signinFormError = document.getElementById("signin-form-error");

  // ---- Field errors (2026-12-02): shown under the field itself, with a red edge on its box;
  // the summary line at the top only appears when Continue is pressed with problems left. ----
  function fieldWrap(el) { return el.closest(".qm-f"); }
  function setFieldError(el, msg) {
    var wrap = fieldWrap(el);
    if (!wrap) return;
    var p = wrap.querySelector(".qm-f-error");
    wrap.classList.add("is-invalid");
    if (p) { p.textContent = msg; p.hidden = false; if (!p.id) p.id = (el.id || "f") + "-error"; }
    var target = wrap.querySelector("input:not([type=hidden]), select, button") || el;
    target.setAttribute("aria-invalid", "true");
    if (p) target.setAttribute("aria-describedby", p.id);
  }
  function clearFieldError(el) {
    var wrap = fieldWrap(el);
    if (!wrap) return;
    wrap.classList.remove("is-invalid");
    var p = wrap.querySelector(".qm-f-error");
    if (p) { p.hidden = true; p.textContent = ""; }
    Array.prototype.forEach.call(wrap.querySelectorAll("[aria-invalid]"), function (x) { x.removeAttribute("aria-invalid"); });
  }
  // Runs every check in `checks` ([element, message-or-null]); shows each problem under its field,
  // the count at the top, and moves focus to the first problem. Returns true when all pass.
  function runChecks(checks, summaryEl) {
    var bad = checks.filter(function (c) { return c[1]; });
    checks.forEach(function (c) { if (c[1]) setFieldError(c[0], c[1]); else clearFieldError(c[0]); });
    summaryEl.hidden = !bad.length;
    if (!bad.length) return true;
    summaryEl.textContent = bad.length === 1 ? bad[0][1]
      : t("reg_fix_n", "Please fix the {n} highlighted fields.").replace("{n}", bad.length);
    var first = fieldWrap(bad[0][0]);
    var focusable = first && first.querySelector("input:not([type=hidden]), select, button");
    if (focusable) focusable.focus();
    return false;
  }

  // ---- Combined Date of Birth (Day/Month/Year selects, kept in sync with a hidden field-dob). ----
  var dobDaySelect = document.getElementById("field-dob-day");
  var dobMonthSelect = document.getElementById("field-dob-month");
  var dobYearSelect = document.getElementById("field-dob-year");
  var dobHidden = document.getElementById("field-dob");
  var MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  var todayISO = new Date().toISOString().slice(0, 10);
  var currentYear = new Date().getFullYear();

  MONTH_NAMES.forEach(function (name, i) {
    var opt = document.createElement("option");
    opt.value = String(i + 1); opt.textContent = name;
    dobMonthSelect.appendChild(opt);
  });
  for (var dobYear = currentYear; dobYear >= currentYear - 120; dobYear--) {
    var yearOpt = document.createElement("option");
    yearOpt.value = String(dobYear); yearOpt.textContent = String(dobYear);
    dobYearSelect.appendChild(yearOpt);
  }

  function populateDobDays() {
    var month = parseInt(dobMonthSelect.value, 10);
    var year = parseInt(dobYearSelect.value, 10);
    var daysInMonth = (month && year) ? new Date(year, month, 0).getDate() : 31;
    var currentDay = dobDaySelect.value;
    dobDaySelect.innerHTML = '<option value="">Day</option>';
    for (var d = 1; d <= daysInMonth; d++) {
      var opt = document.createElement("option");
      opt.value = String(d); opt.textContent = String(d);
      dobDaySelect.appendChild(opt);
    }
    if (currentDay && parseInt(currentDay, 10) <= daysInMonth) dobDaySelect.value = currentDay;
  }
  populateDobDays();

  function syncDobHidden() {
    var d = dobDaySelect.value, m = dobMonthSelect.value, y = dobYearSelect.value;
    dobHidden.value = (d && m && y) ? (y + "-" + m.padStart(2, "0") + "-" + d.padStart(2, "0")) : "";
  }
  dobMonthSelect.addEventListener("change", function () { populateDobDays(); syncDobHidden(); });
  dobYearSelect.addEventListener("change", function () { populateDobDays(); syncDobHidden(); });
  dobDaySelect.addEventListener("change", syncDobHidden);

  // (The calendar button beside the Day/Month/Year menus was dropped in the 2026-12-02 redesign:
  // three menus are the quickest way to enter a date decades back.)

  QMTimePicker.create({
    displayInput: document.getElementById("field-tob-display"),
    hiddenInput: document.getElementById("field-tob"),
    trigger: document.getElementById("field-tob-btn"),
    host: document.getElementById("tob-field"),
  });

  // "I don't remember my exact birth time": locks the clock picker and clears whatever was
  // picked -- the backend (api_auth_register) discards any tob sent alongside tob_unknown=true
  // and defaults to noon itself, but clearing it here too means the review screen never shows a
  // specific time next to an admission that it isn't a real one.
  var tobUnknownCheckbox = document.getElementById("field-tob-unknown");
  var tobDisplay = document.getElementById("field-tob-display");
  var tobBtn = document.getElementById("field-tob-btn");
  tobUnknownCheckbox.addEventListener("change", function () {
    var unknown = tobUnknownCheckbox.checked;
    tobDisplay.disabled = unknown;
    tobBtn.disabled = unknown;
    document.getElementById("tob-field").classList.toggle("is-tob-unknown", unknown);
    if (unknown) clearFieldError(tobDisplay);
    if (unknown) {
      document.getElementById("field-tob").value = "";
      tobDisplay.value = "";
    }
  });

  // "I have a middle name" (2026-11-01): hidden by default so the form reads as just First/Last
  // -- revealing Middle Name between them needs no DOM reordering since it already sits there in
  // the markup (templates/register.html), just [hidden]. Unchecking clears it, same reasoning as
  // the tob-unknown checkbox just above: a value left behind in a hidden field would still get
  // submitted.
  var hasMiddleCheckbox = document.getElementById("field-has-middle-name");
  var middleNameWrap = document.getElementById("field-middle-name-wrap");
  hasMiddleCheckbox.addEventListener("change", function () {
    middleNameWrap.hidden = !hasMiddleCheckbox.checked;
    if (!hasMiddleCheckbox.checked) document.getElementById("field-middle-name").value = "";
  });

  var genderInput = document.getElementById("field-gender");
  var genderButtons = Array.prototype.slice.call(document.querySelectorAll("#gender-group [data-gender]"));
  genderButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      genderInput.value = btn.getAttribute("data-gender");
      genderButtons.forEach(function (b) {
        b.classList.toggle("is-active", b === btn);
        b.setAttribute("aria-checked", b === btn ? "true" : "false");
      });
      clearFieldError(genderInput);
    });
  });

  // ---- Keep what was typed: a draft of Step 1 survives a page refresh (passwords are never stored) ----
  var DRAFT_KEY = "qm_reg_draft";
  var draftFields = ["field-first-name", "field-middle-name", "field-last-name", "field-religion", "field-email", "field-phone", "field-referred-by"];
  function saveDraft() {
    try {
      var d = { gender: genderInput.value, dob: [dobDaySelect.value, dobMonthSelect.value, dobYearSelect.value], tob: document.getElementById("field-tob").value };
      draftFields.forEach(function (id) { d[id] = document.getElementById(id).value; });
      sessionStorage.setItem(DRAFT_KEY, JSON.stringify(d));
    } catch (e) {}
  }
  function restoreDraft() {
    var d = null;
    try { d = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || "null"); } catch (e) {}
    if (!d) return;
    draftFields.forEach(function (id) { if (d[id]) document.getElementById(id).value = d[id]; });
    if (d["field-middle-name"]) { hasMiddleCheckbox.checked = true; middleNameWrap.hidden = false; }
    if (d.gender) genderButtons.forEach(function (b) { if (b.getAttribute("data-gender") === d.gender) b.click(); });
    if (d.dob && d.dob[1] && d.dob[2]) {
      dobYearSelect.value = d.dob[2]; dobMonthSelect.value = d.dob[1]; populateDobDays(); dobDaySelect.value = d.dob[0]; syncDobHidden();
    }
    if (/^\d{2}:\d{2}$/.test(d.tob || "")) {
      var h = parseInt(d.tob.slice(0, 2), 10);
      document.getElementById("field-tob").value = d.tob;
      document.getElementById("field-tob-display").value =
        String(h % 12 === 0 ? 12 : h % 12).padStart(2, "0") + ":" + d.tob.slice(3) + " " + (h >= 12 ? "PM" : "AM");
    }
  }
  restoreDraft();
  privateForm.addEventListener("input", saveDraft);
  signinForm.addEventListener("input", saveDraft);

  // ---- Referral-ID autocomplete (2026-10-28): native <datalist>, no custom dropdown component --
  // GET /api/public-ids/suggest only ever matches 6+ digits (server-enforced; this debounce is
  // just to avoid a request per keystroke, not the actual guard), and only ever returns bare
  // 12-digit codes -- never a name, never a location. ----
  (function () {
    var input = document.getElementById("field-referred-by");
    var list = document.getElementById("field-referred-by-suggestions");
    if (!input || !list) return;
    var debounceTimer = null;
    input.addEventListener("input", function () {
      clearTimeout(debounceTimer);
      var q = input.value.trim();
      if (!/^\d{6,}$/.test(q)) { list.innerHTML = ""; return; }
      debounceTimer = setTimeout(function () {
        fetch("/api/public-ids/suggest?q=" + encodeURIComponent(q))
          .then(function (r) { return r.json(); })
          .then(function (d) {
            list.innerHTML = "";
            (d.suggestions || []).forEach(function (code) {
              var opt = document.createElement("option");
              opt.value = code;
              list.appendChild(opt);
            });
          })
          .catch(function () {});
      }, 300);
    });
  })();
  privateForm.addEventListener("change", saveDraft);
  signinForm.addEventListener("change", saveDraft);
  genderButtons.forEach(function (b) { b.addEventListener("click", saveDraft); });

  var testPwBtn = document.getElementById("use-test-password");
  if (testPwBtn) testPwBtn.addEventListener("click", function () {
    document.getElementById("field-password").value = testPwBtn.getAttribute("data-pw");
    document.getElementById("field-password-confirm").value = testPwBtn.getAttribute("data-pw");
    updatePinMatch();
  });

  // Item 13a: PIN show/hide toggle
  Array.prototype.forEach.call(document.querySelectorAll(".qm-pin-eye-btn"), function (btn) {
    var target = document.getElementById(btn.getAttribute("data-target"));
    btn.addEventListener("click", function () {
      var showing = target.type === "text";
      target.type = showing ? "password" : "text";
      btn.classList.toggle("is-on", !showing);
      btn.setAttribute("aria-pressed", showing ? "false" : "true");
      btn.setAttribute("aria-label", showing ? "Show PIN" : "Hide PIN");
    });
  });

  var PIN_RE = /^(?=.*[A-Za-z0-9])[A-Za-z0-9!@#$%^&*()_+\-=\[\]{}|;:'",.<>/?]{5}$/;

  function validatePassword(password) {
    if (!PIN_RE.test(password)) {
      return {
        valid: false,
        message: t("reg_err_pin", "Use exactly 5 characters: letters, numbers or a mix (not only symbols)"),
      };
    }
    return { valid: true, message: "PIN is valid" };
  }

  // ---- About you: checks ----
  var firstNameEl = document.getElementById("field-first-name");
  var lastNameEl = document.getElementById("field-last-name");
  var tobDisplayEl = document.getElementById("field-tob-display");
  function nameProblem(el) {
    return el.value.trim().length < 2 ? t("reg_err_name", "Enter at least 2 letters") : null;
  }
  function dobProblem() {
    if (!dobDaySelect.value || !dobMonthSelect.value || !dobYearSelect.value) return t("reg_err_dob", "Choose your day, month and year of birth");
    if (dobHidden.value > todayISO) return t("reg_err_dob_future", "Date of birth can't be in the future");
    return null;
  }
  function tobProblem() {
    return (!document.getElementById("field-tob-unknown").checked && !document.getElementById("field-tob").value)
      ? t("reg_err_tob", "Pick your birth time, or tick “I don't know my exact birth time”") : null;
  }
  // Checked when a field is left, but only once it has something in it, so tabbing past an empty
  // field doesn't flash an error before Continue is pressed.
  [firstNameEl, lastNameEl].forEach(function (el) {
    el.addEventListener("blur", function () { if (el.value.trim()) { var m = nameProblem(el); if (m) setFieldError(el, m); else clearFieldError(el); } });
    el.addEventListener("input", function () { if (fieldWrap(el).classList.contains("is-invalid") && !nameProblem(el)) clearFieldError(el); });
  });
  [dobDaySelect, dobMonthSelect, dobYearSelect].forEach(function (el) {
    el.addEventListener("change", function () { if (!dobProblem()) clearFieldError(dobHidden); });
  });
  document.getElementById("field-tob").addEventListener("change", function () { clearFieldError(tobDisplayEl); });
  tobDisplayEl.addEventListener("change", function () { clearFieldError(tobDisplayEl); });

  privateForm.addEventListener("submit", function (e) {
    e.preventDefault();
    var ok = runChecks([
      [firstNameEl, nameProblem(firstNameEl)],
      [lastNameEl, nameProblem(lastNameEl)],
      [genderInput, genderInput.value ? null : t("reg_err_gender", "Choose a gender")],
      [dobHidden, dobProblem()],
      [tobDisplayEl, tobProblem()],
    ], privateFormError);
    if (!ok) return;

    state.form = Object.assign(state.form || {}, {
      name: firstNameEl.value.trim() + " " + lastNameEl.value.trim(),
      middle_name: document.getElementById("field-middle-name").value.trim(),
      gender: genderInput.value,
      dob: dobHidden.value,
      tob: document.getElementById("field-tob").value,
      tobUnknown: document.getElementById("field-tob-unknown").checked,
      religion: document.getElementById("field-religion").value,
    });
    state.zodiacPreview = null;
    fetch("/api/zodiac/preview?dob=" + encodeURIComponent(state.form.dob))
      .then(function (r) { return r.json(); })
      .then(function (data) { state.zodiacPreview = data; })
      .catch(function (err) { console.error("Failed to load zodiac preview", err); });
    goToStep("global");
  });

  // ---- Sign-in: PIN, contact, referral (moved out of the old Step 1, 2026-12-02) ----
  var pinEl = document.getElementById("field-password");
  var pinConfirmEl = document.getElementById("field-password-confirm");
  var emailEl = document.getElementById("field-email");
  var pinMatchNote = document.getElementById("pin-match-note");
  function updatePinMatch() {
    var match = pinEl.value.length === 5 && pinEl.value === pinConfirmEl.value && validatePassword(pinEl.value).valid;
    pinMatchNote.hidden = !match;
    if (match) clearFieldError(pinConfirmEl);
  }
  pinEl.addEventListener("input", updatePinMatch);
  pinConfirmEl.addEventListener("input", updatePinMatch);
  pinEl.addEventListener("blur", function () {
    if (!pinEl.value) return;
    var c = validatePassword(pinEl.value);
    if (c.valid) clearFieldError(pinEl); else setFieldError(pinEl, c.message);
  });
  function emailProblem() {
    var v = emailEl.value.trim();
    return (v && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(v)) ? t("reg_err_email", "That doesn't look like an email address") : null;
  }
  emailEl.addEventListener("blur", function () { var m = emailProblem(); if (m) setFieldError(emailEl, m); else clearFieldError(emailEl); });

  signinForm.addEventListener("submit", function (e) {
    e.preventDefault();
    var pinCheck = validatePassword(pinEl.value);
    var ok = runChecks([
      [pinEl, pinCheck.valid ? null : pinCheck.message],
      [pinConfirmEl, (pinCheck.valid && pinConfirmEl.value !== pinEl.value) ? t("reg_err_pin_match", "The two PINs don't match") : null],
      [emailEl, emailProblem()],
    ], signinFormError);
    if (!ok) return;
    state.form = Object.assign(state.form || {}, {
      email: emailEl.value.trim(),
      phone: document.getElementById("field-phone").value.trim(),
      pin: pinEl.value,
      referredByPublicId: document.getElementById("field-referred-by").value.trim(),
    });
    goToStep("review");
  });
  document.getElementById("signin-back-btn").addEventListener("click", function () {
    goToStep(needsPublicStep() ? "public" : "global");
  });

  // ==================== Step 2: Global Account ====================
  var globalTarget = "birth";
  var targetBirthBtn = document.getElementById("target-birth-btn");
  var targetPresentBtn = document.getElementById("target-present-btn");
  function setGlobalTarget(target) {
    if (target === "present" && targetPresentBtn.disabled) return;
    globalTarget = target;
    targetBirthBtn.classList.toggle("is-active", target === "birth");
    targetPresentBtn.classList.toggle("is-active", target === "present");
    syncGlobalMapToTarget();
  }
  targetBirthBtn.addEventListener("click", function () { setGlobalTarget("birth"); });
  targetPresentBtn.addEventListener("click", function () { setGlobalTarget("present"); });

  var countryChipsEl = document.getElementById("global-country-chips");

  // Flat Leaflet map of the 10 Sub-continent countries (Item 14c) --
  // replaces the old 3D globe on this screen. Clicking a country on the
  // map behaves exactly like clicking its chip below the map.
  var globalMap = QMSubcontinentMap.create(document.getElementById("global-subcontinent-map"), {
    onCountrySelect: function (qmCountryId) {
      var entry = findWorldEntry(qmCountryId);
      if (entry) applyLocationSelection(globalTarget, entry);
    },
  });

  function breadcrumbFor(loc) {
    if (!loc) return QMSubcontinent.NAME;
    if (QMSubcontinent.isMember(loc.country.code)) return QMSubcontinent.NAME + " › " + loc.country.name;
    return loc.continent.name + " › " + loc.country.name;
  }

  function updateCountryChips() {
    var loc = globalTarget === "birth" ? state.birthLocation : state.presentLocation;
    Array.prototype.forEach.call(countryChipsEl.querySelectorAll("button"), function (btn) {
      btn.classList.toggle("is-active", !!loc && btn.getAttribute("data-country-id") === loc.country.id);
    });
  }

  function buildCountryChips() {
    countryChipsEl.innerHTML = "";
    QMSubcontinent.CODES.forEach(function (code) {
      var entry = findWorldEntryByCode(code);
      if (!entry) return;
      var btn = document.createElement("button");
      btn.type = "button";
      btn.className = "qm-subcontinent-chip";
      btn.setAttribute("data-country-id", entry.country.id);
      btn.textContent = entry.country.name;
      btn.addEventListener("click", function () { applyLocationSelection(globalTarget, entry); });
      countryChipsEl.appendChild(btn);
    });
  }

  function syncGlobalMapToTarget() {
    var loc = globalTarget === "birth" ? state.birthLocation : state.presentLocation;
    globalMap.select(loc ? loc.country.id : null);
    updateCountryChips();
  }

  var birthContinentSelect = document.getElementById("birth-continent-select");
  var birthCountrySelect = document.getElementById("birth-country-select");
  var presentContinentSelect = document.getElementById("present-continent-select");
  var presentCountrySelect = document.getElementById("present-country-select");
  QMSearchableSelect.enhance(birthContinentSelect, { placeholder: "Select a continent…" });
  QMSearchableSelect.enhance(birthCountrySelect, { placeholder: "Select a country…" });
  QMSearchableSelect.enhance(presentContinentSelect, { placeholder: "Select a continent…" });
  QMSearchableSelect.enhance(presentCountrySelect, { placeholder: "Select a country…" });

  // Birth Location: anywhere on Earth (people are born everywhere), Asia
  // pre-selected. Present Location: Asia only, and only the 10 Sub-continent
  // countries -- Qumanity's Public timeline lives there.
  function populateContinentDropdown(select, onlyCode) {
    select.innerHTML = onlyCode ? "" : '<option value="">Select a continent…</option>';
    worldData.continents.filter(function (c) { return !onlyCode || c.code === onlyCode; }).forEach(function (c) {
      var opt = document.createElement("option");
      opt.value = c.code; opt.textContent = c.name;
      select.appendChild(opt);
    });
    if (onlyCode) { select.value = onlyCode; select.disabled = true; }
    QMSearchableSelect.refresh(select);
  }
  function countriesFor(continent, target) {
    // Present Location (2026-11-08): used to be filtered down to only the 10 Sub-continent
    // countries here -- now it lists every country in the picked continent, same as Birth
    // Location, with the 10 Sub-continent countries still sorted to the top as a convenience
    // (most registrants are still from one of them). Which pathway a selection actually leads
    // to (Public Account vs. Global Account) is decided by updatePublicAccountEligibility()
    // below, not by what this dropdown offers.
    var list = continent.countries.slice();
    var codes = QMSubcontinent.CODES;
    list.sort(function (a, b) {
      var ia = codes.indexOf(a.code), ib = codes.indexOf(b.code);
      if (ia !== -1 || ib !== -1) return (ia === -1 ? 99 : ia) - (ib === -1 ? 99 : ib);
      return a.name.localeCompare(b.name);
    });
    return list;
  }
  function populateCountryDropdown(select, continent, target) {
    select.innerHTML = '<option value="">Select a country…</option>';
    if (!continent) { select.disabled = true; QMSearchableSelect.refresh(select); return; }
    countriesFor(continent, target).forEach(function (co) {
      var opt = document.createElement("option");
      opt.value = co.id; opt.textContent = co.name;
      select.appendChild(opt);
    });
    select.disabled = false;
    QMSearchableSelect.refresh(select);
  }

  var presentGlobalAccountNote = document.getElementById("present-global-account-note");

  function applyLocationSelection(target, entry) {
    // 2026-11-08: a Present Location outside the 10 Sub-continent countries is no longer
    // rejected -- it's the Global Account pathway (see account_access_type() in app.py). The
    // quick-pick map/chips below only ever offer the 10 Sub-continent countries (so clicking
    // one of those always keeps a user on the Public Account pathway); a country picked from
    // the full dropdown can be either, decided below by whether it's a Sub-continent member.
    var loc = { continent: entry.continent, country: entry.country };
    if (target === "birth") {
      state.birthLocation = loc;
      document.getElementById("selected-birth-location").textContent = entry.continent.name + " → " + entry.country.name;
      birthContinentSelect.value = entry.continent.code;
      populateCountryDropdown(birthCountrySelect, entry.continent, "birth");
      birthCountrySelect.value = entry.country.id;
    } else {
      state.presentLocation = loc;
      document.getElementById("selected-present-location").textContent = entry.continent.name + " → " + entry.country.name;
      presentContinentSelect.value = entry.continent.code;
      populateCountryDropdown(presentCountrySelect, entry.continent, "present");
      presentCountrySelect.value = entry.country.id;
      presentCountryHint.hidden = true;
      if (presentGlobalAccountNote) presentGlobalAccountNote.hidden = QMSubcontinent.isMember(entry.country.code);
    }
    QMSearchableSelect.refreshAll();
    updatePublicAccountEligibility();

    if (target === globalTarget) syncGlobalMapToTarget();
    if (target === "birth") updateConfirmBirthCountryButtonState();
  }

  birthContinentSelect.addEventListener("change", function () {
    setGlobalTarget("birth");
    var code = birthContinentSelect.value;
    if (!code) {
      birthCountrySelect.disabled = true;
      birthCountrySelect.innerHTML = '<option value="">Select a country…</option>';
      QMSearchableSelect.refresh(birthCountrySelect);
      return;
    }
    populateCountryDropdown(birthCountrySelect, findContinentByCode(code), "birth");
  });
  birthCountrySelect.addEventListener("change", function () {
    setGlobalTarget("birth");
    var entry = findWorldEntry(birthCountrySelect.value);
    if (entry) applyLocationSelection("birth", entry);
  });
  presentContinentSelect.addEventListener("change", function () {
    if (presentContinentSelect.disabled) return;
    setGlobalTarget("present");
    var code = presentContinentSelect.value;
    if (!code) {
      presentCountrySelect.disabled = true;
      presentCountrySelect.innerHTML = '<option value="">Select a country…</option>';
      QMSearchableSelect.refresh(presentCountrySelect);
      return;
    }
    populateCountryDropdown(presentCountrySelect, findContinentByCode(code), "present");
  });
  presentCountrySelect.addEventListener("change", function () {
    if (presentCountrySelect.disabled) return;
    setGlobalTarget("present");
    var entry = findWorldEntry(presentCountrySelect.value);
    if (entry) applyLocationSelection("present", entry);
  });

  // Present Location may be any country on Earth (2026-11-08) -- one of the 10 Sub-continent
  // countries leads to the Public Account step; any other leads straight to Review as a Global
  // Account (see updatePublicAccountEligibility()/goToStep() below). A single "Next ->" button always
  // sits bottom-right next to "<- Back" (Item: button rename/reposition, 2026-10-11) --
  // previously a separate long-labelled CTA replaced "Next" entirely when eligible, which
  // broke the consistent Back-left/Next-right pairing used on every other step.
  function updatePublicAccountEligibility() {
    return !!(state.presentLocation && QMSubcontinent.isMember(state.presentLocation.country.code));
  }
  // 2026-12-02 hotfix: a birth in the Sub-continent needs its State (account_core.
  // validate_birth_location), even when the present location is outside it (a Global Account),
  // so Step 3 runs whenever EITHER place is in the Sub-continent.
  function birthInSubcontinent() {
    return !!(state.birthLocation && QMSubcontinent.isMember(state.birthLocation.country.code));
  }
  function needsPublicStep() {
    return updatePublicAccountEligibility() || birthInSubcontinent();
  }

  // Birth Location (Item 14d) must be confirmed before Present Location
  // unlocks -- same lock-confirm flow as Public Account (Item 15a), adapted
  // to this screen's two-always-visible-rows layout instead of tab panels.
  var birthCountryConfirmed = false;
  var confirmBirthCountryBtn = document.getElementById("confirm-birth-country-btn");
  var birthCountryConfirmedNote = document.getElementById("birth-country-confirmed-note");
  var editBirthCountryLink = document.getElementById("edit-birth-country-link");
  var presentCountryHint = document.getElementById("present-country-hint");

  function updateConfirmBirthCountryButtonState() {
    confirmBirthCountryBtn.disabled = !state.birthLocation;
  }
  function setPresentCountryLocked(locked) {
    presentCountrySelect.disabled = locked;
    // Present Location's continent select (2026-11-08: no longer permanently Asia-only) locks
    // and unlocks together with the country select -- same gate, same reason.
    presentContinentSelect.disabled = locked;
    // Setting .disabled directly on the native <select> fires no event, so the
    // QMSearchableSelect wrapper around it (the actual clickable control the user sees)
    // never learns its disabled state changed and stays stuck un-clickable even after
    // this unlocks -- explicitly refresh it to sync (Item 9 registration P0, 2026-10-11).
    QMSearchableSelect.refresh(presentCountrySelect);
    QMSearchableSelect.refresh(presentContinentSelect);
    targetPresentBtn.disabled = locked;
    targetPresentBtn.classList.toggle("is-locked", locked);
  }
  confirmBirthCountryBtn.addEventListener("click", function () {
    if (!state.birthLocation) return;
    birthCountryConfirmed = true;
    birthContinentSelect.disabled = true;
    birthCountrySelect.disabled = true;
    confirmBirthCountryBtn.hidden = true;
    birthCountryConfirmedNote.hidden = false;
    editBirthCountryLink.hidden = false;
    setPresentCountryLocked(false);
    presentCountryHint.hidden = !!state.presentLocation;
    setGlobalTarget("present");
  });
  editBirthCountryLink.addEventListener("click", function () {
    birthCountryConfirmed = false;
    birthContinentSelect.disabled = false;
    birthCountrySelect.disabled = !state.birthLocation && !birthContinentSelect.value;
    confirmBirthCountryBtn.hidden = false;
    birthCountryConfirmedNote.hidden = true;
    editBirthCountryLink.hidden = true;
    presentCountryHint.hidden = true;
    setPresentCountryLocked(true);
    setGlobalTarget("birth");
  });
  setPresentCountryLocked(true);

  function enterGlobalStep() {
    globalMap.resize();
  }

  function requireBothLocations() {
    var errorEl = document.getElementById("global-form-error");
    errorEl.hidden = true;
    if (!state.birthLocation || !state.presentLocation) {
      errorEl.textContent = "Please select both Birth Location and Present Location.";
      errorEl.hidden = false;
      return false;
    }
    return true;
  }

  document.getElementById("global-back-btn").addEventListener("click", function () { goToStep("private"); });
  document.getElementById("global-next-btn").addEventListener("click", function () {
    if (!requireBothLocations()) return;
    goToStep(needsPublicStep() ? "public" : "signin");
  });

  // ==================== Step 3: Public Account (conditional) ====================
  var activePublicTab = "birth";
  var publicBirthApplicable = false;
  var publicPresentApplicable = false;
  var indiaMap = null;
  var publicTabBirthBtn = document.getElementById("public-tab-birth");
  var publicTabPresentBtn = document.getElementById("public-tab-present");
  var publicPanelBirth = document.getElementById("public-panel-birth");
  var publicPanelPresent = document.getElementById("public-panel-present");

  var publicCountryIds = { birth: null, present: null };
  var subGlobe = null;

  function locOfTarget(target) { return target === "birth" ? state.birthLocation : state.presentLocation; }
  function isIndiaTarget(target) {
    var loc = locOfTarget(target);
    return !!(loc && loc.country.code === "IND");
  }
  function indiaMapActiveFor(target) {
    return !!indiaMap && activePublicTab === target && isIndiaTarget(target);
  }

  // India keeps its clickable state map (state selection needs the state
  // borders); the other 8 countries show the Sub-continent as one region.
  // One map per tab, re-synced whenever the active tab changes.
  function syncPublicMapToActiveTab() {
    var india = isIndiaTarget(activePublicTab);
    document.getElementById("public-india-map-wrap").hidden = !india;
    document.getElementById("public-subcontinent-stage").hidden = india;
    if (india) {
      ensureIndiaMapPublic();
      indiaMap.resize();
      var bucket = activePublicTab === "birth" ? state.birthPublic : state.presentPublic;
      if (bucket.state) {
        indiaMap.zoomToState(bucket.state.id);
        if (bucket.district) indiaMap.highlightDistrictByName(bucket.district.name);
      } else if (bucket.zone) {
        indiaMap.setZoneFilter(bucket.zone.id);
      } else {
        indiaMap.reset();
      }
    } else {
      ensureSubGlobe();
      subGlobe.resize();
      var loc = locOfTarget(activePublicTab);
      document.getElementById("public-subcontinent-breadcrumb").textContent = breadcrumbFor(loc);
    }
  }

  function ensureSubGlobe() {
    if (subGlobe) return;
    subGlobe = QMEarthGlobe.create(document.getElementById("public-subcontinent-canvas"),
      QMSubcontinent.globeOptions({ onCountryPick: function () {} }));
    QMSubcontinent.loadData().then(function (data) { QMSubcontinent.apply(subGlobe, data); });
  }

  function setActivePublicTab(tab) {
    activePublicTab = tab;
    publicTabBirthBtn.classList.toggle("is-active", tab === "birth");
    publicTabPresentBtn.classList.toggle("is-active", tab === "present");
    publicPanelBirth.hidden = tab !== "birth";
    publicPanelPresent.hidden = tab !== "present";
    syncPublicMapToActiveTab();
  }
  publicTabBirthBtn.addEventListener("click", function () { setActivePublicTab("birth"); });
  publicTabPresentBtn.addEventListener("click", function () {
    if (publicTabPresentBtn.disabled) return;
    setActivePublicTab("present");
  });

  // Birth Location must be filled down to State and explicitly confirmed before
  // Present Location unlocks. 2026-12-02 hotfix: State is as deep as a birth place goes now
  // (account_core.validate_birth_location rejects District/Tehsil/Village since 2026-11-19);
  // those three birth rows stay hidden (applyTierLabels). If birth isn't applicable at all (location outside the
  // Sub-continent), Present is unlocked from the start (see
  // publicBirthApplicable below).
  var birthLocationConfirmed = false;
  var confirmBirthBtn = document.getElementById("confirm-birth-location-btn");
  var birthConfirmedNote = document.getElementById("birth-location-confirmed-note");
  var editBirthLocationLink = document.getElementById("edit-birth-location-link");
  var birthDropdownEls = ["birth-zone-select", "birth-state-select", "birth-district-select", "birth-tehsil-select", "birth-village-select"]
    .map(function (id) { return document.getElementById(id); });

  function updateConfirmBirthButtonState() {
    confirmBirthBtn.disabled = !state.birthPublic.state;
  }
  function setPresentTabLocked(locked) {
    publicTabPresentBtn.disabled = locked;
    publicTabPresentBtn.classList.toggle("is-locked", locked);
  }
  confirmBirthBtn.addEventListener("click", function () {
    if (!state.birthPublic.state) return;
    birthLocationConfirmed = true;
    birthDropdownEls.forEach(function (el) { el.disabled = true; });
    confirmBirthBtn.hidden = true;
    birthConfirmedNote.hidden = false;
    setPresentTabLocked(false);
    if (publicPresentApplicable) setActivePublicTab("present");
    updatePublicNextButtonState();
  });
  editBirthLocationLink.addEventListener("click", function () {
    birthLocationConfirmed = false;
    birthDropdownEls.forEach(function (el) {
      // Re-enable only up to the point the cascade actually supports -- a
      // disabled select whose parent was never filled should stay disabled.
      el.disabled = false;
    });
    document.getElementById("birth-state-select").disabled = !state.birthPublic.zone;
    document.getElementById("birth-district-select").disabled = !state.birthPublic.state;
    document.getElementById("birth-tehsil-select").disabled = !state.birthPublic.district;
    document.getElementById("birth-village-select").disabled = !state.birthPublic.tehsil;
    confirmBirthBtn.hidden = false;
    birthConfirmedNote.hidden = true;
    setPresentTabLocked(true);
    setActivePublicTab("birth");
    updatePublicNextButtonState();
  });

  function ensureIndiaMapPublic() {
    if (indiaMap) return;
    indiaMap = QMIndiaMap.create(document.getElementById("public-india-map"), {
      onStateConfirm: function (stateProps) { applyPublicStateSelection(activePublicTab, stateProps); },
    });
  }

  // Placeholder text for a public-step select, in the country's own tier name.
  function ph(select, level) {
    var target = select.id.split("-")[0];
    var labels = countryLabels[publicCountryIds[target]] || {};
    return "Select a " + (labels[level] || level).toLowerCase() + "…";
  }

  // Progressive disclosure: the placeholder shown while a level is still locked names the
  // SPECIFIC parent it's waiting on -- "Select a state first" -- using the same per-country tier
  // label map as ph(), rather than letting every not-yet-reachable level look like an identical
  // empty dropdown. Paired with register.css's .qm-ss.is-disabled collapse styling.
  function blockedPh(select, parentLevel) {
    var target = select.id.split("-")[0];
    var labels = countryLabels[publicCountryIds[target]] || {};
    return "Select a " + (labels[parentLevel] || parentLevel).toLowerCase() + " first";
  }

  // Zone/State/District/Tehsil/Village for India; each other country uses its
  // own tier names (Province / District / Local Level / Ward ...) and hides
  // tiers it doesn't have (the single zone, Afghanistan's tehsil).
  function applyTierLabels(target, countryId) {
    var labels = countryLabels[countryId] || {};
    ["zone", "state", "district", "tehsil", "village"].forEach(function (level) {
      var select = document.getElementById(target + "-" + level + "-select");
      var row = select.closest("label");
      var text = labels[level];
      row.hidden = !text || (target === "birth" && ["district", "tehsil", "village"].indexOf(level) !== -1);
      var span = row.querySelector(":scope > span");
      if (span && text) span.textContent = text;
    });
  }

  function zonesForCountry(countryId) {
    return indiaStates.zones.filter(function (z) { return z.country_id === countryId; });
  }
  function populateZoneDropdown(select, countryId) {
    select.innerHTML = '<option value="">' + ph(select, "zone") + '</option>';
    zonesForCountry(countryId).forEach(function (z) {
      var opt = document.createElement("option");
      opt.value = z.id; opt.textContent = z.name;
      select.appendChild(opt);
    });
    QMSearchableSelect.refresh(select);
  }
  function populateStateDropdown(select, zone) {
    if (!zone) {
      select.innerHTML = '<option value="">' + blockedPh(select, "zone") + '</option>';
      select.disabled = true; QMSearchableSelect.refresh(select); return;
    }
    select.innerHTML = '<option value="">' + ph(select, "state") + '</option>';
    zone.states.slice().sort(function (a, b) { return a.name.localeCompare(b.name); }).forEach(function (s) {
      var opt = document.createElement("option");
      opt.value = s.id; opt.textContent = s.name;
      select.appendChild(opt);
    });
    select.disabled = false;
    QMSearchableSelect.refresh(select);
  }
  function populateDistrictDropdown(select, stateEntry) {
    var stateData = stateEntry && indiaDistricts.states[stateEntry.id];
    if (!stateData) {
      select.innerHTML = '<option value="">' + blockedPh(select, "state") + '</option>';
      select.disabled = true; QMSearchableSelect.refresh(select); return;
    }
    select.innerHTML = '<option value="">' + ph(select, "district") + '</option>';
    stateData.districts.forEach(function (d) {
      var opt = document.createElement("option");
      opt.value = d.id; opt.textContent = d.name;
      select.appendChild(opt);
    });
    select.disabled = false;
    QMSearchableSelect.refresh(select);
  }
  function populateTehsilDropdown(select, district) {
    if (!district) {
      select.innerHTML = '<option value="">' + blockedPh(select, "district") + '</option>';
      select.disabled = true; QMSearchableSelect.refresh(select); return;
    }
    if (!district.tehsils.length) {
      select.innerHTML = '<option value="">No tehsils in this district</option>';
      select.disabled = true;
      QMSearchableSelect.refresh(select);
      return;
    }
    select.innerHTML = '<option value="">' + ph(select, "tehsil") + '</option>';
    district.tehsils.forEach(function (t) {
      var opt = document.createElement("option");
      opt.value = t.id; opt.textContent = t.name;
      select.appendChild(opt);
    });
    select.disabled = false;
    QMSearchableSelect.refresh(select);
  }

  // "Maldives → Maldives → Haa Dhaalu Atoll" reads better as "Maldives → Haa Dhaalu Atoll".
  function dedupe(parts) {
    return parts.filter(function (p, i) { return i === 0 || p !== parts[i - 1]; });
  }

  function updatePublicNextButtonState() {
    document.getElementById("public-next-btn").disabled =
      (publicPresentApplicable && !state.presentPublic.state) || (publicBirthApplicable && !birthLocationConfirmed);
  }
  function recordPublicSelection(target, partial) {
    var bucket = target === "birth" ? state.birthPublic : state.presentPublic;
    Object.assign(bucket, partial);
    updatePublicSummary(target);
    if (target === "present") updatePublicNextButtonState();
  }
  function updatePublicSummary(target) {
    var bucket = target === "birth" ? state.birthPublic : state.presentPublic;
    var el = document.getElementById(target === "birth" ? "selected-birth-zone-state" : "selected-present-zone-state");
    if (!bucket.zone) { el.textContent = "—"; return; }
    var parts = [bucket.zone.name];
    if (bucket.state) parts.push(bucket.state.name);
    if (bucket.district) parts.push(bucket.district.name);
    if (bucket.tehsil) parts.push(bucket.tehsil.name);
    if (bucket.village) parts.push(bucket.village.name);
    el.textContent = dedupe(parts).join(" → ");
  }

  function populateVillageDropdown(select, tehsilId) {
    if (!tehsilId) {
      select.innerHTML = '<option value="">' + blockedPh(select, "tehsil") + '</option>';
      select.disabled = true;
      QMSearchableSelect.refresh(select);
      return;
    }
    select.innerHTML = '<option value="">' + ph(select, "village") + '</option>';
    select.disabled = true;
    QMSearchableSelect.refresh(select);
    fetch("/api/india-villages/" + encodeURIComponent(tehsilId))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        (data.villages || []).forEach(function (v) {
          var opt = document.createElement("option");
          opt.value = v.id; opt.textContent = v.name;
          select.appendChild(opt);
        });
        select.disabled = false;
        QMSearchableSelect.refresh(select);
      })
      .catch(function (err) { console.error("Failed to load villages", err); });
  }

  function applyPublicStateSelection(target, stateProps) {
    var prefix = target === "birth" ? "birth" : "present";
    var zoneSelect = document.getElementById(prefix + "-zone-select");
    var stateSelect = document.getElementById(prefix + "-state-select");
    var districtSelect = document.getElementById(prefix + "-district-select");
    var tehsilSelect = document.getElementById(prefix + "-tehsil-select");
    var villageSelect = document.getElementById(prefix + "-village-select");

    var zone = { id: stateProps.qm_zone_id, name: stateProps.qm_zone_name };
    var st = { id: stateProps.qm_state_id, name: stateProps.name };

    zoneSelect.value = zone.id;
    populateStateDropdown(stateSelect, findZoneById(zone.id));
    stateSelect.value = st.id;
    populateDistrictDropdown(districtSelect, st);
    populateTehsilDropdown(tehsilSelect, null);
    populateVillageDropdown(villageSelect, null);

    recordPublicSelection(target, { zone: zone, state: st, district: null, tehsil: null, village: null });
    QMSearchableSelect.refreshAll();
    if (indiaMapActiveFor(target)) indiaMap.zoomToState(st.id);
    if (target === "birth") updateConfirmBirthButtonState();
  }

  function wirePublicDropdowns(target) {
    var prefix = target === "birth" ? "birth" : "present";
    var zoneSelect = document.getElementById(prefix + "-zone-select");
    var stateSelect = document.getElementById(prefix + "-state-select");
    var districtSelect = document.getElementById(prefix + "-district-select");
    var tehsilSelect = document.getElementById(prefix + "-tehsil-select");
    var villageSelect = document.getElementById(prefix + "-village-select");

    zoneSelect.addEventListener("change", function () {
      var zone = findZoneById(zoneSelect.value);
      populateStateDropdown(stateSelect, zone);
      populateDistrictDropdown(districtSelect, null);
      populateTehsilDropdown(tehsilSelect, null);
      populateVillageDropdown(villageSelect, null);
      recordPublicSelection(target, { zone: zone, state: null, district: null, tehsil: null, village: null });
      if (indiaMapActiveFor(target)) indiaMap.setZoneFilter(zone ? zone.id : null);
    });
    stateSelect.addEventListener("change", function () {
      var st = findStateById(stateSelect.value);
      populateDistrictDropdown(districtSelect, st);
      populateTehsilDropdown(tehsilSelect, null);
      populateVillageDropdown(villageSelect, null);
      recordPublicSelection(target, { state: st, district: null, tehsil: null, village: null });
      if (st && indiaMapActiveFor(target)) indiaMap.zoomToState(st.id);
      if (target === "birth") updateConfirmBirthButtonState();
    });
    districtSelect.addEventListener("change", function () {
      var st = findStateById(stateSelect.value);
      var district = st && findDistrictInState(st.id, districtSelect.value);
      populateTehsilDropdown(tehsilSelect, district);
      populateVillageDropdown(villageSelect, district && district.direct_villages ? district.id : null);
      recordPublicSelection(target, { district: district, tehsil: null, village: null });
      if (district && indiaMapActiveFor(target)) indiaMap.highlightDistrictByName(district.name);
      if (target === "birth") updateConfirmBirthButtonState();
      // Crowdsourced Location System MVP: the Tehsil fallback only ever appears once a verified
      // District is selected (never before -- there would be nothing to scope the search to).
      if (target === "present" && window.QMProvisionalLocations) window.QMProvisionalLocations.onDistrictChanged(st, district);
    });
    tehsilSelect.addEventListener("change", function () {
      var st = findStateById(stateSelect.value);
      var district = st && findDistrictInState(st.id, districtSelect.value);
      var tehsil = district && district.tehsils.filter(function (t) { return t.id === tehsilSelect.value; })[0];
      var villageParent = tehsil ? tehsil.id : (district && district.direct_villages ? district.id : null);
      populateVillageDropdown(villageSelect, villageParent);
      recordPublicSelection(target, { tehsil: tehsil || null, village: null });
      if (target === "birth") updateConfirmBirthButtonState();
      if (target === "present" && window.QMProvisionalLocations) window.QMProvisionalLocations.onTehsilChanged(st, district, tehsil);
    });
    villageSelect.addEventListener("change", function () {
      var village = villageSelect.value ? { id: villageSelect.value, name: villageSelect.options[villageSelect.selectedIndex].textContent } : null;
      recordPublicSelection(target, { village: village });
      if (target === "birth") updateConfirmBirthButtonState();
    });
  }
  wirePublicDropdowns("birth");
  wirePublicDropdowns("present");

  // ---- Crowdsourced Location System MVP (2026-11): "Can't find my Tehsil?"/"Can't find my
  // Village?" fallback, present-location only, per Section 3.2's explicit restriction. Backend
  // independently enforces QM_ALLOW_PROVISIONAL_LOCATIONS and the Village/Tehsil-only rule either
  // way -- this flag only controls whether the BUTTON is shown, never the actual authorization. ----
  window.QMProvisionalLocations = (function () {
    var allowed = document.body.dataset.allowProvisionalLocations === "true";
    var tehsilBtn = document.getElementById("present-tehsil-fallback-btn");
    var tehsilPanel = document.getElementById("present-tehsil-fallback-panel");
    var villageBtn = document.getElementById("present-village-fallback-btn");
    var villagePanel = document.getElementById("present-village-fallback-panel");
    if (!tehsilBtn || !villageBtn) return null;
    var currentState = null, currentDistrict = null, currentTehsil = null;

    function onDistrictChanged(st, district) {
      currentState = st; currentDistrict = district; currentTehsil = null;
      tehsilBtn.hidden = !(allowed && st && district);
      tehsilPanel.hidden = true; tehsilPanel.innerHTML = "";
      villageBtn.hidden = true; villagePanel.hidden = true; villagePanel.innerHTML = "";
    }
    function onTehsilChanged(st, district, tehsil) {
      currentTehsil = tehsil ? { id: tehsil.id, name: tehsil.name } : null;
      villageBtn.hidden = !(allowed && st && district && tehsil);
      villagePanel.hidden = true; villagePanel.innerHTML = "";
    }

    function confirmAndClose(panel, level, name, isNew) {
      panel.innerHTML = "";
      panel.hidden = false;
      var msg = document.createElement("p");
      msg.className = "qm-provisional-confirm-msg";
      msg.textContent = isNew
        ? "Your " + level + " “" + name + "” has been submitted as a provisional Qumanity location. It is not yet an active geographical location."
        : "Selected: " + name;
      panel.appendChild(msg);
    }

    function renderSearchPanel(panel, level, onPick, onCreate) {
      panel.innerHTML = ""; panel.hidden = false;
      var input = document.createElement("input");
      input.type = "text"; input.placeholder = "Type the " + level + " name…";
      panel.appendChild(input);
      var resultsEl = document.createElement("ul");
      resultsEl.className = "qm-provisional-match-list";
      panel.appendChild(resultsEl);
      var note = document.createElement("p");
      note.className = "qm-provisional-note";
      note.textContent = "Type a name to search within " + (currentState ? currentState.name : "this State") + ". If nothing matches, submit it as new below.";
      panel.appendChild(note);
      var createBtn = document.createElement("button");
      createBtn.type = "button"; createBtn.className = "qm-btn qm-btn-primary";
      createBtn.textContent = "None of these match — submit as a new provisional " + level;
      createBtn.disabled = true;
      panel.appendChild(createBtn);

      var searchTimer = null;
      input.addEventListener("input", function () {
        clearTimeout(searchTimer);
        createBtn.disabled = !input.value.trim();
        searchTimer = setTimeout(function () {
          resultsEl.innerHTML = "";
          if (!input.value.trim()) return;
          fetch("/api/locations/search?level=" + level + "&state_id=" + encodeURIComponent(currentState.id) + "&q=" + encodeURIComponent(input.value.trim()))
            .then(function (r) { return r.json(); })
            .then(function (data) {
              resultsEl.innerHTML = "";
              (data.results || []).forEach(function (res) {
                var li = document.createElement("li");
                var strong = document.createElement("strong");
                strong.textContent = res.name + (res.kind === "provisional" ? " (provisional)" : "");
                var span = document.createElement("span");
                span.className = "qm-match-hierarchy";
                var hierarchy = [res.district_name];
                if (res.tehsil_name) hierarchy.push(res.tehsil_name);
                span.textContent = hierarchy.join(" → ");
                li.appendChild(strong); li.appendChild(span);
                li.addEventListener("click", function () { onPick(res); });
                resultsEl.appendChild(li);
              });
            })
            .catch(function () {});
        }, 300);
      });
      createBtn.addEventListener("click", function () { onCreate(input.value.trim()); });
    }

    tehsilBtn.addEventListener("click", function () {
      tehsilBtn.hidden = true;
      renderSearchPanel(tehsilPanel, "tehsil", function (match) {
        recordPublicSelection("present", { tehsil: { id: match.id, name: match.name }, village: null });
        currentTehsil = { id: match.id, name: match.name };
        confirmAndClose(tehsilPanel, "tehsil", match.name, false);
        villageBtn.hidden = !allowed;
      }, function (name) {
        if (!name) return;
        fetch("/api/locations/provisional", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ location_type: "tehsil", name: name, state_id: currentState.id, district_id: currentDistrict.id }),
        })
          .then(function (r) { return r.json().then(function (b) { return { ok: r.ok, body: b }; }); })
          .then(function (result) {
            if (!result.ok) { alert(result.body.error || "Could not submit that Tehsil"); return; }
            recordPublicSelection("present", { tehsil: { id: result.body.id, name: result.body.name }, village: null });
            currentTehsil = { id: result.body.id, name: result.body.name };
            confirmAndClose(tehsilPanel, "tehsil", result.body.name, true);
            villageBtn.hidden = !allowed;
          });
      });
    });

    villageBtn.addEventListener("click", function () {
      villageBtn.hidden = true;
      renderSearchPanel(villagePanel, "village", function (match) {
        recordPublicSelection("present", { village: { id: match.id, name: match.name } });
        confirmAndClose(villagePanel, "village", match.name, false);
      }, function (name) {
        if (!name) return;
        var body = { location_type: "village", name: name, state_id: currentState.id, district_id: currentDistrict.id };
        if (currentTehsil && String(currentTehsil.id).indexOf("PROV-") === 0) body.provisional_tehsil_id = currentTehsil.id;
        else if (currentTehsil) body.verified_tehsil_id = currentTehsil.id;
        fetch("/api/locations/provisional", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        })
          .then(function (r) { return r.json().then(function (b) { return { ok: r.ok, body: b }; }); })
          .then(function (result) {
            if (!result.ok) { alert(result.body.error || "Could not submit that Village"); return; }
            recordPublicSelection("present", { village: { id: result.body.id, name: result.body.name } });
            confirmAndClose(villagePanel, "village", result.body.name, true);
          });
      });
    });

    return { onDistrictChanged: onDistrictChanged, onTehsilChanged: onTehsilChanged };
  })();

  // ---- Phase C: optional, asynchronous, non-blocking GPS consent (three independent
  // checkboxes, ALL default unchecked). Never disables Submit, never waits before registration
  // proceeds -- captureIfConsented() fires in the background the moment "storage" is checked, and
  // submitAfterRegistration() (called only once registration has already succeeded, from the
  // authenticated session) sends whatever was captured by then, or an honest "unavailable" status
  // if nothing was. No Overpass/OSM call is ever made here, even if the external-lookup box is
  // checked -- that phase is explicitly deferred (Part 9). ----
  window.QMGpsConsent = (function () {
    var storageBox = document.getElementById("gps-consent-storage");
    var centroidBox = document.getElementById("gps-consent-centroid");
    var overpassBox = document.getElementById("gps-consent-overpass");
    var statusText = document.getElementById("gps-status-text");
    if (!storageBox) return { submitAfterRegistration: function () {} };
    var capturedPosition = null;
    var captureAttempted = false;
    var deniedReason = null;

    function setStatus(text) { statusText.textContent = text; }

    centroidBox.addEventListener("change", function () {
      if (centroidBox.checked && !storageBox.checked) {
        storageBox.checked = true;
        setStatus("Centroid aggregation needs storage permission too -- both boxes are now checked.");
        maybeCapture();
      }
    });
    storageBox.addEventListener("change", maybeCapture);

    function maybeCapture() {
      if (!storageBox.checked || captureAttempted) return;
      captureAttempted = true;
      if (!navigator.geolocation) {
        deniedReason = "unavailable";
        setStatus("GPS is not supported by this browser — you can continue registration normally.");
        return;
      }
      setStatus("Requesting location permission…");
      var settled = false;
      var timer = setTimeout(function () {
        if (settled) return;
        settled = true; deniedReason = "timeout";
        setStatus("GPS timed out — you can continue registration normally.");
      }, 8000);
      navigator.geolocation.getCurrentPosition(
        function (pos) {
          if (settled) return;
          settled = true; clearTimeout(timer);
          capturedPosition = { lat: pos.coords.latitude, lon: pos.coords.longitude, accuracy: pos.coords.accuracy };
          setStatus("Location captured — thank you for helping build Q-Map.");
        },
        function (err) {
          if (settled) return;
          settled = true; clearTimeout(timer);
          deniedReason = (err.code === err.PERMISSION_DENIED) ? "permission_denied" : "unavailable";
          setStatus(deniedReason === "permission_denied"
            ? "Location permission denied — you can continue registration normally."
            : "Could not get your location — you can continue registration normally.");
        },
        { timeout: 8000, maximumAge: 60000 }
      );
    }

    // Called AFTER registration has already succeeded and the session is authenticated -- never
    // sends a client-supplied user id; the server derives it from the session alone.
    function submitAfterRegistration(presentLocationIds) {
      if (!storageBox.checked) return;
      var body = {
        consent_internal_storage: storageBox.checked,
        consent_centroid_aggregation: centroidBox.checked,
        consent_external_overpass_lookup: overpassBox.checked,
      };
      var villageId = presentLocationIds && presentLocationIds.village;
      if (villageId && String(villageId).indexOf("PROV-") === 0) body.provisional_location_id = villageId;
      else if (villageId) body.qumanity_verified_location_id = villageId;
      if (capturedPosition) {
        body.latitude = capturedPosition.lat; body.longitude = capturedPosition.lon; body.accuracy_meters = capturedPosition.accuracy;
      } else {
        body.status = deniedReason || "unavailable";
      }
      fetch("/api/location/observation", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).catch(function () {});
    }

    return { submitAfterRegistration: submitAfterRegistration };
  })();
  ["birth", "present"].forEach(function (prefix) {
    QMSearchableSelect.enhance(document.getElementById(prefix + "-zone-select"), { placeholder: "Select a zone…" });
    QMSearchableSelect.enhance(document.getElementById(prefix + "-state-select"), { placeholder: "Select a state…" });
    QMSearchableSelect.enhance(document.getElementById(prefix + "-district-select"), { placeholder: "Select a district…" });
    QMSearchableSelect.enhance(document.getElementById(prefix + "-tehsil-select"), { placeholder: "Select a tehsil…" });
    QMSearchableSelect.enhance(document.getElementById(prefix + "-village-select"), { placeholder: "Select a village…" });
  });

  function resetPublicTarget(target, countryId) {
    var prefix = target;
    var zoneSelect = document.getElementById(prefix + "-zone-select");
    var stateSelect = document.getElementById(prefix + "-state-select");
    var districtSelect = document.getElementById(prefix + "-district-select");
    var tehsilSelect = document.getElementById(prefix + "-tehsil-select");
    var villageSelect = document.getElementById(prefix + "-village-select");
    var blank = { zone: null, state: null, district: null, tehsil: null, village: null };

    Object.assign(target === "birth" ? state.birthPublic : state.presentPublic, blank);
    applyTierLabels(target, countryId);
    populateZoneDropdown(zoneSelect, countryId);
    populateStateDropdown(stateSelect, null);
    populateDistrictDropdown(districtSelect, null);
    populateTehsilDropdown(tehsilSelect, null);
    populateVillageDropdown(villageSelect, null);

    // Every country except India has a single zone -- select it for them.
    var zones = zonesForCountry(countryId);
    if (zones.length === 1) {
      zoneSelect.value = zones[0].id;
      populateStateDropdown(stateSelect, zones[0]);
      recordPublicSelection(target, { zone: zones[0] });
      // ...and a country with a single state (Balochistan, Maldives) likewise.
      if (zones[0].states.length === 1) {
        var onlyState = zones[0].states[0];
        stateSelect.value = onlyState.id;
        populateDistrictDropdown(districtSelect, onlyState);
        recordPublicSelection(target, { state: onlyState });
      }
    }
    updatePublicSummary(target);
    QMSearchableSelect.refreshAll();
  }

  function enterPublicStep() {
    ["birth", "present"].forEach(function (target) {
      var loc = locOfTarget(target);
      var applicable = !!(loc && QMSubcontinent.isMember(loc.country.code));
      if (!applicable) {
        publicCountryIds[target] = null;
        Object.assign(target === "birth" ? state.birthPublic : state.presentPublic,
          { zone: null, state: null, district: null, tehsil: null, village: null });
        return;
      }
      if (publicCountryIds[target] !== loc.country.id) {
        publicCountryIds[target] = loc.country.id;
        resetPublicTarget(target, loc.country.id);
      }
      document.getElementById("public-" + target + "-heading").textContent =
        (target === "birth" ? "Birth" : "Present") + " Location (" + loc.country.name + ")";
    });

    publicBirthApplicable = !!publicCountryIds.birth;
    publicPresentApplicable = !!publicCountryIds.present;
    // Born in the Sub-continent but living elsewhere (a Global Account): this step only asks
    // for the birth State, so the Present tab, the Q-Map GPS card and the Public Account intro go.
    publicTabPresentBtn.hidden = !publicPresentApplicable;
    document.getElementById("gps-consent-card").hidden = !publicPresentApplicable;
    document.getElementById("public-step-title").textContent = publicPresentApplicable
      ? "Public Account Registration — Indian Sub-continent" : "Birth State — Indian Sub-continent";
    document.getElementById("public-step-intro").hidden = !publicPresentApplicable;
    document.getElementById("public-birth-dropdowns").hidden = !publicBirthApplicable;
    document.getElementById("public-birth-not-applicable").hidden = publicBirthApplicable;
    document.getElementById("public-birth-summary-row").hidden = !publicBirthApplicable;
    publicTabBirthBtn.hidden = !publicBirthApplicable;
    confirmBirthBtn.hidden = !publicBirthApplicable;
    birthConfirmedNote.hidden = true;
    editBirthLocationLink.hidden = !publicBirthApplicable;
    birthLocationConfirmed = false;
    setPresentTabLocked(publicBirthApplicable);
    updateConfirmBirthButtonState();
    setActivePublicTab(publicBirthApplicable ? "birth" : "present");
    updatePublicSummary("present");
    if (publicBirthApplicable) updatePublicSummary("birth");
    updatePublicNextButtonState();
  }

  document.getElementById("public-back-btn").addEventListener("click", function () { goToStep("global"); });
  document.getElementById("public-next-btn").addEventListener("click", function () {
    var errorEl = document.getElementById("public-form-error");
    errorEl.hidden = true;
    if (publicBirthApplicable && !birthLocationConfirmed) {
      errorEl.textContent = "Please select and confirm the State you were born in.";
      errorEl.hidden = false;
      return;
    }
    if (publicPresentApplicable && !state.presentPublic.state) {
      errorEl.textContent = "Please select at least a Zone and State for your present location.";
      errorEl.hidden = false;
      return;
    }
    goToStep("signin");
  });

  // ==================== Step 4: Review & Submit ====================
  function renderList(id, rows) {
    var el = document.getElementById(id);
    el.innerHTML = "";
    rows.forEach(function (r) {
      var div = document.createElement("div");
      var dt = document.createElement("dt"); dt.textContent = r[0];
      var dd = document.createElement("dd"); dd.textContent = r[1] || "—";
      div.appendChild(dt); div.appendChild(dd);
      el.appendChild(div);
    });
  }
  function publicLocationLabel(bucket) {
    if (!bucket || !bucket.zone) return "Not applicable";
    var parts = [bucket.zone.name];
    if (bucket.state) parts.push(bucket.state.name);
    if (bucket.district) parts.push(bucket.district.name);
    if (bucket.tehsil) parts.push(bucket.tehsil.name);
    if (bucket.village) parts.push(bucket.village.name);
    return dedupe(parts).join(" → ");
  }

  function formatDobTimeDisplay(dobISO, tob24h) {
    var dobParts = (dobISO || "").split("-"); // YYYY-MM-DD
    var dobDisplay = dobParts.length === 3 ? (dobParts[2] + "/" + dobParts[1] + "/" + dobParts[0]) : "—";
    var timeParts = (tob24h || "").split(":");
    var timeDisplay = "—";
    if (timeParts.length === 2) {
      var hour = parseInt(timeParts[0], 10);
      var suffix = hour >= 12 ? "PM" : "AM";
      var hour12 = hour % 12 || 12;
      timeDisplay = (hour12 < 10 ? "0" + hour12 : hour12) + ":" + timeParts[1] + " " + suffix;
    }
    return dobDisplay + "  —  Time: " + timeDisplay;
  }

  // Draws from both birth and present location (state-level first, else country-level, else
  // nothing) to pin a short "Suggested for you" optgroup atop the Step 4 Mother Tongue select --
  // see static/data/location_languages.json. English is always appended as the universal pick.
  // The full catalog stays reachable below it either way, so this only changes the default order.
  function computeSuggestedLanguages() {
    var names = [];
    function add(name) { if (name && names.indexOf(name) === -1) names.push(name); }
    function fromLocation(loc, pub) {
      if (!loc) return;
      var stateId = pub && pub.state && pub.state.id;
      var byState = stateId && locationLanguages.by_state[stateId];
      if (byState && byState.length) { byState.forEach(add); return; }
      var byCountry = locationLanguages.by_country[loc.country.code];
      if (byCountry) byCountry.forEach(add);
    }
    fromLocation(state.birthLocation, state.birthPublic);
    fromLocation(state.presentLocation, state.presentPublic);
    add("English");
    return names;
  }

  function renderLanguageSuggestions() {
    var select = document.getElementById("field-language");
    var previousValue = select.value;
    var existingGroup = document.getElementById("language-suggested-group");
    if (existingGroup) existingGroup.remove();
    var suggested = computeSuggestedLanguages();
    if (!suggested.length) return;
    var group = document.createElement("optgroup");
    group.id = "language-suggested-group";
    group.label = "Suggested for you";
    suggested.forEach(function (name) {
      var existing = select.querySelector('option[value="' + name.replace(/"/g, '\\"') + '"]');
      if (existing) group.appendChild(existing.cloneNode(true));
    });
    select.insertBefore(group, select.children[1] || null);
    select.value = previousValue;
  }

  function renderReview() {
    var f = state.form;
    if (!state.zodiacPreview) {
      fetch("/api/zodiac/preview?dob=" + encodeURIComponent(f.dob))
        .then(function (r) { return r.json(); })
        .then(function (data) { state.zodiacPreview = data; renderReview(); })
        .catch(function (err) { console.error("Failed to load zodiac preview", err); });
    }
    var zp = state.zodiacPreview;
    renderList("review-personal-list", [
      ["👤 Name", f.name], ["👤 Middle Name", f.middle_name || "—"], ["⚧️ Gender", f.gender],
      ["📅 Date & Time of Birth", formatDobTimeDisplay(f.dob, f.tob)],
      ["🎂 Age Category", zp ? (zp.age_code + " (" + zp.age_name + " – " + zp.age_range + ")") : "—"],
      ["✨ Zodiac", zp ? ("Sun in " + zp.sign + " (" + zp.element + ")") : "—"],
      ["📧 Email", f.email || "—"], ["📱 Phone", f.phone || "—"],
    ]);
    renderList("review-global-list", [
      ["🌍 Birth Location", state.birthLocation ? state.birthLocation.continent.name + " → " + state.birthLocation.country.name : "—"],
      ["📍 Present Location", state.presentLocation ? state.presentLocation.continent.name + " → " + state.presentLocation.country.name : "—"],
    ]);
    var publicRows = [];
    if (birthInSubcontinent()) publicRows.push(["🗺️ Birth Zone → State", publicLocationLabel(state.birthPublic)]);
    if (updatePublicAccountEligibility()) {
      publicRows.push(["🗺️ Present Zone → State → District → Tehsil → Village", publicLocationLabel(state.presentPublic)]);
    } else {
      publicRows.push(["🗺️ Public Account", "Not applicable"]);
    }
    renderList("review-public-list", publicRows);
    renderLanguageSuggestions();
    document.getElementById("review-result").hidden = true;
    document.getElementById("review-submit-actions").hidden = false;
  }

  document.getElementById("review-back-btn").addEventListener("click", function () {
    goToStep("signin");
  });

  // stopAtState: a birth place carries Zone + State only -- the server rejects anything deeper
  // (account_core.validate_birth_location, 2026-11-19).
  function buildLocationPayload(base, publicBucket, stopAtState) {
    var loc = { continent: base.continent, country: base.country };
    // A bucket left over from an earlier Sub-continent pick (the user went Back and changed the
    // country) must never ride along on a country outside the Sub-continent.
    if (publicBucket && publicBucket.zone && QMSubcontinent.isMember(base.country.code)) {
      loc.zone = publicBucket.zone;
      loc.state = publicBucket.state;
      if (stopAtState) return loc;
      if (publicBucket.district) loc.district = publicBucket.district;
      if (publicBucket.tehsil) loc.tehsil = publicBucket.tehsil;
      if (publicBucket.village) loc.village = publicBucket.village;
    }
    return loc;
  }

  var reviewSubmitBtn = document.getElementById("review-submit-btn");
  reviewSubmitBtn.addEventListener("click", function () {
    var errorEl = document.getElementById("review-error");
    errorEl.hidden = true;

    var language = document.getElementById("field-language").value.trim();
    if (!language) {
      errorEl.textContent = "Please select your mother tongue";
      errorEl.hidden = false;
      return;
    }

    reviewSubmitBtn.disabled = true;
    reviewSubmitBtn.textContent = "Creating your account…";

    var payload = {
      name: state.form.name, middle_name: state.form.middle_name, gender: state.form.gender, dob: state.form.dob, tob: state.form.tob,
      tob_unknown: state.form.tobUnknown,
      language: language, religion_belief: state.form.religion, email: state.form.email, phone: state.form.phone, pin: state.form.pin,
      birth_location: buildLocationPayload(state.birthLocation, state.birthPublic, true),
      present_location: buildLocationPayload(state.presentLocation, state.presentPublic),
      assisted: hasHelper,
      referred_by_public_id: hasHelper ? "" : state.form.referredByPublicId,
    };

    fetch("/api/auth/register", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (res) { return res.json().then(function (body) { return { ok: res.ok, body: body }; }); })
      .then(function (result) {
        if (!result.ok) throw new Error(result.body.error || "Registration failed");
        state.registeredResult = result.body;
        try { sessionStorage.removeItem("qm_reg_draft"); } catch (e) {}
        // GPS submission happens AFTER registration has already succeeded and the session is
        // authenticated -- never blocks the result screen below, never awaited. Skipped entirely
        // for an ASSISTED registration: api_auth_register() never sets session["user_id"] to the
        // NEW member in that path (the helper stays signed in as themself, see app.py's own
        // helper_user_id branch) -- submitting here would silently attribute the new member's
        // GPS observation to the HELPER's session instead, which must never happen.
        if (window.QMGpsConsent && !result.body.assisted) {
          window.QMGpsConsent.submitAfterRegistration({ village: state.presentPublic.village && state.presentPublic.village.id });
        }
        document.getElementById("review-private-id").textContent = result.body.private_code.replace(/(\d{3})(\d{3})(\d{3})/, "$1 $2 $3");
        document.getElementById("review-account-id").textContent = result.body.account_id;
        document.getElementById("review-submit-actions").hidden = true;
        document.getElementById("review-result").hidden = false;
      })
      .catch(function (err) {
        errorEl.textContent = "Could not complete registration: " + err.message;
        errorEl.hidden = false;
      })
      .finally(function () {
        reviewSubmitBtn.disabled = false;
        reviewSubmitBtn.textContent = "Submit →";
      });
  });

  document.getElementById("review-copy-private-btn").addEventListener("click", function () {
    if (state.registeredResult) copyToClipboard(state.registeredResult.private_code);
  });
  document.getElementById("review-copy-account-btn").addEventListener("click", function () {
    if (state.registeredResult) copyToClipboard(state.registeredResult.account_id);
  });
  document.getElementById("review-go-dashboard-btn").addEventListener("click", function () {
    if (state.registeredResult && state.registeredResult.assisted) { window.location.href = "/register"; return; }
    window.location.href = (state.registeredResult && state.registeredResult.redirect) || "/dashboard";
  });

  // There is no referral code to type any more -- "is there a referrer" is simply "is this an
  // assisted registration" (?assist=1, a logged-in member registering someone else); see
  // api_auth_register's helper_user_id, which records that member's own Account ID automatically.
  var hasHelper = new URLSearchParams(location.search).get("assist") === "1";

  // ---- "Register New Member" assisted flow: a logged-in member is filling this in for someone else ----
  if (new URLSearchParams(location.search).get("assist") === "1") {
    // The assisted flow's own helper_user_id already wins as the referrer server-side (see
    // api_auth_register) -- hide the independent "Referred By" field so there's only one
    // referral story on screen at a time.
    var referredByWrap = document.getElementById("field-referred-by-wrap");
    var referredByHint = document.getElementById("field-referred-by-hint");
    if (referredByWrap) referredByWrap.hidden = true;
    if (referredByHint) referredByHint.hidden = true;
    // A slim gold bar under the stepper (2026-12-02 redesign), on every step.
    var banner = document.createElement("p");
    banner.className = "qm-assist-bar";
    banner.setAttribute("data-i18n", "reg_assist_banner");
    banner.textContent = "You're registering this account for someone else. Your own Account ID will be their referral, and you'll stay signed in to your own account afterward.";
    var stepper = document.getElementById("qm-steps");
    if (stepper) stepper.parentNode.insertBefore(banner, stepper.nextSibling);
    var goBtn = document.getElementById("review-go-dashboard-btn");
    if (goBtn) goBtn.textContent = "Register another member →";
  }

  // ==================== Init ====================
  function loadData() {
    return Promise.all([
      fetch("/api/world-data").then(function (r) { return r.json(); }),
      fetch("/api/subcontinent").then(function (r) { return r.json(); }),
      fetch("/api/subcontinent/districts").then(function (r) { return r.json(); }),
      QMSubcontinent.loadData(),
      fetch("/static/data/location_languages.json").then(function (r) { return r.json(); }),
    ]).then(function (results) {
      worldData = results[0];
      indiaStates = { zones: [] };
      results[1].countries.forEach(function (country) {
        countryLabels[country.id] = country.labels;
        country.zones.forEach(function (zone) {
          indiaStates.zones.push(Object.assign({ country_id: country.id }, zone));
        });
      });
      indiaDistricts = results[2];
      locationLanguages = results[4];
      populateContinentDropdown(birthContinentSelect);
      birthContinentSelect.value = "AS";
      populateCountryDropdown(birthCountrySelect, findContinentByCode("AS"), "birth");
      populateContinentDropdown(presentContinentSelect);
      presentContinentSelect.value = "AS";
      populateCountryDropdown(presentCountrySelect, findContinentByCode("AS"), "present");
      setPresentCountryLocked(!birthCountryConfirmed);
      QMSearchableSelect.refreshAll();
      buildCountryChips();
    });
  }

  loadData().then(function () {
    goToStep("private");
  }).catch(function (err) {
    console.error("Failed to load registration data", err);
  });
})();
