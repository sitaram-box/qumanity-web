# CLAUDE.md — Qumanity rulebook

Every Claude session, thread and coding agent reads this file first. It holds the **rules**.
The **history** (what was built, when, and why) is in `docs/HANDOVER.md`. Do not copy history here.

If a rule here clashes with something the owner says in the current chat, the owner's words win.
Then save the change (see "Memory rules" at the end).

---

## 1. What Qumanity is

- **Qumanity**: a quantum-informed governance protocol for India's villages (~6.2 lakh villages;
  the location master holds 635,145 Indian villages as of Dec 2026). Transparent, karma-based,
  offline-first, rooted in Sanatan Dharma. Free, open source, worldwide.
- **Founder:** referred to as **"RM"** or **"the founder"** in this repository (see rule 3.6).
- **Entity:** Qumanity Lok LLP (in registration).
- **Stage:** website live at **qumanity.in**; Android app built (Expo); DPG Registry submission
  under review; SSRN white paper published (`docs/QUMANITY_WHITEPAPER.md`).
- **First ground pilot:** Puri, Odisha (Jan 2027), village 1 = Chandanpur.

## 2. Technical stack (verified in code, Dec 2026)

| Part | What it really is |
|---|---|
| Website + API | Python **Flask**, one big `app.py` plus `*_core.py` modules |
| Database | **SQLite** (`import sqlite3`), file on Railway's `/data` volume. Not PostgreSQL. |
| Migrations | `migrations/NNN_name.py`, numbered, never renumbered |
| Phone app | React Native (**Expo**), repo `qumanity-app`. The app is only a client of the website's `/api`; it must look and behave exactly like the website |
| Hosting | **Railway** (`web-production-126c3f.up.railway.app`, public address qumanity.in) |
| Money | **None.** Qoin-only economy: no rupees, no payment gateway (no Razorpay) anywhere |
| Tests | `tests/` (≈145 files). Some geography tests share `/tmp/qm_phaseC`: never run them in parallel |
| Languages | `static/locales/` holds 21: en, the 12 Indian (hi, or, bn, ur, mr, te, ta, gu, kn, ml, pa, as) and ne, si, es, fr, ar, pt, ru, de (loader `qm_i18n.js`). Which ones are ready is set by `"screens"` in `static/data/languages.json`; a member's menu = English + mother tongue + languages of birth and present place |

Repos: website `sitaram-box/qumanity-web` (local folder `~/Desktop/Qumanity_DPG`, branch `main`),
app `qumanity-app`.

## 3. Hard rules (never break these)

### 3.1 Brand (non-negotiable)
1. **Brand mantra = `राम नाम सत्य है`.** Always in Devanagari, in every language setting. It is
   **never translated**: no locale key; every element carries `lang="hi" translate="no"
   data-no-translate="true"`. In code it lives only in `brand_core.BRAND_MANTRA`.
2. The mantra is the **only** brand closing. Never write any of the three old "Jai ..."
   closing slogans listed in `brand_core.OLD_SLOGANS` (Latin or Devanagari; spelled out only
   there, so `tests/test_brand_lockup.py` can guard every other file). Member-written posts and
   real place names (e.g. "Jangal Jai Shri Devi" village) are not slogans; leave them alone.
3. **Logo = Q icon + the word "umanity"** on one row. The logo never shows ".in"
   ("qumanity.in" as a web address is fine). Word size 0.40 × Q height, gap 0.06 × Q height.
4. **Do not redraw, recolour or replace the Q icon artwork.** Use the approved files only.
5. Colours: homepage logo = red Q and red "umanity". Everywhere else (dashboard, Q-Card,
   email, letterhead, app icon) = ocean blue `#0C2D52`. On deep ocean-blue backgrounds the logo,
   text and symbols are **white**. Highlights: haldi gold `#F2B705`, kumkum `#7B1E1E`.
6. Where the mantra goes: once at the **bottom** of the homepage, in other pages' footers,
   as the closing line of emails, at the bottom of the member Q-Card. **Never on the dashboard.**
   Not under the logo.
7. Brand words stay in Latin letters in every language: Qumanity, Qoin, Q-Card, Q-Mail, Karma,
   Private ID, Public ID, PIN.
8. Guarded by `tests/test_brand_lockup.py`. Keep it passing.

### 3.2 Git and release
1. The owner **pushes from the Mac**. Claude never pushes to `main` and never force-pushes.
2. Show the diff (and screenshots for UI) **before** any commit. One commit per approved task.
3. Stage named files only. Never `git add -A` or `git add .`.
4. Do not touch unrelated uncommitted files.
5. Give Mac commands as **one copy-paste Terminal block** that works in zsh, with checks
   (hash/tree) and a **database backup first** before any deploy.
6. Large pushes from the Mac use the credential fix recorded in project memory.

