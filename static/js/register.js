/**
 * register.js — registration wizard orchestration (4 steps).
 *
 * 2026-12-02 redesign:
 *   1 About you   (screen-private)  name, gender, birth date/time, spiritual path
 *   2 Your places (screen-places)   Born in + Live in on one map (register_map.js) with
 *                                   type-to-search menus (register_combobox.js), and mother tongue
 *   3 Sign-in     (screen-signin)   PIN, email, phone, referral
 *   4 Review      (screen-review)   everything, then one POST to /api/auth/register, which also
 *                                   signs the new member in and returns the Private ID
 * The old Global Account / Public Account screens and their 3D globe are gone (commit 2).
 *
 * A refresh keeps the person's progress from Step 2 on (the draft remembers the step, the places
 * and the language; never the PIN). A refresh on Step 1 starts again from an empty form.
 */
(function () {
  "use strict";

  var STEP_ORDER = ["private", "places", "signin", "review"];
  // Which of the 4 stepper items each screen belongs to.
  var STEPPER_FOR = { private: "about", places: "places", signin: "signin", review: "review" };
  var STEPPER_ORDER = ["about", "places", "signin", "review"];
  var STEPPER_FIRST_SCREEN = { about: "private", places: "places", signin: "signin", review: "review" };
  var state = {
    currentStep: "private",
    maxStepIndex: 0,
    form: null,
    birthLocation: null,
    presentLocation: null,
    birthPublic: { zone: null, state: null, district: null, tehsil: null, village: null },
    presentPublic: { zone: null, state: null, district: null, tehsil: null, village: null },
    registeredResult: null,
    requestKey: null,
  };

  var worldData = null;
  var indiaStates = null; // { zones: [...all 10 countries' zones, each tagged with country_id] }
  var indiaDistricts = null; // { states: { <stateId>: { districts: [...] } } } for all 10 countries
  var countryLabels = {}; // country id -> tier names (Zone/State/District/Tehsil/Village for India, each country's own for the rest)
  var locationLanguages = { by_state: {}, by_country: {} }; // static/data/location_languages.json -- drives computeSuggestedLanguages()

  var screens = {
    private: document.getElementById("screen-private"),
    places: document.getElementById("screen-places"),
    signin: document.getElementById("screen-signin"),
    review: document.getElementById("screen-review"),
  };
  var stepEls = Array.prototype.slice.call(document.querySelectorAll(".qm-stepper-item"));

  // ---- Language: the page is drawn in the visitor's language (the server reads the qm_lang
  // cookie the homepage's menu sets) and static/js/qm_i18n.js translates every data-i18n label;
  // t() is for text this script builds. Any key not translated yet keeps its English. ----
  function t(key, fallback) { return window.QM && QM.i18n ? QM.i18n.t(key, fallback) : fallback; }
  document.addEventListener("qm-lang", function () { updateCompactStepper(); });
  // The page's language code ("en", "or", ...), for the mother-tongue suggestion below.
  function pageLang() { return window.QM && QM.i18n ? QM.i18n.lang : (document.documentElement.lang || "en"); }
  // Tier names (State, Province, Dzongkhag...) come in English with the country data; each has a
  // key reg_level_<name> (listed in scripts/i18n_extract.py DYNAMIC_KEYS).
  function tierName(name) {
    return name ? t("reg_level_" + name.toLowerCase().replace(/[^a-z]+/g, "_").replace(/^_|_$/g, ""), name) : name;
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

    if (stepName === "places") enterPlacesStep();
    if (stepName === "review") renderReview();
    if (stepName === "signin") { showHelperHook(); renderSavedReferrers(); }
    saveDraft();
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
  // Month names in the page's language (localization Step 7), redrawn on a switch.
  function monthNames() {
    return [t("reg_month_1", "January"), t("reg_month_2", "February"), t("reg_month_3", "March"), t("reg_month_4", "April"),
      t("reg_month_5", "May"), t("reg_month_6", "June"), t("reg_month_7", "July"), t("reg_month_8", "August"),
      t("reg_month_9", "September"), t("reg_month_10", "October"), t("reg_month_11", "November"), t("reg_month_12", "December")];
  }
  var MONTH_NAMES = monthNames();
  document.addEventListener("qm-lang", function () {
    var names = monthNames();
    Array.prototype.forEach.call(dobMonthSelect.options, function (o) { if (o.value) o.textContent = names[Number(o.value) - 1]; });
    if (dobPicker) dobPicker.refreshMonthNames();
  });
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

  // The 3-column scroll-wheel picker (2026-12-20 redesign): the Day/Month/Year menus above stay
  // exactly as they were -- same ids, same options, same "change" events -- just hidden; the
  // wheel is the only thing a visitor actually sees and touches, and it writes back into these
  // selects (dispatching real "change" events) the moment Cancel/OK is pressed. Everything below
  // this point keeps reading dobDaySelect/dobMonthSelect/dobYearSelect/dobHidden exactly as before.
  var dobPicker = QMDobWheel.create({
    daySelect: dobDaySelect, monthSelect: dobMonthSelect, yearSelect: dobYearSelect,
    displayInput: document.getElementById("field-dob-display"),
    trigger: document.getElementById("field-dob-btn"),
    host: document.getElementById("dob-field"),
  });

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

  // ---- What a refresh keeps (owner's rule, 2026-12-02) ----
  // On Step 1 a refresh, or leaving and coming back, starts again from an empty form. From Step 2
  // on, everything is put back and the person lands on the same step. The PIN is never stored, so
  // a refresh on Sign-in or Review returns to Sign-in to type it again. sessionStorage only: the
  // draft lives in this tab, and goes when the tab closes or the account is created.
  var DRAFT_KEY = "qm_reg_draft";
  var draftFields = ["field-first-name", "field-middle-name", "field-last-name", "field-religion", "field-email", "field-phone", "field-referred-by"];
  var draftPaused = true;   // until the saved draft (if any) has been put back
  function placeIds(target) {
    var loc = state[target + "Location"], b = state[target + "Public"];
    if (!loc) return null;
    var out = { country: loc.country.id };
    ["state", "district", "tehsil", "village"].forEach(function (k) { if (b[k]) out[k] = b[k].id; });
    return out;
  }
  function saveDraft() {
    if (draftPaused) return;
    try {
      if (state.currentStep === "private") { sessionStorage.removeItem(DRAFT_KEY); return; }
      var d = {
        step: state.currentStep, maxStep: state.maxStepIndex,
        gender: genderInput.value, dob: [dobDaySelect.value, dobMonthSelect.value, dobYearSelect.value],
        tob: document.getElementById("field-tob").value, tobUnknown: document.getElementById("field-tob-unknown").checked,
        places: { birth: placeIds("birth"), present: placeIds("present"), newPlaces: state.newPlaces },
        language: document.getElementById("field-language").value,
        requestKey: state.requestKey || null,
      };
      draftFields.forEach(function (id) { d[id] = document.getElementById(id).value; });
      sessionStorage.setItem(DRAFT_KEY, JSON.stringify(d));
    } catch (e) {}
  }
  function readDraft() {
    var d = null;
    try { d = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || "null"); } catch (e) {}
    if (!d || !d.step || d.step === "private" || STEP_ORDER.indexOf(d.step) === -1) {
      try { sessionStorage.removeItem(DRAFT_KEY); } catch (e) {}
      return null;
    }
    return d;
  }
  // An empty Step 1, even where the browser itself refills fields on reload (Firefox, Safari) or
  // brings the page back from its back/forward cache.
  function clearForms() {
    privateForm.reset(); signinForm.reset();
    genderInput.value = "";
    genderButtons.forEach(function (b) { b.classList.remove("is-active"); b.setAttribute("aria-checked", "false"); });
    hasMiddleCheckbox.checked = false; middleNameWrap.hidden = true;
    dobHidden.value = ""; document.getElementById("field-tob").value = "";
    document.getElementById("field-tob-unknown").dispatchEvent(new Event("change"));
  }
  window.addEventListener("pageshow", function (e) {
    if (e.persisted && state.currentStep === "private") { clearForms(); applyRefParam(); }
  });
  function restoreAbout(d) {
    draftFields.forEach(function (id) { if (d[id]) document.getElementById(id).value = d[id]; });
    if (d["field-middle-name"]) { hasMiddleCheckbox.checked = true; middleNameWrap.hidden = false; }
    if (d.gender) genderButtons.forEach(function (b) { if (b.getAttribute("data-gender") === d.gender) b.click(); });
    if (d.dob && d.dob[1] && d.dob[2]) {
      dobYearSelect.value = d.dob[2]; dobMonthSelect.value = d.dob[1]; populateDobDays(); dobDaySelect.value = d.dob[0]; syncDobHidden();
      dobPicker.syncDisplay();
    }
    if (d.tobUnknown) { document.getElementById("field-tob-unknown").checked = true; document.getElementById("field-tob-unknown").dispatchEvent(new Event("change")); }
    else if (/^\d{2}:\d{2}$/.test(d.tob || "")) {
      var h = parseInt(d.tob.slice(0, 2), 10);
      document.getElementById("field-tob").value = d.tob;
      document.getElementById("field-tob-display").value =
        String(h % 12 === 0 ? 12 : h % 12).padStart(2, "0") + ":" + d.tob.slice(3) + " " + (h >= 12 ? "PM" : "AM");
    }
  }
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
      btn.setAttribute("aria-label", showing ? t("register.signin_form.show_pin", "Show PIN") : t("reg_hide_pin", "Hide PIN"));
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
    return { valid: true, message: "" };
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

    collectAbout();
    goToStep("places");
  });
  function collectAbout() {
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
      .catch(function (err) { console.error("zodiac preview", err); });
  }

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
    signinFormError.classList.remove("is-info");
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
    goToStep("places");
  });

  // ==================== Step 2: Your places ====================
  // One screen for "Born in" (gold) and "Live in" (saffron). Each has its own type-to-search
  // menus (register_combobox.js); the map (register_map.js) follows whichever one is open.
  // Continent comes from the country and Zone from the state -- neither is asked. A birth place
  // stops at State; where you live goes down to Village inside the Indian Sub-continent.
  var SUB_CODES = ["IND", "NPL", "BTN", "BGD", "MMR", "LKA", "PAK", "BLC", "AFG", "MDV"];
  function isSub(country) { return !!country && SUB_CODES.indexOf(country.code) !== -1; }
  function $id(id) { return document.getElementById(id); }
  // name_local (native name) rides along for the Review card only; withoutLocalNames() drops it
  // before the place is sent.
  function compact(x) { return x ? (x.name_local ? { id: x.id, name: x.name, name_local: x.name_local } : { id: x.id, name: x.name }) : null; }
  // The continent as stored on the account: no countries list riding along (it used to add ~5KB).
  function continentOnly(c) { return { id: c.id, code: c.code, name: c.name, lat: c.lat, lng: c.lng }; }
  var BLANK_BUCKET = { zone: null, state: null, district: null, tehsil: null, village: null };
  var allowNewPlaces = document.body.dataset.allowProvisionalLocations === "true";
  state.newPlaces = { tehsil: "", village: "" };   // names typed under "Can't find it?" (Live in only)

  var placesTarget = "birth";
  var placesMap = null;
  var combos = {};
  var placesErrorEl = $id("places-form-error");

  function bucketOf(target) { return target === "birth" ? state.birthPublic : state.presentPublic; }
  function locOf(target) { return target === "birth" ? state.birthLocation : state.presentLocation; }
  function labelsFor(country) { return (country && countryLabels[country.id]) || {}; }
  function levelLabel(country, level, fallback) { return tierName(labelsFor(country)[level] || fallback); }

  function birthInSubcontinent() { return !!(state.birthLocation && isSub(state.birthLocation.country)); }
  function presentInSubcontinent() { return !!(state.presentLocation && isSub(state.presentLocation.country)); }

  // ---- Menus ----
  function countryItems() {
    var subs = [], rest = [];
    (worldData ? worldData.continents : []).forEach(function (c) {
      c.countries.forEach(function (co) {
        var it = { id: co.id, label: co.name, local: co.name_local, sub: c.name_local || c.name, continent: c, country: co };
        (SUB_CODES.indexOf(co.code) !== -1 ? subs : rest).push(it);
      });
    });
    rest.sort(function (a, b) { return a.label.localeCompare(b.label); });
    return subs.concat(rest);
  }
  function stateItems(country) {
    var out = [];
    indiaStates.zones.forEach(function (z) {
      if (z.country_id !== country.id) return;
      z.states.forEach(function (st) { out.push({ id: st.id, label: st.name, local: st.name_local, sub: z.name_local || z.name, entry: st, zone: z }); });
    });
    return out.sort(function (a, b) { return a.label.localeCompare(b.label); });
  }

  function makeCombo(id, onSelect, extra) {
    return QMCombo.create($id(id), Object.assign({
      onSelect: onSelect,
      emptyText: t("reg_no_matches", "No matches"),
      moreText: t("reg_type_more", "Type to search the full list"),
    }, extra || {}));
  }

  function showField(id, on) { $id(id).hidden = !on; }
  function setLabel(id, text) { $id(id).textContent = text; }
  function setHint(id, text) { var h = $id(id); h.textContent = text || ""; h.hidden = !text; }

  // ---- Choosing a country ----
  function pickCountry(target, item, opts) {
    opts = opts || {};
    var prev = locOf(target);
    var loc = { continent: continentOnly(item.continent), country: item.country };
    if (target === "birth") state.birthLocation = loc; else state.presentLocation = loc;
    combos[target + "-country"].setValue(item.id, item);
    clearFieldError($id(target + "-country"));
    setHint(target + "-continent-hint", t("reg_continent_is", "Continent: {c}").replace("{c}", item.continent.name_local || item.continent.name));
    if (!prev || prev.country.id !== item.country.id) {
      Object.assign(bucketOf(target), BLANK_BUCKET);
      if (target === "present") clearNewPlaces();
      var sub = isSub(item.country);
      // Outside the 10 the State is optional (world states plan G1, 29 Dec 2026); its Zone follows.
      var hasStates = sub || stateItems(item.country).length > 0;
      showField(target + "-state-f", hasStates);
      if (hasStates) {
        setLabel(target + "-state-label", levelLabel(item.country, "state", "State") +
          (sub ? "" : " (" + t("reg_optional", "optional") + ")"));
        combos[target + "-state"].setItems(stateItems(item.country));
        combos[target + "-state"].clear();
        setHint(target + "-zone-hint", "");
      }
      if (target === "present") resetBelow("state");
      if (target === "birth") $id("birth-stop-note").hidden = !sub;
      // A country with one state (Balochistan, Maldives) needs no question.
      var only = hasStates && stateItems(item.country);
      if (only && only.length === 1) pickState(target, only[0], { quiet: true });
    }
    afterPlaceChange(target, opts);
  }

  // ---- Choosing a state (zone follows from it) ----
  function pickState(target, item, opts) {
    opts = opts || {};
    var b = bucketOf(target);
    var changed = !b.state || b.state.id !== item.id;
    b.zone = { id: item.zone.id, name: item.zone.name };
    b.state = item.entry;   // full entry: its lat/lng place the kundali (app.py _location_lat_lng)
    combos[target + "-state"].setValue(item.id, item);
    clearFieldError($id(target + "-state"));
    var country = locOf(target).country;
    setHint(target + "-zone-hint", levelLabel(country, "zone", "Zone") + ": " + (item.zone.name_local || item.zone.name));
    if (target === "present" && changed) {
      resetBelow("state");
      var data = indiaDistricts.states[item.id];
      var label = levelLabel(country, "district", null);
      if (data && data.districts.length && label) {
        setLabel("present-district-label", label);
        combos["present-district"].setItems(data.districts.map(function (d) { return { id: d.id, label: d.name, local: d.name_local, district: d }; })
          .sort(function (a, c) { return a.label.localeCompare(c.label); }));
        showField("present-district-f", true);
      }
    }
    if (!opts.quiet) afterPlaceChange(target, opts);
  }

  // ---- Live in: district, tehsil, village ----
  function resetBelow(level) {
    var order = ["state", "district", "tehsil", "village"];
    var b = state.presentPublic;
    for (var i = order.indexOf(level) + 1; i < order.length; i++) {
      var lvl = order[i];
      b[lvl] = null;
      if (combos["present-" + lvl]) { combos["present-" + lvl].clear(); combos["present-" + lvl].setItems([]); }
      showField("present-" + lvl + "-f", false);
      if (lvl === "tehsil" || lvl === "village") setCantFind(lvl, false, true);
    }
  }

  function pickDistrict(item) {
    var b = state.presentPublic;
    if (b.district && b.district.id === item.id) return;
    resetBelow("district");
    b.district = compact(item.district);
    combos["present-district"].setValue(item.id, item);
    clearFieldError($id("present-district"));
    var country = state.presentLocation.country;
    var tehsilLabel = levelLabel(country, "tehsil", null);
    if (tehsilLabel && item.district.tehsils && item.district.tehsils.length) {
      setLabel("present-tehsil-label", tehsilLabel);
      combos["present-tehsil"].setItems(item.district.tehsils.map(function (x) { return { id: x.id, label: x.name, local: x.name_local, tehsil: x }; })
        .sort(function (a, c) { return a.label.localeCompare(c.label); }));
      showField("present-tehsil-f", true);
      $id("present-tehsil-cant-wrap").hidden = true;
    } else {
      // No tehsil tier here: villages hang straight off the district.
      loadVillages(item.id);
    }
    afterPlaceChange("present");
  }

  function pickTehsil(item) {
    var b = state.presentPublic;
    if (b.tehsil && b.tehsil.id === item.id) return Promise.resolve();
    resetBelow("tehsil");
    b.tehsil = compact(item.tehsil || item);
    combos["present-tehsil"].setValue(item.id, item);
    clearFieldError($id("present-tehsil"));
    afterPlaceChange("present");
    return loadVillages(item.id);
  }

  var villageRequest = 0;
  function loadVillages(parentId) {
    var label = levelLabel(state.presentLocation.country, "village", null);
    if (!label) return Promise.resolve();
    setLabel("present-village-label", label);
    showField("present-village-f", true);
    var c = combos["present-village"];
    c.setItems([]);
    c.setDisabled(true, t("reg_loading", "Loading…"));
    var mine = ++villageRequest;
    return fetch("/api/india-villages/" + encodeURIComponent(parentId))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (mine !== villageRequest) return;
        c.setItems((data.villages || []).map(function (v) { return { id: v.id, label: v.name, local: v.name_local }; }));
        c.setDisabled(false, t("reg_type_search", "Type to search"));
      })
      .catch(function () { c.setDisabled(false, t("reg_type_search", "Type to search")); });
  }

  function pickVillage(item) {
    state.presentPublic.village = compact({ id: item.id, name: item.label || item.name, name_local: item.local });
    combos["present-village"].setValue(item.id, item);
    clearFieldError($id("present-village"));
    afterPlaceChange("present");
  }

  // ---- "Can't find it?" (Tehsil and Village, Live in only) ----
  // The last row of the open menu is a small tick box. Ticking it greys the menu out and shows a
  // text box for the new name; unticking brings the menu (and the earlier pick) back. Nothing is
  // created here: the name goes with the sign-up, and the server makes the provisional place once
  // the account exists (it needs a member to record as its creator).
  var cantFindSaved = { tehsil: null, village: null };
  function cantFindAllowed(level) {
    if (!allowNewPlaces) return false;
    if (level === "tehsil") return !!state.presentPublic.district;
    // A new village needs a tehsil to hang from: a listed one, or a new one.
    return !!(state.presentPublic.tehsil || state.newPlaces.tehsil !== "" || isCantFind("tehsil"));
  }
  function isCantFind(level) { return $id("present-" + level + "-cant").checked; }

  function setCantFind(level, on, silent) {
    var box = $id("present-" + level + "-cant");
    var combo = combos["present-" + level];
    box.checked = on;
    $id("present-" + level + "-cant-wrap").hidden = !on;
    $id("present-" + level + "-new").hidden = !on;
    $id("present-" + level).closest(".qm-combo").classList.toggle("is-replaced", on);
    if (on) {
      cantFindSaved[level] = combo.value();
      state.presentPublic[level] = null;
      combo.clear();
      combo.setDisabled(true, t("reg_not_in_list", "Not in the list"));
      var nameEl = $id("present-" + level + "-name");
      nameEl.placeholder = level === "tehsil" ? t("reg_new_tehsil_ph", "Name of your tehsil") : t("reg_new_village_ph", "Name of your village");
      $id("present-" + level + "-new-hint").textContent = newPlaceHint(level);
      if (!silent) setTimeout(function () { nameEl.focus(); }, 0);
      if (level === "tehsil") {
        // A new tehsil has no village list yet, so the village becomes a typed name too.
        showField("present-village-f", !!levelLabel(state.presentLocation.country, "village", null));
        setCantFind("village", true, true);
      }
    } else {
      state.newPlaces[level] = "";
      $id("present-" + level + "-name").value = "";
      $id("present-" + level + "-matches").hidden = true;
      combo.setDisabled(false, t("reg_type_search", "Type to search"));
      var back = cantFindSaved[level];
      if (back) {
        combo.setValue(back.id, back);
        state.presentPublic[level] = { id: back.id, name: back.label };
      }
      if (level === "tehsil" && isCantFind("village")) {
        setCantFind("village", false, true);
        if (state.presentPublic.tehsil) loadVillages(state.presentPublic.tehsil.id);
        else showField("present-village-f", false);
      }
    }
    clearFieldError($id("present-" + level));
    if (!silent) afterPlaceChange("present");
  }
  function newPlaceHint(level) {
    var b = state.presentPublic;
    var parent = level === "tehsil" ? (b.district && b.district.name)
      : (state.newPlaces.tehsil || (b.tehsil && b.tehsil.name) || (b.district && b.district.name));
    var text = level === "tehsil" ? t("reg_new_tehsil_hint", "A new tehsil in {p}. It stays provisional until enough members live there.")
      : t("reg_new_village_hint", "A new village in {p}. It stays provisional until enough members live there.");
    return text.replace("{p}", parent || "");
  }
  function clearNewPlaces() {
    state.newPlaces.tehsil = ""; state.newPlaces.village = "";
    ["tehsil", "village"].forEach(function (lvl) { if (isCantFind(lvl)) setCantFind(lvl, false, true); });
  }

  // While a new name is typed, places other members already added (or listed ones spelled the
  // same way) show under it, so the same village isn't added twice.
  ["tehsil", "village"].forEach(function (level) {
    var input = $id("present-" + level + "-name");
    var list = $id("present-" + level + "-matches");
    var timer = null;
    input.addEventListener("input", function () {
      state.newPlaces[level] = input.value.replace(/\s+/g, " ").trim();
      if (level === "tehsil") $id("present-village-new-hint").textContent = newPlaceHint("village");
      clearFieldError($id("present-" + level));
      clearTimeout(timer);
      var q = state.newPlaces[level];
      if (q.length < 2 || !state.presentPublic.state) { list.hidden = true; return; }
      timer = setTimeout(function () {
        fetch("/api/locations/search?level=" + level + "&state_id=" + encodeURIComponent(state.presentPublic.state.id) + "&q=" + encodeURIComponent(q))
          .then(function (r) { return r.json(); })
          .then(function (data) {
            if (input.value.replace(/\s+/g, " ").trim() !== q) return;
            var d = state.presentPublic.district;
            var hits = (data.results || []).filter(function (r) { return !d || r.district_name === d.name; }).slice(0, 3);
            list.textContent = "";
            hits.forEach(function (r) {
              var li = document.createElement("li");
              var btn = document.createElement("button");
              btn.type = "button";
              btn.textContent = t("reg_did_you_mean", "Did you mean {n}?").replace("{n}", r.name) +
                (r.kind === "provisional" ? " " + t("reg_added_by_members", "(added by members)") : "");
              btn.addEventListener("click", function () { useExistingPlace(level, r); });
              li.appendChild(btn);
              list.appendChild(li);
            });
            list.hidden = !hits.length;
          })
          .catch(function () {});
      }, 300);
    });
  });
  function useExistingPlace(level, r) {
    var item = { id: r.id, label: r.name, local: r.name_local };
    setCantFind(level, false, true);
    if (level === "tehsil") {
      pickTehsil({ id: r.id, label: r.name, local: r.name_local, tehsil: { id: r.id, name: r.name } }).then(function () {
        if (String(r.id).indexOf("PROV-") === 0) {
          // A member-added tehsil has no village list yet.
          showField("present-village-f", true);
          setCantFind("village", true);
        }
      });
    } else {
      pickVillage(item);
    }
  }

  // ---- Map ----
  function mapViewFor(target) {
    var loc = locOf(target);
    if (!loc) return "subcontinent";
    if (loc.country.code === "IND") return "india";
    return isSub(loc.country) ? "subcontinent" : "earth";
  }
  function pinFor(target) {
    var b = bucketOf(target), loc = locOf(target);
    if (!loc) return null;
    if (b.state && b.state.lat !== undefined && b.state.lat !== null) return { lat: b.state.lat, lng: b.state.lng };
    var c = placesMap && placesMap.centerOf(loc.country.id);
    if (c) return c;
    return loc.continent.lat !== undefined && loc.continent.lat !== null ? { lat: loc.continent.lat, lng: loc.continent.lng } : null;
  }
  function syncMap(focus) {
    if (!placesMap) return;
    var ids = function (target) {
      var loc = locOf(target), b = bucketOf(target), out = [];
      if (loc) out.push(loc.country.id);
      if (b.state) out.push(b.state.id);
      return out;
    };
    placesMap.setTarget(placesTarget);
    placesMap.setSelected({ birth: ids("birth"), present: ids("present") });
    var b = bucketOf(placesTarget), loc = locOf(placesTarget);
    var focusId = focus ? (b.state ? b.state.id : loc ? loc.country.id : null) : null;
    placesMap.show(mapViewFor(placesTarget), { id: focusId }).then(function () {
      placesMap.setPins({ birth: pinFor("birth"), present: pinFor("present") });
    });
  }
  function onMapPick(hit) {
    var target = placesTarget;
    if (hit.level === "country") {
      var item = countryItems().filter(function (it) { return it.id === hit.id; })[0];
      if (item) pickCountry(target, item, { fromMap: true });
    } else if (hit.level === "state") {
      var india = countryItems().filter(function (it) { return it.country.code === "IND"; })[0];
      var loc = locOf(target);
      if (india && (!loc || loc.country.id !== india.id)) pickCountry(target, india, { fromMap: true, quiet: true });
      var st = stateItems(india.country).filter(function (it) { return it.id === hit.id; })[0];
      if (st) pickState(target, st, { fromMap: true });
    }
  }

  // ---- Born in / Live in switch ----
  function openTarget(target) {
    placesTarget = target;
    ["birth", "present"].forEach(function (tg) {
      var on = tg === target;
      $id("who-" + tg).classList.toggle("is-open", on);
      $id("who-" + tg + "-head").setAttribute("aria-expanded", on ? "true" : "false");
      $id("who-" + tg + "-body").hidden = !on;
    });
    // "Same country as where I was born" -- a one-tap shortcut when it's true.
    $id("present-same-wrap").hidden = !(target === "present" && state.birthLocation && !state.presentLocation);
    syncMap(true);
  }
  $id("who-birth-head").addEventListener("click", function () { openTarget("birth"); });
  $id("who-present-head").addEventListener("click", function () { openTarget("present"); });
  $id("present-same").addEventListener("change", function (e) {
    if (!e.target.checked || !state.birthLocation) return;
    var item = countryItems().filter(function (it) { return it.id === state.birthLocation.country.id; })[0];
    if (item) pickCountry("present", item);
    var bs = state.birthPublic.state;
    if (bs) {
      var st = stateItems(item.country).filter(function (it) { return it.id === bs.id; })[0];
      if (st) pickState("present", st);
    }
    $id("present-same-wrap").hidden = true;
    e.target.checked = false;
  });

  function placeSummary(target) {
    var loc = locOf(target), b = bucketOf(target);
    if (!loc) return t("reg_not_chosen", "Not chosen yet");
    function both(p) { return p.name_local && p.name_local !== p.name ? p.name + " / " + p.name_local : p.name; }
    var parts = [both(loc.country)];
    if (b.state && b.state.name !== loc.country.name) parts.push(both(b.state));
    if (target === "present") {
      if (b.district) parts.push(both(b.district));
      var te = state.newPlaces.tehsil || (b.tehsil && both(b.tehsil));
      if (te) parts.push(te);
      var vi = state.newPlaces.village || (b.village && both(b.village));
      if (vi) parts.push(vi);
    }
    return parts.join(" · ");
  }
  function targetComplete(target) {
    var loc = locOf(target);
    if (!loc) return false;
    return !isSub(loc.country) || !!bucketOf(target).state;
  }

  function afterPlaceChange(target, opts) {
    opts = opts || {};
    ["birth", "present"].forEach(function (tg) {
      $id("who-" + tg + "-sum").textContent = placeSummary(tg);
      $id("who-" + tg + "-tick").hidden = !targetComplete(tg);
    });
    var badge = $id("places-account-badge");
    if (state.presentLocation) {
      badge.hidden = false;
      badge.textContent = presentInSubcontinent()
        ? t("reg_badge_public", "Global + Public Account: you'll see your village, tehsil and state timelines too.")
        : t("reg_badge_global", "Global Account: Global, Personal and Private timelines.");
    } else badge.hidden = true;
    // The Q-Map box is only on the page while Q-Map is switched on (QM_QMAP_ENABLED).
    if ($id("gps-consent-card")) $id("gps-consent-card").hidden = !presentInSubcontinent();
    if (state.presentLocation) $id("present-same-wrap").hidden = true;
    // Tick boxes only appear once the level above them is chosen.
    if (!isCantFind("tehsil")) $id("present-tehsil-cant-wrap").hidden = true;
    if (!isCantFind("village")) $id("present-village-cant-wrap").hidden = true;
    renderTongueChips();
    if (!opts.quiet) syncMap(true);
    // Born in done -> move on to Live in by itself, once.
    if (target === "birth" && targetComplete("birth") && !state.presentLocation && !opts.restoring) {
      setTimeout(function () { openTarget("present"); }, 350);
    }
    saveDraft();
  }

  // Native name of a country or state for the map's tooltips (from the same name_local the menus use).
  var localNames = null;
  function localNameOf(id) {
    if (!localNames) {
      localNames = {};
      (worldData ? worldData.continents : []).forEach(function (c) {
        c.countries.forEach(function (co) { if (co.name_local) localNames[co.id] = co.name_local; });
      });
      (indiaStates ? indiaStates.zones : []).forEach(function (z) {
        z.states.forEach(function (st) { if (st.name_local) localNames[st.id] = st.name_local; });
      });
    }
    return localNames[id] || "";
  }

  // ---- Mother tongue: chips suggested from both places, plus a full menu ----
  var languageList = [];
  function computeSuggestedLanguages() {
    var names = [];
    function add(name) { if (name && names.indexOf(name) === -1) names.push(name); }
    var known = languageList.map(function (l) { return l.id; });
    // The language the visitor is reading the site in comes first (localization Step 4), then up to
    // two from where you live, then up to two from where you were born, then English.
    var reading = pageLanguage();
    if (reading) add(reading.id);
    function fromLocation(loc, pub) {
      if (!loc) return;
      var stateId = pub && pub.state && pub.state.id;
      var list = (stateId && locationLanguages.by_state[stateId]) || locationLanguages.by_country[loc.country.code] || [];
      list.filter(function (n) { return known.indexOf(n) !== -1; }).slice(0, 2).forEach(add);
    }
    fromLocation(state.presentLocation, state.presentPublic);
    fromLocation(state.birthLocation, state.birthPublic);
    add("English");
    return names;
  }
  // The languages.json entry for the page's own language, or null in English.
  function pageLanguage() {
    var code = pageLang();
    if (code === "en") return null;
    return languageList.filter(function (l) { return l.code === code; })[0] || null;
  }
  function pickLanguage(name) {
    var item = languageList.filter(function (l) { return l.id === name; })[0];
    if (!item) return;
    $id("field-language").value = name;
    combos.language.setValue(name, item);
    clearFieldError($id("field-language-search"));
    if (state.form) state.form.language = name;
    renderTongueChips();
    saveDraft();
  }
  function renderTongueChips() {
    var wrap = $id("tongue-chips");
    wrap.textContent = "";
    var current = $id("field-language").value;
    computeSuggestedLanguages().forEach(function (name) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "qm-chip" + (name === current ? " is-on" : "");
      var lang = languageList.filter(function (l) { return l.id === name; })[0];
      b.textContent = lang && lang.local && lang.local !== name ? name + " / " + lang.local : name;
      b.setAttribute("aria-pressed", name === current ? "true" : "false");
      b.addEventListener("click", function () { pickLanguage(name); });
      wrap.appendChild(b);
    });
  }

  // ---- Step enter / leave ----
  function enterPlacesStep() {
    if (!placesMap) {
      var subIds = [];
      countryItems().forEach(function (it) { if (SUB_CODES.indexOf(it.country.code) !== -1) subIds.push(it.id); });
      placesMap = QMRegisterMap.create($id("places-map"), { onPick: onMapPick, subcontinent: subIds, localName: localNameOf });
    }
    setTimeout(function () {
      placesMap.resize();
      openTarget(state.birthLocation && targetComplete("birth") && !state.presentLocation ? "present" : placesTarget);
    }, 30);
  }

  $id("places-back-btn").addEventListener("click", function () { goToStep("private"); });
  $id("places-next-btn").addEventListener("click", function () {
    var checks = [];
    var firstTarget = null;
    function need(target, inputId, ok, msg) {
      checks.push([$id(inputId), ok ? null : msg]);
      if (!ok && !firstTarget) firstTarget = target;
    }
    need("birth", "birth-country", !!state.birthLocation, t("reg_err_birth_country", "Choose the country you were born in"));
    if (birthInSubcontinent()) need("birth", "birth-state", !!state.birthPublic.state,
      t("reg_err_choose_level", "Choose your {l}").replace("{l}", levelLabel(state.birthLocation.country, "state", "State").toLowerCase()));
    need("present", "present-country", !!state.presentLocation, t("reg_err_present_country", "Choose the country you live in"));
    if (presentInSubcontinent()) {
      var b = state.presentPublic, country = state.presentLocation.country;
      need("present", "present-state", !!b.state,
        t("reg_err_choose_level", "Choose your {l}").replace("{l}", levelLabel(country, "state", "State").toLowerCase()));
      ["tehsil", "village"].forEach(function (lvl) {
        if (isCantFind(lvl)) {
          var n = state.newPlaces[lvl];
          need("present", "present-" + lvl, n.length >= 2 && n.length <= 80,
            t("reg_err_new_place", "Type the name of your {l}").replace("{l}", levelLabel(country, lvl, lvl).toLowerCase()));
        }
      });
    }
    checks.push([$id("field-language-search"), $id("field-language").value ? null : t("reg_err_language", "Choose the language you speak most")]);
    if (firstTarget && firstTarget !== placesTarget) openTarget(firstTarget);
    if (!runChecks(checks, placesErrorEl)) return;
    state.form = Object.assign(state.form || {}, { language: $id("field-language").value });
    goToStep("signin");
  });

  // ---- Wire the menus ----
  function initPlaces() {
    combos["birth-country"] = makeCombo("birth-country", function (it) { pickCountry("birth", it); });
    combos["birth-state"] = makeCombo("birth-state", function (it) { pickState("birth", it); });
    combos["present-country"] = makeCombo("present-country", function (it) { pickCountry("present", it); });
    combos["present-state"] = makeCombo("present-state", function (it) { pickState("present", it); });
    combos["present-district"] = makeCombo("present-district", pickDistrict);
    ["tehsil", "village"].forEach(function (lvl) {
      var cant = {
        label: function () { return t("reg_cant_find", "Can't find it?"); },
        when: function () { return cantFindAllowed(lvl); },
        onTick: function (q) {
          setCantFind(lvl, true);
          if (q) { $id("present-" + lvl + "-name").value = q; $id("present-" + lvl + "-name").dispatchEvent(new Event("input")); }
        },
      };
      combos["present-" + lvl] = makeCombo("present-" + lvl, lvl === "tehsil" ? pickTehsil : pickVillage, { cantFind: cant });
    });
    $id("present-tehsil-cant").addEventListener("change", function (e) { setCantFind("tehsil", e.target.checked); });
    $id("present-village-cant").addEventListener("change", function (e) { setCantFind("village", e.target.checked); });

    var items = countryItems();
    combos["birth-country"].setItems(items);
    combos["present-country"].setItems(items);

    combos.language = makeCombo("field-language-search", function (it) { pickLanguage(it.id); });
    combos.language.setItems(languageList);
    renderTongueChips();
  }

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
        setStatus(t("reg_gps_both_checked", "Centroid aggregation needs storage permission too -- both boxes are now checked."));
        maybeCapture();
      }
    });
    storageBox.addEventListener("change", maybeCapture);

    function maybeCapture() {
      if (!storageBox.checked || captureAttempted) return;
      captureAttempted = true;
      if (!navigator.geolocation) {
        deniedReason = "unavailable";
        setStatus(t("reg_gps_unsupported", "GPS is not supported by this browser — you can continue registration normally."));
        return;
      }
      setStatus(t("reg_gps_requesting", "Requesting location permission…"));
      var settled = false;
      var timer = setTimeout(function () {
        if (settled) return;
        settled = true; deniedReason = "timeout";
        setStatus(t("reg_gps_timeout", "GPS timed out — you can continue registration normally."));
      }, 8000);
      navigator.geolocation.getCurrentPosition(
        function (pos) {
          if (settled) return;
          settled = true; clearTimeout(timer);
          capturedPosition = { lat: pos.coords.latitude, lon: pos.coords.longitude, accuracy: pos.coords.accuracy };
          setStatus(t("reg_gps_captured", "Location captured — thank you for helping build Q-Map."));
        },
        function (err) {
          if (settled) return;
          settled = true; clearTimeout(timer);
          deniedReason = (err.code === err.PERMISSION_DENIED) ? "permission_denied" : "unavailable";
          setStatus(deniedReason === "permission_denied"
            ? t("reg_gps_denied", "Location permission denied — you can continue registration normally.")
            : t("reg_gps_failed", "Could not get your location — you can continue registration normally."));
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

  // ==================== Step 4: Review ====================
  // Four compact cards, each with an Edit link back to its step, and one "Create my account".
  var MONTHS_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  function setText(id, text) { $id(id).textContent = text; }
  function niceDate(iso) {
    var p = (iso || "").split("-");
    return p.length === 3 ? parseInt(p[2], 10) + " " + MONTHS_SHORT[parseInt(p[1], 10) - 1] + " " + p[0] : "";
  }
  function niceTime(hhmm) {
    var p = (hhmm || "").split(":");
    if (p.length < 2) return "";
    var h = parseInt(p[0], 10);
    return (h % 12 || 12) + ":" + p[1] + " " + (h >= 12 ? "PM" : "AM");
  }
  function notAdded(el, text) { el.textContent = text; el.classList.add("qm-rv-muted"); }

  function renderReview() {
    var f = state.form;
    if (!state.zodiacPreview) {
      fetch("/api/zodiac/preview?dob=" + encodeURIComponent(f.dob))
        .then(function (r) { return r.json(); })
        .then(function (data) { state.zodiacPreview = data; if (state.currentStep === "review") renderReview(); })
        .catch(function () {});
    }
    var zp = state.zodiacPreview;
    var genderBtn = document.querySelector('#gender-group [data-gender="' + f.gender + '"]');
    var fullName = f.middle_name ? f.name.replace(" ", " " + f.middle_name + " ") : f.name;
    setText("rv-name", fullName + (genderBtn ? " · " + genderBtn.textContent.trim() : ""));
    setText("rv-birth", niceDate(f.dob) + " · " + (f.tobUnknown ? t("reg_time_unknown", "birth time not known") : niceTime(f.tob)));
    setText("rv-sign", zp ? (zp.age_name + " (" + zp.age_range + ") · " + t("reg_sun_in", "Sun in {s}").replace("{s}", t("zodiac.sign." + String(zp.sign).toLowerCase(), zp.sign))) : "");

    setText("rv-born", placeSummary("birth"));
    setText("rv-lives", placeSummary("present"));
    setText("rv-account", presentInSubcontinent() ? t("reg_acc_public", "Global + Public Account") : t("reg_acc_global", "Global Account"));

    setText("rv-pin", t("reg_pin_set", "PIN set ✓"));
    var emailEl = $id("rv-email"), phoneEl = $id("rv-phone");
    emailEl.classList.remove("qm-rv-muted"); phoneEl.classList.remove("qm-rv-muted");
    if (f.email) emailEl.textContent = f.email; else notAdded(emailEl, t("reg_email_not_added", "Email not added"));
    if (f.phone) phoneEl.textContent = f.phone; else notAdded(phoneEl, t("reg_phone_not_added", "Phone not added"));
    var ref = $id("rv-referral");
    ref.hidden = !(f.referredByPublicId && !hasHelper);
    ref.textContent = t("reg_referred_by_id", "Referred by {id}").replace("{id}", f.referredByPublicId || "");

    setText("rv-language", f.language || "");
    var rel = $id("field-religion");
    setText("rv-religion", rel.value ? t("reg_path_is", "Spiritual path: {p}").replace("{p}", rel.options[rel.selectedIndex].textContent.trim())
      : t("reg_path_none", "Spiritual path not answered"));

    $id("review-submit-actions").hidden = false;
    Array.prototype.forEach.call(document.querySelectorAll("#review-cards [data-edit]"), function (btn) { btn.hidden = false; });
    $id("review-error").hidden = true;
  }

  Array.prototype.forEach.call(document.querySelectorAll("#review-cards [data-edit]"), function (btn) {
    btn.addEventListener("click", function () { goToStep(btn.getAttribute("data-edit")); });
  });
  $id("review-back-btn").addEventListener("click", function () { goToStep("signin"); });

  // stopAtState: a birth place carries Zone + State only -- the server rejects anything deeper
  // (account_core.validate_birth_location, 2026-11-19).
  function buildLocationPayload(base, publicBucket, stopAtState) {
    var loc = { continent: base.continent, country: base.country };
    // A bucket left over from an earlier Sub-continent pick (the user went Back and changed the
    // country) must never ride along on a country outside the Sub-continent.
    // Outside the 10 a place stops at State (world states plan G1): zone + state only, and only
    // when the zone really belongs to this country ("DEU/N" for Germany).
    if (publicBucket && publicBucket.zone && !isSub(base.country)) {
      if (String(publicBucket.zone.id).indexOf(base.country.code + "/") === 0 && publicBucket.state) {
        loc.zone = publicBucket.zone;
        loc.state = publicBucket.state;
      }
      return loc;
    }
    if (publicBucket && publicBucket.zone && isSub(base.country)) {
      loc.zone = publicBucket.zone;
      loc.state = publicBucket.state;
      if (stopAtState) return loc;
      if (publicBucket.district) loc.district = publicBucket.district;
      if (publicBucket.tehsil) loc.tehsil = publicBucket.tehsil;
      if (publicBucket.village) loc.village = publicBucket.village;
      // Names typed under "Can't find it?": the server creates these provisional places once the
      // account exists, then stores their PROV- ids (see app.py _prepare_new_places).
      var fresh = {};
      if (state.newPlaces.tehsil) { fresh.tehsil = state.newPlaces.tehsil; delete loc.tehsil; }
      if (state.newPlaces.village) { fresh.village = state.newPlaces.village; delete loc.village; }
      if (fresh.tehsil || fresh.village) loc.new_places = fresh;
    }
    return loc;
  }

  // Native names are only for showing: the stored place is the same in every language.
  function withoutLocalNames(loc) {
    return JSON.parse(JSON.stringify(loc, function (k, v) { return k === "name_local" ? undefined : v; }));
  }

  // A random one-time key for safe retry; crypto.randomUUID where the browser has it.
  function newRequestKey() {
    try { if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID(); } catch (e) {}
    var out = "", hex = "0123456789abcdef";
    var buf = new Uint8Array(16);
    (window.crypto || window.msCrypto).getRandomValues(buf);
    for (var i = 0; i < buf.length; i++) out += hex[buf[i] >> 4] + hex[buf[i] & 15];
    return out;
  }

  var reviewSubmitBtn = $id("review-submit-btn");
  var dupDialog = $id("dup-dialog");
  function submitRegistration(confirmDuplicate) {
    var errorEl = $id("review-error");
    errorEl.hidden = true;
    var createLabel = reviewSubmitBtn.textContent;
    reviewSubmitBtn.disabled = true;
    reviewSubmitBtn.classList.add("is-busy");
    reviewSubmitBtn.textContent = t("reg_creating", "Creating your account…");

    var payload = {
      name: state.form.name, middle_name: state.form.middle_name, gender: state.form.gender, dob: state.form.dob, tob: state.form.tob,
      tob_unknown: state.form.tobUnknown,
      language: state.form.language, religion_belief: state.form.religion, email: state.form.email, phone: state.form.phone, pin: state.form.pin,
      birth_location: withoutLocalNames(buildLocationPayload(state.birthLocation, state.birthPublic, true)),
      present_location: withoutLocalNames(buildLocationPayload(state.presentLocation, state.presentPublic)),
      assisted: hasHelper,
      referred_by_public_id: hasHelper ? "" : state.form.referredByPublicId,
    };
    if (confirmDuplicate) payload.confirm_new_account_despite_duplicate = true;
    // Safe retry (registration_retry_core.py): one random key per registration, reused when Create
    // is pressed again after a dropped connection, so the server hands back the account it already
    // made instead of a duplicate error. A new key only after a definite answer from the server.
    if (!state.requestKey) { state.requestKey = newRequestKey(); saveDraft(); }
    payload.request_key = state.requestKey;

    var done = false;
    var reached = false;
    fetch("/api/auth/register", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) })
      .then(function (res) { reached = true; return res.json().then(function (body) { return { status: res.status, ok: res.ok, body: body }; }); })
      .then(function (result) {
        if (result.status === 409 && result.body.error === "duplicate_identity") {
          if (result.body.recover_url) $id("dup-recover").href = result.body.recover_url;
          if (dupDialog.showModal) dupDialog.showModal(); else dupDialog.setAttribute("open", "");
          return;
        }
        if (!result.ok) {
          state.requestKey = null;  // the server said no: the next Create is a new attempt
          throw new Error(result.body.error || t("reg_failed", "Registration failed"));
        }
        state.registeredResult = result.body;
        try { sessionStorage.removeItem(DRAFT_KEY); } catch (e) {}
        draftPaused = true;
        // GPS submission happens AFTER registration has already succeeded and the session is
        // authenticated -- never awaited. Skipped entirely for an ASSISTED registration:
        // api_auth_register() never sets session["user_id"] to the NEW member in that path (the
        // helper stays signed in as themself) -- submitting here would attribute the new member's
        // GPS observation to the HELPER's session instead, which must never happen.
        if (window.QMGpsConsent && !result.body.assisted) {
          window.QMGpsConsent.submitAfterRegistration({ village: state.presentPublic.village && state.presentPublic.village.id });
        }
        // A helper (signed in with ?assist=1, or "Someone else's" from the homepage) gets the
        // hand-over screen; someone registering their own account goes on to their Dashboard.
        if (result.body.assisted || helperMode) {
          showHandover(result.body);
          return;
        }
        // A new member goes straight to their Dashboard: the welcome, their Private ID ("Keep
        // your key") and the tour open there (static/js/welcome.js).
        // The Private ID is handed to the welcome through this tab's sessionStorage, read once
        // and deleted there; anywhere else the welcome asks for the PIN to show it.
        try { sessionStorage.setItem("qm_welcome_code", result.body.private_code); } catch (e) {}
        done = true;
        reviewSubmitBtn.textContent = t("reg_opening", "Opening your Dashboard…");
        setTimeout(function () { window.location.href = result.body.redirect || "/dashboard"; }, 150);
      })
      .catch(function (err) {
        // No answer at all (weak signal, connection dropped): the account may or may not exist yet.
        // Keep the same key, so pressing Create again brings back the same account, never a second one.
        if (!reached) {
          errorEl.textContent = t("reg_create_no_answer", "The connection dropped before Qumanity answered. Your details are still here. Check the signal and press \"Create my account\" again: if the account was already made, the same one comes back.");
        } else {
          errorEl.textContent = t("reg_create_failed", "Your account wasn't created: {e}").replace("{e}", err.message);
        }
        errorEl.hidden = false;
      })
      .then(function () {
        if (done) return;
        reviewSubmitBtn.disabled = false;
        reviewSubmitBtn.classList.remove("is-busy");
        reviewSubmitBtn.textContent = createLabel;
      });
  }
  reviewSubmitBtn.addEventListener("click", function () { submitRegistration(false); });
  $id("dup-new").addEventListener("click", function () {
    dupDialog.close ? dupDialog.close() : dupDialog.removeAttribute("open");
    submitRegistration(true);
  });

  // ---- Hand-over screen (owner, 2026-12-26) ----
  // Shows the new member's Private ID once, then "Done · register the next person": the code is
  // wiped from the page, the draft is cleared, a signed-out helper's browser is signed out of the
  // new member's account (registration signed it in), and a fresh form opens with the same
  // referrer already chosen (?ref=, still easy to change). A signed-in helper stays signed in.
  var handoverRef = "";
  var handoverSignOut = null;
  function showHandover(body) {
    // Registration signed this browser in as the new member. A signed-out helper's tablet is
    // signed out again at once, so the new account is never left open if the screen is abandoned.
    if (!hasHelper) {
      handoverSignOut = fetch("/logout", { credentials: "same-origin" }).catch(function () {});
    }
    var form = state.form || {};
    var refDigits = hasHelper ? "" : String(form.referredByPublicId || "").replace(/\D/g, "");
    handoverRef = /^\d{12}$/.test(refDigits) ? refDigits : "";
    $id("ho-name").textContent = firstNameEl.value.trim() || String(form.name || "").trim().split(" ")[0] || "";
    var village = state.presentPublic && state.presentPublic.village;
    $id("ho-place").textContent = village && village.name ? village.name : "";
    $id("ho-code").textContent = String(body.private_code || "").replace(/(\d{3})(\d{3})(\d{3})/, "$1 $2 $3");
    $id("ho-public").textContent = body.public_id ? groupDigits(body.public_id) : "";
    $id("ho-account").textContent = body.account_id || "";
    var refRow = $id("ho-ref-row");
    if (body.referred && (hasHelper || handoverRef)) {
      var who = "";
      if (handoverRef && window.QMReferrers) {
        window.QMReferrers.list().forEach(function (c) { if (c.public_id === handoverRef) who = c.name; });
      }
      $id("ho-ref").textContent = hasHelper
        ? t("reg_ho_ref_you", "+1 Qoin to you")
        : t("reg_ho_ref_to", "+1 Qoin to {who}").replace("{who}", who || groupDigits(handoverRef));
      refRow.hidden = false;
    } else {
      refRow.hidden = true;
    }
    try { sessionStorage.removeItem(DRAFT_KEY); } catch (e) {}
    draftPaused = true;   // nothing about this person is saved again
    Object.keys(screens).forEach(function (name) { screens[name].classList.remove("is-active"); });
    ["qm-steps"].forEach(function (id) { var el = $id(id); if (el) el.hidden = true; });
    Array.prototype.forEach.call(document.querySelectorAll(".qm-stepper-compact, .qm-assist-bar"), function (el) { el.hidden = true; });
    $id("reg-handover").hidden = false;
    // The Support chat bubble is hidden here so it never sits over the Done button on a phone.
    document.body.classList.add("qm-ho-open");
    window.scrollTo({ top: 0 });
    $id("ho-done").focus({ preventScroll: true });
  }
  function wipeHandoverCode() { var c = $id("ho-code"); if (c) c.textContent = ""; }
  // Leaving the page by any way (Back, a link, closing the tab) also hides the code.
  window.addEventListener("pagehide", wipeHandoverCode);
  $id("ho-done").addEventListener("click", function () {
    var btn = this;
    btn.disabled = true;
    wipeHandoverCode();
    try { sessionStorage.removeItem(DRAFT_KEY); sessionStorage.removeItem("qm_welcome_code"); } catch (e) {}
    if (hasHelper) { window.location.replace("/register?assist=1"); return; }
    var next = "/register?helper=1" + (handoverRef ? "&ref=" + handoverRef : "");
    // Make sure the sign-out started with the hand-over has finished (or try once more).
    (handoverSignOut || fetch("/logout", { credentials: "same-origin" }))
      .catch(function () { /* the next page still opens; /register works signed out */ })
      .then(function () { window.location.replace(next); });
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
    banner.textContent = t("reg_assist_banner", "You're registering this account for someone else. Your own Account ID will be their referral, and you'll stay signed in to your own account afterward.");
    var stepper = document.getElementById("qm-steps");
    if (stepper) stepper.parentNode.insertBefore(banner, stepper.nextSibling);
  }

  // ---- Homepage helper hook (UI/UX Phase 1, owner decision 9, 2026-12-26) ----
  // /register?helper=1 comes from the homepage's "Someone else's" choice: a member helping a
  // family member, neighbour or friend to join without signing in first. Their reward depends on
  // typing their own Public ID in "Referred by", so that box is marked and explained when the
  // Sign-in screen opens. /register?ref=<12 digits> fills the box (an empty box only, never over
  // something already typed). Neither applies to ?assist=1, which records the helper by itself.
  var hookParams = new URLSearchParams(location.search);
  var helperMode = !hasHelper && hookParams.get("helper") === "1";
  var refParam = hookParams.get("ref") || "";
  function applyRefParam() {
    var input = document.getElementById("field-referred-by");
    if (hasHelper || !input || !/^\d{12}$/.test(refParam) || input.value.trim()) return;
    input.value = refParam;
    saveDraft();
  }
  function showHelperHook() {
    var wrap = document.getElementById("field-referred-by-wrap");
    if (!helperMode || !wrap || wrap.hidden) return;
    wrap.classList.add("qm-f-helper");
    var note = document.getElementById("field-referred-by-helper");
    if (!note) {
      note = document.createElement("p");
      note.id = "field-referred-by-helper";
      note.className = "qm-f-helper-note";
      wrap.insertBefore(note, wrap.firstChild);
    }
    updateHelperNote();
  }
  // The note's wording follows what is on screen: tap a saved name, or type the Public ID.
  function updateHelperNote() {
    var note = document.getElementById("field-referred-by-helper");
    if (!note) return;
    var saved = window.QMReferrers && window.QMReferrers.list().length;
    if (saved) {
      note.setAttribute("data-i18n", "reg_helper_note_saved");
      note.textContent = t("reg_helper_note_saved", "Helping someone join? Tap your own name below, or type your own 12-digit Public ID, to get your referral Qoin.");
    } else {
      note.setAttribute("data-i18n", "reg_helper_note");
      note.textContent = t("reg_helper_note", "Helping someone join? Type your own 12-digit Public ID here (it is on your Q-Card) to get your referral Qoin.");
    }
  }

  // ---- Members saved on this device (owner, 2026-12-26) ----
  // People who ticked "Remember my ID on this device" when signing in on the homepage are kept by
  // static/js/qm_referrers.js (name, Public ID, Account ID -- never a Private ID or PIN). Listed
  // here so a helper registering people back to back taps their own name instead of typing their
  // Public ID every time. Typing still works; each card can be removed from this device. The server
  // checks the Public ID as it always has. Not shown for ?assist=1 (the box itself is hidden there).
  function groupDigits(pid) { return String(pid).replace(/(\d{4})(\d{4})(\d{4})/, "$1 $2 $3"); }
  function renderSavedReferrers() {
    var wrap = document.getElementById("field-referred-by-wrap");
    var input = document.getElementById("field-referred-by");
    var box = document.getElementById("field-referred-by-saved");
    var cards = window.QMReferrers ? window.QMReferrers.list() : [];
    if (!wrap || !input || wrap.hidden || hasHelper || !cards.length) { if (box) box.remove(); updateHelperNote(); return; }
    if (!box) {
      box = document.createElement("div");
      box.id = "field-referred-by-saved";
      box.className = "qm-ref-saved";
      var fieldBox = wrap.querySelector(".qm-f-box");
      wrap.insertBefore(box, fieldBox || null);
    }
    box.textContent = "";
    var title = document.createElement("p");
    title.className = "qm-ref-saved-title";
    title.setAttribute("data-i18n", "reg_ref_saved_title");
    title.textContent = t("reg_ref_saved_title", "Saved on this device: tap your own name");
    box.appendChild(title);
    var ul = document.createElement("ul");
    var current = input.value.replace(/\D/g, "");
    cards.forEach(function (c) {
      var li = document.createElement("li");
      var pick = document.createElement("button");
      pick.type = "button";
      pick.className = "qm-ref-pick";
      pick.setAttribute("aria-pressed", c.public_id === current ? "true" : "false");
      var nm = document.createElement("span"); nm.className = "qm-ref-name"; nm.textContent = c.name || groupDigits(c.public_id);
      var pid = document.createElement("span"); pid.className = "qm-ref-pid"; pid.textContent = groupDigits(c.public_id);
      pick.appendChild(nm); pick.appendChild(pid);
      if (c.account_id) {
        var acc = document.createElement("span"); acc.className = "qm-ref-acc"; acc.textContent = c.account_id;
        pick.appendChild(acc);
      }
      pick.addEventListener("click", function () {
        input.value = c.public_id;
        input.dispatchEvent(new Event("input", { bubbles: true }));
        saveDraft();
        renderSavedReferrers();
      });
      var del = document.createElement("button");
      del.type = "button";
      del.className = "qm-ref-x";
      var delLabel = t("reg_ref_saved_remove", "Remove {name} from this device").replace("{name}", c.name || groupDigits(c.public_id));
      del.setAttribute("aria-label", delLabel);
      del.title = delLabel;
      del.textContent = "×";
      del.addEventListener("click", function () {
        window.QMReferrers.remove(c.public_id);
        if (input.value.replace(/\D/g, "") === c.public_id) { input.value = ""; saveDraft(); }
        renderSavedReferrers();
      });
      li.appendChild(pick); li.appendChild(del);
      ul.appendChild(li);
    });
    box.appendChild(ul);
  }
  (function () {
    var input = document.getElementById("field-referred-by");
    if (input) input.addEventListener("input", function () {
      var current = input.value.replace(/\D/g, "");
      Array.prototype.forEach.call(document.querySelectorAll("#field-referred-by-saved .qm-ref-pick"), function (b) {
        b.setAttribute("aria-pressed", b.querySelector(".qm-ref-pid").textContent.replace(/\D/g, "") === current ? "true" : "false");
      });
    });
  })();

  // ==================== Init ====================
  function loadData() {
    function json(url) { return fetch(url).then(function (r) { if (!r.ok) throw new Error(url + " " + r.status); return r.json(); }); }
    return Promise.all([
      json("/api/world-data"),
      json("/api/subcontinent"),
      json("/api/subcontinent/districts"),
      json("/api/world-states").catch(function () { return { countries: [] }; }),
      json("/static/data/location_languages.json"),
      json("/static/data/languages.json"),
      wordsReady,   // the menus below are built with the page's words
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
      results[3].countries.forEach(function (country) {
        countryLabels[country.id] = country.labels;
        country.zones.forEach(function (zone) {
          indiaStates.zones.push(Object.assign({ country_id: country.id }, zone));
        });
      });
      locationLanguages = results[4];
      var langs = results[5];
      // "world" (28 Dec 2026, owner decision L3): every country's own languages, so a member from
      // Spain can say Spanish even before Spanish has screens.
      ["common", "indian", "subcontinent", "world"].forEach(function (group) {
        (langs[group] || []).forEach(function (l) {
          languageList.push({ id: l.name, label: l.name, local: l.native, code: l.code });
        });
      });
      initPlaces();
    });
  }

  // Put a saved draft back: Step 1 fields, both places (step by step, since each menu is filled
  // from the level above it; villages arrive from the server), the language, then the step.
  function restorePlaces(p) {
    function pickById(target, ids) {
      if (!ids) return Promise.resolve();
      var co = countryItems().filter(function (it) { return it.id === ids.country; })[0];
      if (!co) return Promise.resolve();
      pickCountry(target, co, { quiet: true, restoring: true });
      if (!ids.state) return Promise.resolve();
      var st = stateItems(co.country).filter(function (it) { return it.id === ids.state; })[0];
      if (!st) return Promise.resolve();
      pickState(target, st, { quiet: true, restoring: true });
      if (target === "birth" || !ids.district) return Promise.resolve();
      var dd = (indiaDistricts.states[st.id] || { districts: [] }).districts.filter(function (d) { return d.id === ids.district; })[0];
      if (!dd) return Promise.resolve();
      pickDistrict({ id: dd.id, label: dd.name, local: dd.name_local, district: dd });
      var np = p.newPlaces || {};
      var after = Promise.resolve();
      if (np.tehsil) {
        setCantFind("tehsil", true, true);
        $id("present-tehsil-name").value = np.tehsil; state.newPlaces.tehsil = np.tehsil;
      } else if (ids.tehsil) {
        var te = (dd.tehsils || []).filter(function (x) { return x.id === ids.tehsil; })[0];
        after = te ? pickTehsil({ id: te.id, label: te.name, local: te.name_local, tehsil: te }) : Promise.resolve();
      }
      return after.then(function () {
        if (np.village) {
          setCantFind("village", true, true);
          $id("present-village-name").value = np.village; state.newPlaces.village = np.village;
        } else if (ids.village) {
          var v = combos["present-village"];
          v.setValue(ids.village);
          if (v.value()) state.presentPublic.village = compact({ id: v.value().id, name: v.value().label, name_local: v.value().local });
        }
      });
    }
    return pickById("birth", p.birth).then(function () { return pickById("present", p.present); });
  }

  // The page's words load alongside the place data, so nothing this script writes shows in English
  // first and then changes (localization Step 4). A page in English needs no wait.
  var wordsReady = window.QM && QM.i18n && QM.i18n.ready ? QM.i18n.ready.catch(function () {}) : Promise.resolve();
  // Browsing in Odia suggests Odia: the mother tongue starts as the page's language, still changeable.
  function suggestPageLanguage() {
    var pl = pageLanguage();
    if (pl) pickLanguage(pl.id);
  }

  Promise.all([loadData(), wordsReady]).then(function () {
    var d = readDraft();
    if (!d) { clearForms(); suggestPageLanguage(); draftPaused = false; applyRefParam(); goToStep("private"); return; }
    restoreAbout(d);
    collectAbout();
    if (d.requestKey) state.requestKey = d.requestKey;  // a Create that may already have gone through
    return restorePlaces(d.places || {}).then(function () {
      if (d.language) pickLanguage(d.language); else suggestPageLanguage();
      state.form.language = d.language || $id("field-language").value || "";
      state.maxStepIndex = Math.max(STEP_ORDER.indexOf("places"), Math.min(d.maxStep || 0, STEP_ORDER.indexOf("signin")));
      var step = d.step === "review" ? "signin" : d.step;
      draftPaused = false;
      applyRefParam();
      afterPlaceChange("present", { quiet: true, restoring: true });
      goToStep(step);
      if (step === "signin" && d.step !== "places") {
        signinFormError.textContent = t("reg_pin_again_safety", "For your safety, enter your PIN again.");
        signinFormError.classList.add("is-info");   // a reminder, not an error (UI/UX pass, 26 Dec)
        signinFormError.hidden = false;
      }
    });
  }).catch(function (err) {
    console.error("Failed to load registration data", err);
    draftPaused = false;
    goToStep("private");
  });
})();