### 3.3 Data and geography
1. Location IDs are permanent. No renumbering, no dedup, no "clean-up" without the owner.
2. Never machine-edit `Qumanity_Master.json` or rewrite `docs/dpg_evidence/` wholesale without
   explicit approval. Edit only the India part; the world part stays byte-identical unless the
   owner approves a world change.
3. Real revenue geography only (LGD/Census). No Lok Sabha / Vidhan Sabha units as places.
4. Duplicate merges: survivor = side with members; if both or neither, lower ID wins. Merge only
   when normalised names are identical.
5. Before any production geography apply: dry run first, check `/data` free space, keep backups.
6. Never change production data on your own. Read-only queries only unless the owner says "apply".

### 3.4 Product rules
1. **Economy:** Qoins are earned, never bought or cashed out. Karma never converts to Qoins.
2. **Four timelines** (dashboard words): निजी (Private) · व्यक्तिगत (Personal) ·
   सार्वजनिक (Public) · वैश्विक (Global). Always four, never "three". वैश्विक is its own Global
   body: the top-level timeline for Earth and all beings, not part of the other three
   (owner, 29 Dec 2026).
3. **Private ID** = 9 digits: country digit (1 = India) + DDMMYYYY of birth reversed; people who
   share a birthday get the next lower number (`id_generator.generate_dob_id`). **Public ID** =
   permanent 12-digit `users.public_id_12` (Q-Card).
4. **Collective Board elevation:** voting window 7 days at village, +1 day per level, 14 days at
   Earth (`board_core.WINDOW_DAYS`); score needed to rise grows ×10 per level
   (`board_core.THRESHOLD`).
5. **Village council elections** start automatically at **120 real (non-demo) members**, every
   village, India or abroad; only Admin/Founder can change this.
6. **Age ladder:** under 18 view-only (no voting, posting, premium or business); 18-24 Board
   + Q-Punch vote; 25-60 may stand for election; 61+ vote only. Age groups: Balak 0-24,
   Yuvak 25-49, Varishth 50-75, Vridh 76+. "Mentor" is only a council post.
7. Panch Mahabhuta (Akasha, Vayu, Agni, Jal, Prithvi) map to location data; every place from
   village to Earth is a living पुरी. Karma is recorded individually (Private/Personal) and
   collectively (Public/Global). All beings count: trees, animals, Gau Seva, Gau Raksha.
8. Privacy: fewer than 5 people = show "<5"; public counts rounded to the nearest 5;
   hidden members show as "Private member".
9. Q-Map is hidden for now (`QM_QMAP_ENABLED` off). Post-quantum security work is on hold.

### 3.5 Language
1. Write each language **natively**, in simple, natural sentences a native speaker enjoys. Do not
   translate English word for word.
2. Formal letters to spiritual or Indian cultural institutions: respectful, Sanskritised Hindi,
   no needless English.
3. The owner reads Hindi and English only. For other languages, Claude decides and checks the
   wording itself and says what it chose. Do not ask the owner language questions.
4. A new interface key must be written in every ready language before it ships
   (`scripts/i18n_extract.py`, then `--check`). The Back Office stays in the 13 original languages.

### 3.6 Privacy of the founder
Never show the founder's real name on the website, in the app, on prints or in public files
(this repository included). Use "Qumanity", or "RM" where a person is needed.

## 4. How to work with the owner

- Solo founder, not a professional coder. Explain changes in plain words; say what it means
  for users.
- No team, no budget: suggest free or low-cost options first. No paid API keys.
- Plan first for large or structural changes; **ask before** them.
- Small, obvious decisions: decide with obvious logic, then say what you chose.
- Review every screen on phone, **tablet (8-11 inch, both ways)** and desktop.
- The owner tests on the live site (qumanity.in), not on the Mac.

## 5. Memory rules

1. Before starting a task, check this file, `docs/HANDOVER.md` and the Claude project memory
   for existing rules or logic on the same subject.
2. When the owner corrects a decision or gives new context, save it to **project memory** in the
   same turn (or remind the owner to save it). If it is a lasting rule, also propose a line for
   this file in the next docs commit.
3. `CLAUDE.md` = rulebook (short, current). `docs/HANDOVER.md` = history log (append only, dated).
   Do not duplicate between them.
4. Never delete a rule here unless the owner says so. When a rule changes, replace it and note the
   date in HANDOVER.

## 6. Where things are

- `docs/HANDOVER.md` — full history (§0 is the reading map). Append a dated section; never rewrite.
- `docs/ARCHITECTURE.md`, `docs/DATA_MODEL.md`, `docs/API.md`, `docs/INSTALL.md` — reference.
- `brand_core.py`, `templates/partials/_brand_lockup.html`, `static/css/brand_lockup.css` — brand.
- `board_core.py` (Board), `election_core.py` (Q-Punch), `id_generator.py` (IDs),
  `location_history_core.py` (geography crosswalk).
