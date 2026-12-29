# Qumanity — Project Handover

**Refreshed 2 November 2026**, as the final documentation consolidation at the end of the current
website feature-development phase, before the project moves on to the phone application
(`qumanity-app`). This is a full rewrite, not an appended note — the prior version (last touched
25 October 2026) was reorganised and most of it rewritten so a new developer can understand the
*current* system without needing old chat transcripts. Historical architectural decisions and
"gotchas" that remain true were kept; stale claims were corrected or removed and are called out
explicitly where correcting them matters.

This is a snapshot, not a replacement for the detailed design docs already in this folder (linked
throughout). It will go stale as the code moves — treat it as a map, not a permanent source of
truth for exact current state. Where a figure in this document was taken from a fresh, live check
in this session, that is stated; where it is carried over from an earlier pass, that is stated too.

---

## 0. Reading map for a new conversation (A–J)

**Added 2026-11-09, final handover pass before the Phone App phase.** If you are a new chat
picking this project up cold, read this section first — each letter below either states the fact
directly or points at the exact numbered section with the full, source-cited detail. Do not
reconstruct project history from earlier chat transcripts; everything load-bearing is here or in
the section it points to.

**A. Project overview.** Qumanity is a free, worldwide, open-source civic platform: one
permanent identity per person (9-digit Private ID + 5-character PIN), a nested Space/Time/
Consciousness record from Village to Earth, village-level elections (Q-Punch), a Collective
Board where posts rise by vote, an internal Qoin economy earned through civic activity (never
purchased), Family Tree, Qmail (internal-only messaging), and a Q-Map. No government, company,
or outside body operates it; one founder does, with the Admin Panel as the only privileged role.
The website (`Qumanity_DPG`) is the single backend and business-logic source; the phone app
(`Qumanity_App`) is a client of its `/api` routes, nothing more — see §G below and §15.

**B. Current website status.** Production: `https://web-production-126c3f.up.railway.app`,
branch `main`. Latest known deployed/pushed commit at the time of this handover pass:
`a3afcb4a161f981c073760ef01ac01cca28ab2f8` (*24 December 2026: `main` is `d1df7ef` plus the launch stack; §24 records the
India geography work of 14–21 December 2026*) (§14 has the full commit history and the exact
verification evidence — don't assume this is still `HEAD` without re-checking `git log`/
`git ls-remote`, since further approved work may have landed after this pass). Major implemented
features: identity/registration (Public + Global Account, §9.3), Family Tree (§8,
`12_family_tree_evidence.md`), Collective Boards, Q-Punch elections (§9.2), Qoins/Karma, Qmail,
Q-Map, the Referral Engine (`13_referral_engine_evidence.md`), Admin Panel, 13-language interface.
Known limitations: §13. Entry points: `/`, `/register`, `/login`, `/dashboard`, `/about`,
`/future` (§E), `/qmap`, `/qmail`.

**C. Core architecture.** Flask + SQLite, one module per subsystem at the repository root — full
module map in `docs/ARCHITECTURE.md` (§2 below links it). API convention: session cookie for the
website, `Authorization: Bearer <token>` for the app (`client: "app"` on login/register), both
converging on the same route handlers. Identity/account architecture, geography hierarchy, Global
Account, Family Tree, Referral Engine, Collective Boards/Q-Punch, Qoins/Karma, Qmail/notifications,
Q-Map, and privacy/security/consent rules are each covered in their own section below (§4, §6, §9,
§8, §12) and/or their own `dpg_evidence/*_evidence.md` supplement — only what's been verified
against current code is stated as fact anywhere in this document.

**D. Geography and provisional locations.** §4 and §6 have the full detail: the authoritative
source is `Qumanity_Master.json` (outside this repo, on the owner's machine), stable dotted IDs,
the provisional-location crowdsourcing system (24-user activation threshold), GPS consent. **Known
geographical data-quality issue, deferred by explicit owner decision (2026-11-09): two tehsils
both named "Tri Nagar" under district "Chandni Chowk" (`CS.DL.7.4`, 12 villages, and `CS.DL.7.14`,
23 villages) are different, real administrative units that happen to share a display name — not a
duplicate record. Both are retained unchanged; this is a known naming/data-quality issue, not a
launch blocker, and is closed for this development phase.** *Superseded 15 December 2026: Phase B
merged the two Tri Nagar tehsils (`CS.DL.7.14` → `CS.DL.7.4`, with crosswalk rows), and the Ganesh
Pura duplicate was fixed (`CS.DL.7.4.C` → `CS.DL.7.14.12`). See §24.* Navi Mumbai (Ghansoli, Vashi, Nerul,
and 11 other nodes) is fully present in the master data, derived data, database, and registration
API — confirmed live on production 2026-11-09, no further action needed.

**E. Explore the Future.** `/future` (`templates/future.html` + `static/js/future.js` +
`static/css/future.css`) — a persistent Three.js + GSAP scroll-driven narrative, expanded
2026-11-09 from 4 to 8 scenes (2026 fragmentation → unequal access → the Qumanity Tree →
connected communities → civic participation → shared ecological responsibility → 2126 → the
CTA). Engine unchanged from its original build; new scenes reuse the same primitives (crack
lines, geodesic arcs, point sprites, GSAP tweens) — no new dependency, no new rendering
technique. WebGL-capability check with a CSS/SVG fallback; `prefers-reduced-motion` respected;
mobile reduces point/segment counts. Reachable only via a homepage hero CTA and an About-page hero
CTA (§5/§6 below) — intentionally not a top-nav item. To add a scene: add a `.qmf-scene` section
in `future.html`, a progress dot, and one more index's worth of entries in `future.js`'s
per-scene state arrays (`CAMERA_POS`, `CRACK_OPACITY`, etc.) — the pattern is table-driven
specifically so this doesn't require touching `play()`/`focus()`'s own logic.

**F. DPG evidence.** `docs/dpg_evidence/` (11 numbered indicator documents + `API.md`/
`ARCHITECTURE.md`/`DATA_MODEL.md` copies + 4 feature supplements). Reconciled 2026-11-09: Family
Tree and Referral Engine were found to already be well-documented (not missing, as an earlier,
now-superseded research pass had claimed); Resend-vs-SMTP corrected in 4 files; the
election-test-scheduler's status corrected from "planned" to "implemented"; a new
`15_global_account_evidence.md` added. See §10 for the full account, including what was
deliberately **not** touched (frozen, no DPG resubmission implied by any of this).

**G. Phone App integration contract.** Full detail in §15. In short: the app must reuse the
website's identity (Private ID + PIN), its server-derived Global/Public account classification
(`GET /api/me`'s `is_global_account`), its geography IDs, its GPS-consent model, and its Q-Punch
eligibility rules — never reinvent any of these independently. `docs/phone_app_api.md` (identical
copy in both repos) is the living, lower-level API-contract reference; this document does not
duplicate its route tables.

**H. Phone App development status — verified live this session, not assumed.** Repository:
`~/Desktop/Qumanity_App` (`qumanity-app` on GitHub), branch `main`. **Actual current HEAD,
checked via `git log`/`git status` on 2026-11-09: `40b854d4d34312a1143c6cdb8402df2dc9177984`**
("feat(mobile): synchronize phone app with latest website backend") — working tree clean, no
uncommitted changes. This is a separate chat's own work, already landed: it syncs the app with
the website's Global Account release (`af01272`) — the 5-character PIN rule, Global members'
account-ID requests outside the Sub-continent, Qmail reply counts on notifications, and own-post
voting checks — and its own commit message records its cross-repo checker result (166 passed, 0
failed, against a local database copy; production not independently verified by that commit) and
one known, explicitly flagged issue it did **not** fix: a retired account's existing app token
remains valid against production today. *Correction, 2026-11-11: this is now fully resolved. The
website-side fix is committed (`e045cf1`), deployed, and — as of 2026-11-11 — directly verified
against a real retired production account: a retired account's old bearer token now returns HTTP
401, and its old browser session is now treated as anonymous. See
`## Retired-Account Authentication Security — November 2026` below for the full verification
record.* **Do not assume any app commit hash from an earlier conversation is still current** — the
Phone App Chat may have continued past this point; re-check `git log` there before planning new
work.

**I. Development and release safeguards.** §12 (privacy/security/consent) and §14 (git rules) are
the canonical sources. Headline rules: no `git add -A`/`git add .`; stage named files only; never
force-push; one commit per approved task; `docs/dpg_evidence/` is reconciled narrowly, never
silently rewritten wholesale; `Qumanity_Master.json` and its derived files are never
machine-edited without an explicit, separately-authorized task; the retired-account work and any
other unrelated uncommitted change in this repo is preserved exactly as found until its own owner
authorizes it.

**J. Next steps for the Phone App Chat.** Given §H above, the most useful next step is likely to
continue from `40b854d` in `Qumanity_App` directly (re-verify its own test/checker status fresh,
don't assume it's still accurate), with one carry-over item from the website side to keep in mind:
the deferred Tri Nagar naming issue (§D) needs no app-side handling, it's a data-display nuance
only. The retired-account token-invalidation gap that commit flagged is now fully fixed, deployed,
and production-verified (`## Retired-Account Authentication Security — November 2026` below) — no
further action needed on it from the Phone App side. No website blocker is currently known.

**K. December 2026 changes (added 2026-12-04).** §23 covers the Back Office (`/office`,
`staff_core.py`, `office_core.py`), Search & Explore (`search_core.py`, `/explore/<id>`), the
profile add-vs-change rule (`PC-` tickets), the compact Family Tree and Link Member, onboarding
(tour, checklist, 9-Qoin bonus) and the new dashboard shell. Before any phone-app work, read §23.7
and `docs/PHONE_APP_MIGRATION_PLAN.md`: several items in §15 below predate those changes.

---

## 1. Project overview and current phase

Qumanity (**Quantum + Humanity**) is a civic participation platform organised around **eight
nested geography levels** — Village, Tehsil, District, State, Zone, Country, Continent, Earth (see
§4). Each level has a Collective Board where residents post and vote, and (where elections have
actually reached that level — currently village only, piloted in one location) a council elected
through zodiac-sign cycles. Members get a verified identity (a 9-digit Private ID + 5-character
PIN, no email required), a Qoin wallet earned through civic service, and a Karma score that is
never convertible to Qoins.

**Current phase**: this document marks the end of the current **website feature-development
phase** (`qumanity-web`, this repository). The next phase is the **phone application**
(`qumanity-app`), which must integrate with the backend documented here rather than redefining
identity, geography, consent, or location IDs on its own — see §15.

**Repository state at this handover** (verified fresh, not carried over; **superseded by §14**,
which reflects this document's current, later `HEAD` — `main` has moved on since the paragraph
below was written, and §14 is the authoritative current release state, not this one):
- Branch `main`. Local `HEAD` and `origin/main` both at **`6b8e5b5`** — `feat: add Q-Map Leaflet
  rendering with OSM pilot data` — confirmed identical by `git fetch` + `git rev-parse` in this
  session, i.e. this is genuinely the tip of `main`, not an assumption carried over from an older
  note.
- **Fresh regression run, this session: 1,380 checks across 30 test files, 0 failures.** This
  supersedes the previously reported "1,378 across 30 files" figure — `tests/test_qmap.py` alone
  has 33 checks, not 31, and the other 29 files' counts were re-confirmed unchanged. See §11 for
  the full per-file table and how to reproduce it.
- The working tree also carries **pre-existing, unrelated uncommitted changes** from other,
  independently-scoped work (`db.py`, several `folder_export/Earth/*.json` mirror files,
  `tests/test_post_kinds.py`, and a number of untracked location-data scripts, `Poems/` content
  staging, and research docs). None of these were touched, staged, or committed by this
  documentation pass — see §14.

---

## 2. Technology stack and repository structure

- **Backend**: Python 3, **Flask**, **SQLite**. Business logic lives in modular `*_core.py` files
  at the repo root (e.g. `wallet_core.py`, `family_core.py`, `osm_proximity_core.py`), each with
  its own `SCHEMA` string and `ensure_tables(conn)`. `app.py` holds every page route, every
  `/api` route, startup wiring, and session/auth — it is large and central by design, not an
  oversight.
- **Frontend**: server-rendered **Jinja templates** (`templates/`), plain JavaScript
  (`static/js/`), plain CSS (`static/css/`). No front-end framework, no build step. The only
  third-party JS libraries in the project are **Leaflet** (maps) and **three.js** (the homepage
  globe), both loaded via pinned-version CDN `<script>` tags — the precedent for how any future
  library would be added, should one genuinely be needed.
- **Astronomy** (zodiac cycles, Kundali) is computed locally via `pyswisseph`'s built-in Moshier
  ephemeris — no external service, no data files to maintain.
- **Email**: Resend's HTTPS API (`email_core.py`) — not SMTP. (An earlier DPG evidence document
  still described SMTP; this is one of the stale claims corrected in §10.)
- **One backend serves both this website and the phone app** through the same `/api` routes — the
  app authenticates with a signed bearer token, the website with a signed session cookie, and a
  valid token is treated exactly like a session.
- Full architecture detail: `docs/ARCHITECTURE.md`. Every route: `docs/API.md`. Every table:
  `docs/DATA_MODEL.md`. **These three files are known to have drifted behind the actual code** as
  of this handover (confirmed in `docs/audit_dpg_unfinished_features_2026_11.md`, an untracked,
  not-yet-authorized research document from 2026-11-01) — do not treat their route/table counts as
  current without re-checking. Updating them is listed as unresolved work in §13.

### Repository structure (top level, relevant to this phase)

```
app.py                     All routes, session/auth, startup wiring
db.py                      SQLite connection handling (DB_PATH binds at import time)
*_core.py                  One module per subsystem's business logic + schema
migrations/                NNN_description.{sql,py}, applied by tools/run_migrations.py
templates/                 Jinja templates, one per page (no shared layout)
static/css/, static/js/    Plain CSS/JS, one file per page/feature, no bundler
static/data/               Geography master data and derived datasets (see §4)
tests/                     Standalone PASS/FAIL scripts, one per subsystem (see §11)
docs/                      This handover, status tracker, whitepaper, and ~70 other design docs
docs/dpg_evidence/         The DPG Standard evidence pack (see §10)
scripts/                   One-off data-maintenance and research scripts
Poems/                     Marquee religious-text content files (see §9)
```

---

## 3. Application architecture

- **Migrations**: `migrations/NNN_description.{sql,py}`, applied by `tools/run_migrations.py`,
  tracked in a `migrations` table. `app.py`'s `ensure_database_ready()` runs the base schema, each
  module's own tables, and every migration on every boot — no manual step. **Current range: 001–003,
  007–035** (verified by listing `migrations/` fresh this session; 035 is `osm_proximity.py`, the
  most recent).
- **Table count**: **96 tables on boot**, counted fresh this session against a freshly-migrated
  throwaway database (not estimated from an older doc — the previous handover's "74 on boot" figure
  is stale and superseded). A small number of additional tables are created on first use rather
  than on boot (e.g. `chat_read_state`, `election_cycle_config`) — not recounted individually this
  pass. Full list with purposes: `docs/DATA_MODEL.md` (itself drifted — see §2).
- **Scheduler jobs** (APScheduler, `BackgroundScheduler`): daily folder sync, daily lunar-pipeline
  tick, the Post Testing cycle's monthly post/weekly vote jobs, the election-test daily tick
  (`election_test_scheduler.py`), and the provisional-location reconciliation job
  (`provisional_location_core.init_scheduler`). `QM_DISABLE_SCHEDULER` turns all of them off —
  used in every test run.
- **The membership rule that matters most**: a user counts toward the total members of exactly one
  location — their **present residence** (`users.present_location_json`), set only by an explicit,
  user-initiated action, never GPS/IP/a scheduled job. `location_elements.total_users` is
  present-location-keyed. `location_elements.birth_users` is separate, metadata-only — never
  counted toward membership, voting, or participation. This rule is also the input to Q-Punch
  address generation (§9) and to the provisional-location activation threshold (§6) — a location's
  real member count is the single source every subsystem that counts "who lives here" depends on.

---

## 4. Geography hierarchy and master data

Eight nested levels, in order: **Village → Tehsil → District → State → Zone → Country → Continent
→ Earth.** Every member, post, council seat, and governance mechanism in the project is scoped to
one of these levels — **except** a Global Account (§9.3), whose Present Location deliberately
stops at Country; this is intentional, not a data gap, and every reader of
`present_location_json` in this codebase already handles a missing Village/Tehsil/District/
State/Zone gracefully (`.get(level) or {}` throughout).

- **Canonical source**: `Qumanity_Master.json`, a non-git-tracked file on the owner's own machine
  (outside this repository, under `~/Desktop/0_Earth/`). It is the authoritative geography source
  — not a script-generated artifact — and derived datasets (`static/data/subcontinent_districts.json`,
  `static/data/india_districts_tehsils.json`, the `india_villages` table) are read-only reflections
  of it for the application to query quickly.
- **Geography IDs are stable, load-bearing identifiers** — dotted codes like `CS.DL.3.4.1A`. **No
  renumbering, reparenting, or deduplication without an approved migration and crosswalk.** This is
  a hard rule, not a style preference: these IDs are embedded in `users.present_location_json`,
  `users.birth_location_json`, board posts, council addresses, and more. A proposed
  `location_id_history` crosswalk table schema exists (`docs/location_id_crosswalk_schema.md`) but
  is **not built and not populated** — schema only.
- `Qumanity_Master.json` **is** authored by in-repository, one-off scripts
  (`scripts/add_navi_mumbai_locations.py`, `scripts/add_ganesh_pura_tri_nagar.py`, and similar),
  each with its own backup-then-write convention — this corrects an earlier documentation claim
  that no script in the repository writes to it.
- **India location deduplication remains proposal-only.** A full national audit
  (`scripts/audit_all_india_duplicates.py`) found **74 Tehsil-level and 15 Village-level duplicate
  groups nationally, 0 at State/District level**, across all 37 States/UTs. One pair (Bawana,
  `CS.DL.3.4`/`CS.DL.3.E`) has been resolved **only in the two derived JSON files**, not in
  `Qumanity_Master.json` itself — this was a narrow pilot correction, not a nationwide
  deduplication. `docs/india_dedup_migration_plan.md` is explicitly marked **AWAITING APPROVAL —
  DO NOT EXECUTE**. At least one open case (Tri Nagar) has real user references on both candidate
  survivor IDs, so the remaining groups cannot all be resolved the same way Bawana was. **No
  further deduplication is authorized.**
  *Superseded 15–21 December 2026: done by other means. India Geography Phases B–D retired the
  duplicates through the location ID crosswalk (`location_id_history`), so no ID is lost. The old
  plan is not executed. See §24.*
- `~/Desktop/0_Earth/` and its archived materials (`~/Desktop/0_Earth_Archive/`) have established
  preservation constraints — the live tree must never be restructured or deleted without being
  asked, and no filesystem changes were made to it during this documentation pass.
- `scripts/edit_master_location.py` is a safe, tested, but **uncommitted** single-record
  add/rename/remove tool (hex-suffix ID validation, duplicate prevention, a full 16-table reference
  audit before any removal, backup + SHA-256 + atomic write). It is a tool for making one
  controlled edit at a time, not a bulk deduplication mechanism.
- **Zones and States for every other country (29 Dec 2026, owner approved plan G0–G8).** Outside
  the 10 Sub-continent countries the master held Country only. `scripts/build_world_states.py`
  (ISO 3166-2 first-level lists from `pycountry`, names and points from Natural Earth admin-1,
  public domain, hand fixes in `scripts/world_states_overrides.json`) builds
  `static/data/world_states.json`: 216 countries, 742 zones, 3,038 states. Each country's states
  are grouped into North/East/West/South zones (a 5th "Central" only for the 9 countries of at
  least 2 million km² and 10 states; a one-state country has one "Central" zone). IDs: zone
  `<ISO3>/N|E|W|S|C`, state `<ISO3>.<ISO 3166-2 ending>` (or `.<n>`), so they never clash with
  India's dotted codes or ISO2 letters that India's zones use (ES, SS, WS). The zones are
  Qumanity's own grouping, not an official one. The master gets the same Zones through
  `edit_master_location.py world-batch --ops <file>` (`scripts/world_zones_splice.py`): it
  splices bytes only inside the changed countries, refuses the 10 countries, any ID already in the
  master or in `location_id_history`, and proves India and every neighbour stay byte-identical;
  dry run by default, `--apply --approved-by --evidence` writes a backup and a log. The 9
  neighbours keep their one pass-through zone until a later, separate step. Readers:
  `account_core.zone_state_countries()` merges `subcontinent_states.json` and `world_states.json`
  for geography, account and search code.
  - *Counts.* The master has 229 countries: the 10 Sub-continent countries + these 216 + 3
    repeated rows that get no states (Azerbaijan and Cyprus are listed under Asia and Europe;
    states go under the Asia row; "Bonaire, Saba" `O_NA_SAB` repeats Bonaire). Every one of the
    216 has at least one state: the 28 with no ISO 3166-2 subdivisions (Monaco, Vatican, Aruba,
    Bermuda, Guam ...) have one state, the whole country, in one Central zone.
  - *Central zone* (area >= 2 million km² and >= 10 states): Russia, China, USA, Canada, Brazil,
    Kazakhstan, Algeria, DR Congo, Argentina.
  - *Lists for review:* `docs/world_states/states_by_zone.csv` (Country / Zone / State, ISO code,
    name source, zone set by hand) and `docs/world_states/country_summary.csv` (one row per
    country, `central_zone` column).
  - *Boards abroad:* only residents (present location in that Zone/State) vote there, as on every
    board (`board_core._is_resident`); paid posting on foreign Zone/State boards is closed for now
    (`board_core.pay_post_open`, plan G1b). Non-residents (heritage or paid view) are view-only.
  - *Deferred data update:* Vietnam merged its 63 provinces into 34 on 1 July 2025; ISO 3166-2
    still lists the 63, and so does this file, until ISO publishes the new list.

---

## 5. Main application modules and their implementation status

Status as verified in this session (git state + direct code inspection), not carried over from an
older summary.

| Module | Status | Notes |
|---|---|---|
| Collective Board (post/vote/escalation) | ✅ Implemented | `board_core.py` |
| Citizen Reports | ✅ Implemented | 10-day SLA, `docs/reports_design.md` |
| Zodiac Council elections | 🟡 Piloted, one village | Rohini Sector 24 only; see §9 |
| Karma | ✅ Implemented | Never convertible to Qoins, by design |
| Qoins wallet | ✅ Implemented | Payments fully removed; `qoin_core.py` |
| Qmail (internal messaging) | ✅ Implemented | Retention/delete-on-request still pending |
| Q-Punch council addresses | ✅ Implemented, village-only reachable | See §9 |
| Admin Panel | ✅ Implemented | Council-scoped queue |
| Referral engine (registration attribution + bonus) | ✅ Implemented | Distinct from the separate, unfinished board-level referrer-code system — see `docs/dpg_evidence/13_referral_engine_evidence.md` |
| Family Tree (Nuclear Family Node model + cascade + grandparent backfill) | ✅ Implemented & committed | See §8 |
| Dashboard (multi-view layout, Stats Modal) | ✅ Implemented | Not touched by this documentation pass |
| Multi-religion Marquee | ✅ Infrastructure implemented; content partially rights-cleared | See §9 |
| Provisional Locations (crowdsourced location MVP) | ✅ Implemented | See §6 |
| OSM Proximity (backend) | ✅ Implemented | See §6 |
| Q-Map (public map UI) | ✅ Implemented & committed, `6b8e5b5` | See §7 |
| Global Account (worldwide registration outside the 10 Public Account countries) | ✅ Implemented, tested, **committed and pushed to `origin/main`** (`a7d43a7`/`a157d7a`) | See §9.3 |
| Perception Calculator | ✅ Implemented | 10 countries + an India zone, no State-level |
| Notifications | ✅ Implemented, read-time aggregation only | `notify_core.py` synthesizes notifications by querying existing unread-message/reply state — there is no durable, independently-written notification log |
| Report / Block member | ✅ Built 24 Dec 2026 (P0-2, migration 071) | Report on board posts, comments, Qmail and profiles goes to a Mentor queue; a block hides the blocked member's board content, Qmail and chat; the reporter is visible to staff only |
| Privacy Policy / Terms of Service pages | ✅ Published at `/privacy` and `/terms` since `8951636` (11 Nov 2026) | Content brought up to date 24 Dec 2026 (P0-5): fixed "Last updated" date, staff access by role, Report/Block, Your data; open to every person of any age, one account per person |
| "Export my data" / "Delete my account" | ✅ Built 24 Dec 2026 (P0-3, migration 072) | `GET /api/me/export`; delete own Qmail copies (purged after 90 days); ask to erase the account, reviewed by a Mentor, anonymised as "Former member" |

---

## 6. Provisional Locations and the Crowdsourced Location System

**Why it exists**: a member registering their birth or present location may find their real
Village or Tehsil missing from the verified directory (`static/data/subcontinent_districts.json`
and India's deeper tiers). Provisional Locations are a controlled fallback so that member can still
register, without inventing a fake verified ID or forcing a manual geography edit before they can
sign up.

**Module**: `provisional_location_core.py` (~700 lines), migration `034_provisional_locations.py`,
tests `tests/test_provisional_locations.py` (76 checks, confirmed current). The module's own
docstring describes three strictly separate data layers:

1. **Layer A, the VERIFIED directory** — `static/data/subcontinent_districts.json` /
   `india_districts_tehsils.json` / the `india_villages` table. Read-only here; the canonical
   Master JSON is never written to by this subsystem.
2. **Layer B, PROVISIONAL submissions** — `provisional_locations`, `provisional_location_members`,
   `location_submission_events`.
3. **Layer C, GPS observations** — `user_location_observations`, `location_centroid_observations`.

A provisional location's id is never a verified-style dotted code — it is always exposed as the
string `"PROV-<row id>"` wherever it needs to sit inside `present_location_json`, so the rest of
the app's location-reading code keeps working unmodified.

### The four distinct concepts, defined precisely

- **A user GPS observation** (`user_location_observations` row): one consented or declined capture
  of a member's device coordinates at one point in time, with its own `status`
  (`pending`/`accepted`/`rejected_outlier`/`denied`/`unavailable`/`withdrawn`). Only `accepted`
  rows ever carry a real, non-null coordinate.
- **An OSM feature match** (`user_osm_proximity` row, written by `osm_proximity_core.py`, §6
  continued below): a link between one *accepted* GPS observation and a nearby real-world OSM
  feature (road/building/POI) found within 200 metres — entirely independent of whether that
  observation is also tied to a provisional location.
- **A provisional location** (`provisional_locations` row): a candidate Village or Tehsil the
  verified directory does not yet contain, with a `status` lifecycle
  (`provisional → eligible_for_activation/pending_review → active`, or `rejected`/`merged`/`inactive`)
  and a count of qualifying present-resident members.
- **A canonical Qumanity location**: a row that exists in `Qumanity_Master.json` with a real,
  stable dotted ID (e.g. `CS.DL.3.4.1A`) — the only kind of location ID the rest of the platform
  (board posts, council addresses, Q-Punch, member counts) ultimately depends on being stable.

### What the "24-user threshold" actually does

`activation_threshold()` (`provisional_location_core.py:151`) returns the value of
`QM_PROVISIONAL_LOCATION_THRESHOLD`, defaulting to **24** qualifying present-resident members (a
"qualifying" member is a real, non-demo, non-removed account — `is_qualifying_user()`).

Once a provisional location's live qualifying-member count reaches this threshold,
**`evaluate_activation()`** (`provisional_location_core.py:462`) — the single, controlled place
that is ever allowed to set `status = 'active'` — runs two further checks before promoting it:

1. A **village** whose parent is itself only a provisional (not-yet-active) tehsil is held at
   `pending_review` rather than activated, so a village can never outrun its own tehsil.
2. A **duplicate check**: if another provisional location with the same normalized name under the
   same parent is already `active`, this one is held at `pending_review` instead (it should have
   been merged, not independently promoted).

If both checks pass, the row is updated to `status = 'active'`. **This is an automatic promotion
within the provisional-location system itself — it is explicitly NOT a promotion into the
canonical `Qumanity_Master.json` geography.** The schema's own `activated_as_verified_id` column
exists for a future manual step that would assign a real, stable, canonical ID once/if a
provisional location is folded into the authoritative master file — **no code anywhere currently
writes that column**. This separation is itself the control that prevents a provisional location
from silently becoming authoritative: reaching 24 members makes a location real and usable
*within the provisional system*, never an automatic edit to the canonical geography file.

`reconcile_all()` is the background half of this (a scheduled job, disabled under
`QM_DISABLE_SCHEDULER`) — it re-evaluates every non-terminal provisional location in bounded
batches, catching anything a single registration's immediate check might have missed.

**Relationship to OSM proximity**: GPS observations (`user_location_observations`) are shared
infrastructure between the provisional-location system and `osm_proximity_core.py`. Consent fields
on each observation (`consent_internal_storage`, `consent_centroid_aggregation`,
`consent_external_overpass_lookup`) gate what each subsystem is allowed to do with it
independently — a location-fallback submission does not automatically authorize an OSM proximity
lookup, and vice versa.

---

## 7. Location and mapping architecture

### 7.1 OSM Proximity (backend)

**Purpose**: link a consenting member's own accepted GPS observation to nearby real-world OSM
features (roads, buildings, points of interest such as hospitals), entirely server-side, with no
raw coordinates ever exposed in a public response.

- `osm_http_core.py` — the shared, rate-limited Overpass HTTP layer (backoff, User-Agent,
  `Retry-After` handling), reused (not duplicated) from the earlier `scripts/
  fetch_north_west_delhi_osm.py` pilot script.
- `osm_proximity_core.py` — schema (`osm_proximity_jobs`, `osm_feature_cache`,
  `user_osm_proximity`), consent-gated job enqueueing, the proximity-matching worker, withdrawal,
  and `get_user_nearby()` (the function that ultimately serves Q-Map's own data).
- `osm_proximity_worker.py` — a standalone CLI that claims pending jobs and processes them against
  the live Overpass API, in small batches with real throttling. **This worker is the only part of
  the whole OSM-proximity/Q-Map feature set that ever makes a live Overpass request.** It runs as
  its own scheduled/manual process, never inline with a user-facing request.
- **200-metre radius**: a matched feature must be within 200 metres of the accepted observation's
  coordinate (`_nearest_distance_meters()`), node- or way-geometry aware.
- **Fresh, re-confirmed consent required**: `provisional_location_core.CONSENT_VERSION` was bumped
  specifically so this feature never retroactively queries an observation accepted under an older
  consent wording — a stale "when this service becomes available" consent is never silently
  treated as covering a live Overpass lookup.
- **`GET /api/qmap/user-nearby/<user_id>`** (`@login_required`): `session.get("user_id") !=
  user_id → 403`. A member can only ever read their own proximity data; this is the real
  authorization boundary, independently re-verified by `tests/test_osm_proximity.py` and again by
  `tests/test_qmap.py`.
- **Raw GPS coordinates are never returned** by `get_user_nearby()` — only `osm_type`, `osm_id`,
  `category`, `distance_meters`, a safe tag subset, and attribution. This is a deliberate
  privacy-by-design choice, confirmed directly in the function's own code and by a dedicated test
  assertion that no response key is ever `lat`/`lon`/`latitude`/`longitude`.
- **Rate limiting / safeguards**: Overpass's own 429 responses are honored via `Retry-After`
  backoff in `osm_http_core.post_overpass()`; the worker processes small batches, never a burst.
  **Known, flagged operational risk**: querying the public Overpass API per user at production
  scale risks violating its fair-use policy — this should be revisited (possibly a self-hosted
  mirror) before this becomes a volume feature; not yet addressed.
- **Stored proximity results vs. live querying**: `user_osm_proximity` rows are the *stored*,
  already-matched result of a worker run. Nothing in the Q-Map page or its API ever triggers a new
  live Overpass query — see §7.2.

### 7.2 Q-Map (the public map UI) — ✅ Implemented & committed, `6b8e5b5`

**Route**: `GET /qmap` — public, no login required for the base pilot map. Files:
`app.py` (the `/qmap` route), `templates/qmap.html`, `static/css/qmap.css`, `static/js/qmap.js`,
`static/data/pilot/north_west_delhi_osm.geojson`, `tests/test_qmap.py` (33 checks). A nav link was
added to `templates/home.html`'s existing footer "Account" column — the Dashboard and its Stats
Modal were deliberately not touched.

**Pilot dataset**: `static/data/pilot/north_west_delhi_osm.geojson`, re-counted fresh this session
at **25,365 features, ~22.3 MB on disk** — 10,810 road features (LineString), 14,500 building
features (Polygon), 56 hospital features (49 Point + 7 Polygon). **This is a North West Delhi
pilot, explicitly not a complete India-wide OSM dataset** — the file is committed directly to git
(no LFS needed at this size) for production deployment.

**Rendering**: Leaflet 1.9.4 (the same version already used across the rest of the site via a
pinned unpkg CDN — no second Leaflet version was introduced), an OSM raster tile basemap, and three
independently toggleable `L.layerGroup()` overlays built from the pilot GeoJSON's own
pre-classified `properties.categories` (derived from real OSM tags — `highway=*`, `building=*`,
`amenity=hospital` — never geometry type alone). Roads and Hospitals are visible by default;
Buildings starts off (14,500 polygons is heavy to render immediately) and can be switched on via
the layer control. A hospital represented as a Polygon gets both its outline and a centroid marker
(`layer.getBounds().getCenter()`) so every hospital gets a consistent marker regardless of source
geometry.

**User GPS/proximity layer** (signed-in members only):
- The `/qmap` route itself reads the member's own most recent `status='accepted'` row from
  `user_location_observations` server-side and passes it into the page as the initial map center —
  a narrow, read-only exception to "no new data API route," matching this project's existing
  pattern for per-session personalization (compare `api_poems_meta()`). It is **not** a new JSON
  API endpoint.
- The page's own JS then calls the **existing** `GET /api/qmap/user-nearby/<user_id>` for the
  actual linked-feature list, using only the session's own id — never a client-editable value.
- The member's own marker never displays raw coordinate text; its popup summarizes linked feature
  categories only ("Linked nearby: 1 road, 1 building…"), confirmed live in this session's browser
  verification.
- No GPS/no linked-feature states show the exact friendly messages specified for this feature
  ("Register your present location and share GPS to see your map.", "Your OSM proximity data is
  being prepared. Please check again later.") — never a fabricated `0,0` center, and never a
  silently empty map.
- Confirmed live, this session: zero Overpass requests are ever made from the Q-Map page (network
  inspection); the pilot GeoJSON is fetched exactly once per page load from the local static URL.

### 7.3 Public base map vs. private user data — the privacy line

**The pilot base map (roads, buildings, hospitals) is public and visible to every visitor, signed
in or not.** A member's own GPS location and their own OSM-linked proximity features are private
and restricted to that member's own authenticated session — never exposed to another user, never
exposed to an anonymous visitor, and never queryable by a different user's id (independently
re-verified: a 403 for a mismatched `user_id`, confirmed again this session). Do not confuse public
map *visibility* with public access to personal location *data* — they are deliberately kept on
opposite sides of the login wall.

---

## 8. Family Tree architecture

Full design history: §4.12–§4.18 of the prior handover version (preserved in git history, retained
here in condensed form) and `docs/dpg_evidence/12_family_tree_evidence.md`.

- **A `family_groups` row is a marriage unit, not a generic container** — it names its two founders
  directly (`husband_node_id`/`wife_node_id`), plus each founder's own parent unit if known
  (`husband_parent_group_id`/`wife_parent_group_id`), plus `marriage_status`. `family_spouse_links`
  is deprecated (a marriage *is* the unit's own husband/wife pair now).
- **One unit's own immediate neighborhood is rendered at a time** (`GET
  /api/family/node/<group_id>/neighborhood`) — up to 2 parent units above, the current unit in the
  middle, its children below. No `d3.hierarchy()`/`d3.tree()` layout algorithm — a unit is already a
  couple, so there's no DAG left to flatten.
- **Automatic family membership cascade** (`_sync_family_membership()`): a person's active
  membership in the units around them (birth unit, in-laws, grandparent units) is a **live-computed
  function** of the tree's current shape, never a set of one-off grants — bounded to four fixed
  rules, not a general recursive walk.
- **Grandparent backfill (Option B)** — ✅ **committed**, `family_core.py` (commit `0a8ab5b`,
  confirmed clean/committed in this session's `git status`):
  - `GRANDPARENT_BACKFILL_MAX_GENERATIONS = 2` — a **strict, hard-coded cap**, not configurable.
  - `_backfill_parent_group_links()` performs a **breadth-first walk by hop count**, discovering and
    writing `husband_parent_group_id`/`wife_parent_group_id` wherever currently `NULL` but a real
    link can now be established, walking up to 2 additional hops above the starting unit.
  - **Cycle-safe**: a `_visited` set (shared across one call) means a group can never be processed
    twice, even across a pathological loop in the data.
  - **Idempotent**: safe to call repeatedly; a group already linked is a no-op.
  - **Direct-roster-only, by construction**: backfilling a parent-group *link* does not, on its
    own, grant anyone new membership beyond what the existing direct-roster cascade already
    exposes for each newly reached group — it was built and reviewed this way specifically to avoid
    being an unrestricted ancestor-crawling/discovery system. Its one real, documented consequence
    is that it extends `_is_admin_of_group()`'s own dormant-ancestor-succession reach one hop
    further once two groups become linked.
  - This is **not** unrestricted family-tree crawling: it walks at most two generations beyond the
    unit that triggered it, and only ever follows an existing, already-known parent-link path — it
    never invents a relationship.
- **Profile Card UI**: every person node is clickable (`ft-profile-modal`), combined name/gender/age
  editor. Backend routes for this were already committed earlier; by this handover the frontend
  pieces (`templates/dashboard.html`, `static/css/dashboard.css`, `static/js/family.js`,
  `static/js/family_tree.js`) are also part of the `e7490db` commit — confirmed clean in `git
  status` this session, i.e. no longer the "uncommitted" state an earlier status snapshot recorded.

---

## 9. Religious Marquee and content licensing; Q-Punch and nested governance

### 9.1 Multi-religion Marquee — **discontinued 2026-11-08 (owner legal decision)**

**The entire Poems Marquee feature has been removed from the application.** Gita Press denied
permission for the Hindi Vinaya Patrika translation; rather than remove only that one collection,
the owner chose to discontinue the whole Marquee and every public religion-based identity symbol
that went with it (a Shivalinga/Cross/Crescent/Dharma Wheel component that had briefly existed in
an uncommitted pass earlier the same day was removed in the same change, before ever being
committed). No religious text of any tradition, and no religion-based public identity decoration
of any kind, is displayed anywhere on the live site.

**What was removed**: `templates/_poems_marquee.html`, `static/js/poems.js`,
`static/css/poems.css`, the `Poems/` directory's own content, the four routes that served or
controlled it (`GET /api/poems/meta`, `GET /api/poems/<lang>/<index>`, `POST /api/marquee/hide`,
`POST /api/marquee/show`), the `QM_MARQUEE_ENABLED` feature flag and its context-processor, the
Private Account "Hide/Show Marquee" control, and the `{% include %}` of the Marquee partial from
all twelve templates that had carried it. `tests/test_poems_marquee.py` (226 checks) was deleted
with it; `tests/test_copyright_pages.py`'s own now-meaningless "feature flag independence" check
was removed, its other 37 checks (covering the two preserved rights-notice pages) are unaffected.

**What was deliberately preserved**:
- `users.religion_belief` (the database column) and the Private Account's own religion
  selector/editor — a member can still set and change their spiritual path privately; this was
  never a Marquee-only feature and the owner explicitly required it to remain.
- `religious_text_core.py` and its four tables (`religious_traditions`, `text_collections`,
  `text_collection_languages`, `text_entries`) — left in place, dormant (still seeded at boot by
  `tools/run_migrations.py`, no longer read by any active route) rather than destructively dropped.
- The two public rights/legal pages, `/copyright/gita-press` and `/copyright/religious-texts` —
  both updated in place to describe the Marquee in the past tense and record the discontinuation,
  while preserving every tradition's own rights-research findings (including the Gita Press
  denial itself) as the historical audit trail. Neither page was deleted.
- `docs/marquee_religious_text_sources.md` and `docs/marquee_rights_roadmap.md` — the full research
  trail, unchanged as historical record.
- The `docs/dpg_evidence/` pack's own existing description of the Marquee (already stale relative
  to several later changes, as prior passes of this document have already noted) was **not**
  rewritten — the frozen evidence pack is not edited to track a feature's current status; this
  section of `HANDOVER.md` is that current-status record instead.

**No individual religion is ever disclosed publicly.** Verified directly: `religion`/
`religion_belief` is never read by `social_core.py`, `board_core.py`, `elemental_core.py`, or
`karma_core.py` — the only places it is read at all are the Private Account's own profile-display
and profile-change-request code paths in `app.py` (both already private, both already
council-approval-gated for an edit) and `identity_core.py`'s `religion_change` request type (same
private, council-approval flow). About page's "Is Qumanity a religion, or does it require belief?"
FAQ entry is about the platform's own philosophy, not any individual's data.

### 9.2 Q-Punch and nested geography

The eight-level hierarchy (§4) is also the governance structure: **Q-Punch council addresses**
(`<level>-<location_id>@qumanity.in`) let a resident write to their own level's council. A
location gets one **permanent** row in `qpunch_addresses` (`qmail_core.py`) the first time its real
member count reaches its level's threshold — never retired or reactivated afterward, even if the
count later drops.

**Current reachability is strictly village-only**, confirmed directly in code this session:

```python
# qmail_core.py:45
QPUNCH_REACHABLE_LEVELS = {"village"}
```

Address *rows* are created for village and tehsil once their member-count thresholds are crossed
(`QPUNCH_THRESHOLDS`, `qmail_core.py:30`), but **only an address at a reachable level can actually
receive a message** — `resolve_address()` and the board-line renderer both read
`QPUNCH_REACHABLE_LEVELS` as their one shared gate. Council addresses above village (and a tehsil
address, despite existing as a row) are created and shown, but cannot receive messages, because no
elected councils exist above village yet. Do not describe Q-Punch as already operating at all
eight levels — the architectural *vision* is eight levels; the current *implementation boundary* is
one.

A council message is never delivered into a member's personal Qmail inbox — it goes into a
separate, shared, location-keyed queue (`qpunch_queue_messages`), read only through the Admin
Panel's council-scoped view.

---

### 9.3 Global Account (2026-11-08) — ✅ implemented, tested, committed and pushed to `origin/main`

A user whose **Present Location's** country is outside Qumanity's 10 Public Account Activation
countries (`SUBCONTINENT_COUNTRY_IDS` in `app.py`: India, Nepal, Bhutan, Bangladesh, Myanmar, Sri
Lanka, Pakistan, **Balochistan** — a separate country-level record in the location master, not a
Pakistan province — Afghanistan, Maldives) registers as a **Global Account** instead of a Public
Account. Mauritius (`O_AF_MUS`) is a real country in the canonical world database
(`static/data/global_countries.json`) but is **not** one of the 10 and is therefore Global, same
as every other country outside the list (Japan, Kenya, etc.).

**Classification is derived, never persisted**: `account_access_type(present_location)` returns
`"public"`/`"global"` by reading `present_location.country.id` fresh every time, never a stored
column — see that function's own docstring for why (it can never drift out of sync with a later
council-approved location correction). Nothing in the client — an `is_global_account` flag, an
`account_type` field, anything — is trusted; the server always re-derives this from the validated
location. As of the 2026-11-08 hardening pass (below), this function and
`SUBCONTINENT_COUNTRY_IDS` live in their own module, **`account_core.py`** — not `app.py` — so
`election_core.py` can import the classification directly without a circular import (`app.py`
already imports `election_core`); `app.py` re-exports both names unchanged for every existing call
site. There is now exactly one copy of this logic in the codebase.

*Update 29 Dec 2026 (plan G1/G1b):* a Global Account's present location (and a birth place
outside the 10 countries) may now go down to **State**, picked from `static/data/world_states.json`
(§4). `account_core.check_global_location()` is the one rule for registration, recovery and
profile changes: the Zone is always filled in from the State, District/Tehsil/Village stay refused.
Foreign Zone and State boards are read + vote only for now (no paid posting there).
The paragraphs below describe the original Country-only rule.

**Registration** (`api_auth_register` in `app.py`): the existing present-location validation
branches on `present_country_id in SUBCONTINENT_COUNTRY_IDS`. For a Global country, the location
must stop at Continent + Country — any submitted `state`/`zone`/`district`/`tehsil`/`village` is
**rejected outright** (never silently dropped), and the continent/country pair is checked against
the real 7-continent/229-country world database (`_is_valid_global_country()`) rather than trusted
as two independent client-supplied facts. Birth Location was never restricted to the 10 countries
and is unaffected. `templates/register.html` / `static/js/register.js`: the Present Location
continent/country dropdowns now offer every country on Earth (previously Asia + the 10 only); a
non-Subcontinent selection shows a plain informational note ("🌍 Global Account — …"), never a
blocking modal, and the wizard's own existing step-skip logic
(`goToStep(updatePublicAccountEligibility() ? "public" : "review")`) already sends a Global
registrant straight to Review, needing no new branching logic of its own.

**Dashboard**: `profile.is_global_account` (from `account_access_type()`) wraps both the Public
tab button and its entire panel (`#qm-dash-public`, including the Village Council Election card
nested inside it) in `templates/dashboard.html` — not a CSS hide, the markup simply isn't rendered.
Every JS consumer (`dashboard.js`, `board.js`) already null-guards on that element's absence.

**Backend enforcement is not new code** — this is the central finding of this feature's
implementation. `board_core.py`'s `chain_of(present_location)` only produces chain entries for
geography levels actually present in a user's own location, plus a universal `{"level": "earth",
"id": "EARTH"}` for everyone; `board_view()`/`create_post()`/`cast_vote()` all resolve against the
*caller's own* present_location (read from their DB row, via `_board_user()` — never a
client-supplied location), never an arbitrary target. A Global Account's location has no
village/tehsil/district/state/zone entries, so:
- `GET /api/board/village` (or any level below Country) → `board_view()` returns `None` → 404,
  "no group at this level" — the same response path an India resident with no Tehsil set would
  already get. No Global-specific branch was added.
- `POST /api/board/post` at Village (free) or any paid tier (Tehsil–Zone) → `create_post()`
  already raises `ValueError` for a caller with no matching chain entry at that level.
- `election_core.nomination_eligible()`/`voting_eligible()` already gate on
  `_present_village_id(user_row) == cycle["village_id"]`, reading the DB row directly — `None` for
  a Global Account's normal, unmodified row, so Q-Punch's Village Council election
  (`election_core.py`, see §9.2's own terminology note below) was already closed to them through
  this path alone. **One real gap was found and closed in the 2026-11-08 hardening pass** — see
  below; `_present_village_id()` itself now also re-checks `account_access_type()`, not just the
  presence of a village key.
- `family_core.activate_timeline()` has no location dependency at all — Family Tree, Personal and
  Private features work identically for both account types.

**Global voting on posts that reached Country/Continent/Earth level is real, but scoped by shared
geography, not a worldwide free-for-all** — verified by `tests/test_global_account.py` with
synthetic rows standing in for ones `settle()`'s own elevation would have produced (the real
thresholds at these levels are 1M/10M/100M votes, infeasible to simulate by casting that many real
votes):
- **Country-level** posts are visible/voteable only to residents of that *one* country (a Japan
  account cannot vote on an India country-level post — different `country.id`).
- **Continent-level** posts are shared by everyone whose own location has that same continent —
  e.g. Japan (`O_AS`) can vote alongside India/Nepal/etc. (also `O_AS`); Kenya (`O_AF`) cannot,
  since no Public Account country is currently in Africa.
- **Earth-level** is the only tier that is genuinely universal, for every account type.
- Casting a second vote on the same post **replaces** the first (score moves by the delta) — this
  is the existing `cast_vote()` contract for every account type, not a duplicate-vote rejection.

**Paid/monetized collective-board posting does not exist at Country/Continent/Earth level at all**
— for any account type. `board_core.PAID_LEVELS = ("tehsil", "district", "state", "zone")`; the
module's own comment calls Country/Continent/Earth "broadcast + voting only." A Global Account is
therefore automatically excluded from the existing paid-posting tiers the same way it's excluded
from free Village posting (no matching chain entry), with no new financial code written or needed.

**2026-11-08 Q-Punch security hardening** — a real, API-reachable gap (not just a direct-SQL
thought experiment) was found and closed:

- **The gap.** `api_dashboard_edit_request()` (the self-service "request a profile change"
  ticket) accepted a `present_location` field with **zero validation** — not even the
  state-belongs-to-country check registration has always had — and queued it verbatim.
  `api_admin_profile_decide()` then applied whatever a council/Admin approved straight into
  `users.present_location_json` via `social_core.regenerate_account_id()`, also with no
  re-check. This was the realistic route (unlike a direct SQL edit, which no self-service flow
  can reach) by which an internally inconsistent location — e.g. a Global country paired with a
  Subcontinent village id — could have landed on a real row, and from there, by itself, satisfied
  the old, ungated `_present_village_id()`.
- **The fix, two layers.** (1) `election_core._present_village_id()` (the single function
  `nomination_eligible()`/`voting_eligible()`/`member_guide()` all go through) now refuses to
  return a village id at all unless `account_core.account_access_type()` independently
  recomputes `"public"` from that same `present_location_json` — a village key can no longer, by
  itself, grant Q-Punch eligibility, regardless of how it got into the row. (2) A new shared
  validator, `app._validate_present_location_change()`, is now called both when a profile-change
  ticket is **submitted** and again when it is **approved** (defense in depth) — it enforces the
  same Global/Public shape rules registration already has (Global: Continent+Country only, valid
  pair; Public: state must belong to country, and any provisional Tehsil/Village must belong to
  that state), and additionally **refuses any change that would cross the Global/Public account
  boundary** in either direction.
- **The Global↔Public transition is a documented gap, not a bug.** No approved workflow for
  converting a Global Account to Public (or vice versa) exists anywhere in this product today.
  Building one was out of scope for this hardening pass, so `_validate_present_location_change()`
  simply refuses any ticket that would cross that boundary, with an explicit error message
  pointing the member to Admin. A genuine relocation across that line needs its own, separately
  authorized feature.
- **Verified by test** (`tests/test_global_account.py`, section 10 rewritten + new section 14):
  the exact fabricated-village-id-plus-Japan-country scenario from the original report, re-run
  against the fixed code, now correctly rejected at every Q-Punch endpoint (`/api/election/status`,
  `/nominate`, `/vote`), with zero `election_candidates`/`election_votes` rows created and the
  locked free-registration Qoin share confirmed never unlocked; a malformed edit-request is
  rejected at submission; a Global↔Public boundary crossing is rejected in both directions at
  submission; a ticket inserted directly (standing in for one queued before this fix existed) is
  rejected at approval time too, left `pending`, with the user's row provably untouched; and a
  legitimate, same-classification present_location edit (section 15, new) still succeeds
  end-to-end through the real submit→approve flow, proving the new validation doesn't block real
  edits.
- **Reward issuance** (`wallet_core.unlock_user_share()`, the locked free-registration Qoin share
  that unlocks on a member's first-ever election vote) needed no separate fix: its only call site
  is inside `election_core.cast_vote()`, after `voting_eligible()` — already covered by the single
  `_present_village_id()` fix above. No other Q-Punch reward or claim endpoint exists.
- **Independent-review follow-up (same date): ancestry-chain validation was incomplete.** A
  second, independent adversarial review found that the first validator above only checked
  state-belongs-to-country for a Public-country change — not that a submitted
  Zone/District/Tehsil/Village chain actually nests the way the real geography data says it
  must. A Public Account staying Public (so the account-boundary check never fires) could have
  submitted a real, *existing* village id belonging to a completely different Tehsil/District,
  letting a member falsely claim residency of — and become Q-Punch-eligible for — a village they
  never actually selected through real geography. Closed with exactly the existing data, no new
  hierarchy level or migration: Zone→State and District→Tehsil ancestry checked against
  `subcontinent_states.json`/`subcontinent_districts.json` (always-populated static data, hard
  reject on mismatch); Village→Tehsil ancestry checked against `india_villages.tehsil_id` (the
  same table `GET /api/india-villages/<tehsil_id>` already serves from). **Superseded by the Task
  1A fix below** — the "soft-fail on not found" village policy described here was itself found to
  be an incomplete fix and has since been replaced with a hard rejection.
- **Independent-review follow-up: the admin-only simulation endpoints were checked for a
  bypass, and found safe.** `election_core.auto_nominate()`/`auto_vote()` (triggered only by
  `/api/admin/election/auto-nominate`/`auto-vote`, admin-only) build their own candidate/voter
  pool with a raw SQL query on `present_location_json`'s village key, independent of
  `_present_village_id()`. Verified directly (bypassing the admin HTTP routes' real-world-date
  dependency with an explicit `today=` override, the same technique `election_test_scheduler.py`
  itself uses): the fabricated-village-id row does match that raw pool query, but
  `auto_nominate()` still excludes it (its own `nomination_eligible()` re-check, which calls
  `_present_village_id()`, filters it before picking anyone) and `auto_vote()` still never casts
  a vote for it (routes every vote through the same `cast_vote()`/`voting_eligible()` gate,
  catching the resulting `ValueError` as a no-op "skipped", never a crash and never a vote row).
- **Pre-existing, unrelated duplication noted, not touched.** `perception_core.py` (a separate,
  pre-existing feature — the Perception Calculator) carries its own independent copy of the same
  10-country tuple, currently byte-identical to `account_core.py`'s but with no shared source —
  a future change to one could silently drift from the other. Flagged for awareness; consolidating
  it was explicitly out of scope ("do not consolidate unrelated code merely for cleanliness").
- **Mobile dashboard overflow** (noted but not yet fixed in the original report): reproduced —
  `#logout-btn`'s own `margin-left: 4px` (desktop-only breathing room) was exactly the 4px that
  overflowed the 375px viewport once `.qm-header-actions`' mobile gap left no spare room. Fixed
  narrowly inside the existing `@media (max-width: 720px)` block in `static/css/dashboard.css`
  (`.qm-logout-btn { margin-left: 0; }`, mobile-only) — desktop spacing, the button's label, and
  logout behavior are all untouched. Verified at 375px and 390px for both a Global and a Public
  Account Dashboard: no horizontal overflow, logout button fully visible and unchanged otherwise.

**Phase 1 (2026-11-08) — Task 1A: the district-omission ancestry gap, closed at the root.** A
third-round owner-approval audit found that the Task-1A-era `_validate_present_location_change()`
still had a real, confirmed bypass: `_validate_zone_district_tehsil_ancestry()`'s predecessor only
ran the Tehsil-belongs-to-District check when a District had *also* been submitted
(`if tehsil_id and district_entry:`) — so simply never submitting District skipped it entirely,
letting a genuinely-real Tehsil+Village pair belonging to a completely different State pass. Fixed
by making District mandatory whenever a REAL (non-provisional) Tehsil is submitted — the omission
itself is now rejected (`"A Tehsil requires its District to also be submitted"`), not merely the
case where a wrong District happens to be present. This rule is now enforced identically at BOTH
entry points that can ever write `present_location_json` — `api_auth_register()`'s Public-account
branch now runs the exact same `_validate_zone_district_tehsil_ancestry()` helper
`_validate_present_location_change()` uses, closing registration's own, separate, pre-existing gap
(it had never validated anything beyond state-belongs-to-country). A parallel, symmetric rule now
also applies to Village: a Village id requires an immediate parent (Tehsil, or District for a
`direct_villages` district) to be submitted alongside it, at both entry points.

**Village-level policy, tightened**: the earlier "soft-fail on not found in `india_villages`"
policy (described above) was itself found to conflate "unverifiable" with "confirmed valid" —
exactly the distinction an audit said must never be collapsed. `_validate_present_location_change()`
now hard-rejects a Village id that cannot be found in `india_villages` at all, not just a
confirmed mismatch — that table is this product's complete authoritative village registry for all
9 Public Account countries (confirmed by real row counts under every one of the 9 countries' own
id prefixes, not an India-only dataset), and the live default database (`qumanity_prototype.db`,
`db.py`'s own `DB_PATH` default) already holds all 721,237 of them.

**Corrective follow-up (same date): registration's own Village check was still weaker than
profile-change's.** An owner-approval review correctly flagged that the stricter policy above had
been deliberately *not* extended to `api_auth_register()`'s own Public-account branch, leaving
registration able to accept an arbitrary, fabricated Village id as long as it didn't look
provisional. Closed by reusing the **existing** `provisional_location_core.verified_village_exists()`
helper (no new lookup mechanism) inside registration's own provisional-check loop: a
non-provisional Village id is now required to be a real row whose `tehsil_id` matches the
submitted Tehsil (or District, for a `direct_villages` district) — the exact same relationship
`_validate_present_location_change()` already enforces. A PROV-shaped id with no matching row, or
a string that merely starts with `"PROV-"` without matching the real pattern, both still fail
correctly (the existing `from_present_location_id()`/`get_provisional()` checks, unmodified).
A genuine database-query failure during verification was confirmed, by direct test, to raise
rather than silently return a valid result — Python's own exception propagation already satisfies
"never silently accept as valid" here; no new error-suppression code was added or was needed.
This closes registration's side of the gap without touching the provisional-location system's own
activation thresholds, promotion rules, or data model in any way.

**Test-infrastructure consequence**: closing this at registration meant every throwaway test DB
(which starts with `india_villages` empty) now needs its real village rows seeded before
registering through the real route with a real Village — 19 existing test files across the suite
were updated with a short, consistent seed block; two newly added test files
(`tests/test_global_account.py` and `tests/test_election_winner_tally.py`) independently include
the same seed setup as part of their own content, bringing the total number of test files
containing this seed setup to 21 (the same `INSERT OR REPLACE INTO india_villages`
pattern already used for the profile-change tests above), none of them touching unrelated test
logic.

**Robustness fix, found during the same pass**: every location-field check in this file reads a
level with `(location.get(lvl) or {}).get("id")`, which crashed with an unhandled
`AttributeError` — not a clean 400 — on a malformed payload such as `"district": "CS.DL.3"` (a
plain string instead of `{"id": "CS.DL.3"}`). A new `_location_subfields_well_formed()` guard,
called at the top of both `_validate_present_location_change()` and `api_auth_register()`'s
location handling, now turns this into a clean 400 for both birth and present location.

**Phase 1 — Task 1B: the Q-Punch winner-tally bug, root-caused and fixed.** Confirmed, by directly
running `tools/website-check/check_app_api.py` against a disposable copy of the real database (not
assumed from an earlier report), that a full simulated Libra 2026 election cycle — 3 candidates
per gender, real votes cast (15 male, 11 female) — closed with `election_summary()` reporting
`winners: {male: None, female: None, male_votes: 0, female_votes: 0}`. Traced the entire lifecycle
(candidate creation, vote persistence, cycle-status derivation, tally query, winner determination,
summary serialization) and isolated the defect to exactly one place:
`election_core._ensure_tallied()` tallied a cycle's winners **once ever** per
`(village_id, zodiac_sign, year)` — skipping recomputation forever once a `village_council` row
existed for that key, regardless of whether `election_votes` had changed since. The real
`qumanity_prototype.db` confirms this exactly: its `village_council` row for Libra 2026 / Rohini
Sector 24 was tallied on 2026-10-17 with **zero** `election_votes` rows on record at the time (the
real-world clock crossed `voting_end` before the demo-seed script's votes were in place) —
permanently freezing a null tally that no later vote could ever correct. The fix: `_ensure_tallied()`
now always recomputes winners from the *current* `election_votes` and UPSERTs the result into
`village_council`/`election_cycles`, instead of skipping when a row already exists. This is safe
because tallying has no side effect that must only run once — no reward or Qoin payout is tied to
*becoming* a winner anywhere in this codebase (confirmed by grep; the only Q-Punch-adjacent reward,
`wallet_core.unlock_user_share()`, fires on a *voter's* first-ever vote, inside `cast_vote()`,
entirely independent of tallying). Candidate eligibility, voter eligibility, voting windows,
tie-handling (`ORDER BY votes DESC, MIN(id) ASC` — earliest vote wins a tie, unchanged), the
pilot-village configuration, and `QPUNCH_REACHABLE_LEVELS` were all read, not modified, and are
confirmed byte-identical in the diff.

**New test file**: `tests/test_election_winner_tally.py` (25 checks) — multiple candidates/votes,
persistence, closure, correct per-candidate vote counts, correct winner identification, a genuine
zero-vote election, a genuine tie resolved by the existing tie-break rule, two independent
election cycles with no cross-cycle leakage, ineligible voters (wrong sign, wrong gender-for-seat)
never affecting totals, and — the actual regression — a cycle tallied once with zero votes that
self-corrects once real votes exist, reproducing the exact real-database failure before proving it
fixed. (Election-lifecycle testing here required real pilot-village residents throughout, voting
under different zodiac-sign cycles rather than fabricated villages — `cast_vote()`/`nominate()`
are hardcoded to `PILOT_VILLAGE_ID`, not parameterized by village, confirmed while writing this
suite.) `tests/test_global_account.py` grew to **127 checks** (108 + 19 new, section 18) proving
the Task 1A fix at both registration and profile-change, including registration's own new
district-required and village-needs-a-parent rules, the type-guard fix, and the 14-point
adversarial matrix the owner's audit required (some checks cover both a registration-path and a
profile-change-path variant of the same relationship, hence more than 14 individual assertions),
then to **136 checks** (127 + 11 new, section 19) proving the corrective follow-up above: real
official-Village ancestry checks isolated specifically at registration (wrong Tehsil, wrong
District+State), fabricated and malformed-PROV-shaped ids, the genuine database-failure behavior,
the malformed-Village-field case, and confirmation that none of the rejected attempts left behind
a partial user record.

**Terminology note**: the product brief for this feature used "Q-Punch" to mean the Village
Council *election* system (`election_core.py`, §9.2 above describes the actual, distinct
qmail-council-*addressing* feature this codebase itself calls Q-Punch). Both are now correctly
scoped to Global Accounts being excluded — this note exists only so a future reader isn't confused
by the two different things sharing a name in conversation versus in code.

**Test file**: `tests/test_global_account.py` — **136 checks** (75 original + 21 from the
2026-11-08 hardening pass + 12 from a same-day independent adversarial review + 19 from the
Phase 1/Task 1A pass + 11 from the registration-Village corrective follow-up) — registration
(Japan, Kenya, client-flag-spoofing, fabricated-village rejection), India/Public regression,
Dashboard tab assertions against actual rendered HTML, direct backend rejection of Public routes,
the Country/Continent/Earth voting-scope behavior above, Q-Punch/election rejection (including the
fabricated-village-id scenario re-verified post-fix against the real endpoints, not just the pure
function), the profile-change-request hardening (sections 14–15), the full ancestry-chain
validation and admin-simulation bypass checks found by the independent review (sections 16–17),
the Task 1A district-required-at-registration matrix (section 18), the registration-Village
corrective follow-up (section 19), Family Tree activation, and the paid-posting code-level audit.

**C1 (2026-11-08): the account-ID-request flow ("Path A") was a second, unvalidated route to the
exact same present_location state the hardening above protects — found by an independent
adversarial pre-merge audit, fixed the same day.** Every check described above
(`_validate_present_location_change()`'s shape/ancestry/village-existence checks and the
Global/Public account-boundary lock) was wired into `app.py`'s profile-change-request flow only
("Path B": `api_dashboard_edit_request` / `api_admin_profile_decide`). `social_core.py`'s
dedicated "request a new Account ID" flow ("Path A": `request_new_account()` / `POST
/api/people/account-ids/request`, and `decide_account_request()` / `POST
/api/admin/account-ids/<id>/decide`) called none of it — its only check was a bare truthiness
test (`present_location.get("village") or present_location.get("state")`). The audit reproduced
this live: a Global Account (Japan) submitted a fabricated India/Rohini Sector 24
`present_location` through this flow, and approving it flipped the account's classification from
`global` to `public` and resolved to the real pilot village under
`election_core._present_village_id()` — the Global↔Public boundary and every ancestry/existence
check were bypassed entirely.

**The fix moves the validation itself, not just its call sites, into the shared layer.**
`_validate_present_location_change()` and the five helper functions it depends on
(`_location_subfields_well_formed`, `_public_state_ids`, `_is_valid_global_country`,
`_validate_zone_district_tehsil_ancestry`) now live in **`account_core.py`** — the same
dependency-light module `SUBCONTINENT_COUNTRY_IDS`/`account_access_type()` already live in — as
`account_core.validate_present_location_change()` and its own-named helpers; `app.py` keeps the
original underscored names as plain aliases (`_validate_present_location_change =
account_core.validate_present_location_change`, etc.), so every existing call site
(`api_auth_register`, `api_dashboard_edit_request`, `api_admin_profile_decide`) is unchanged. This
was necessary, not just convenient: `social_core.py` cannot import `app.py` (circular —
`app.py` already imports `social_core`), so the validation had to move to a module both can reach
without a cycle, exactly the reason `account_core.py` was split out of `app.py` in the first
place. `social_core.request_new_account()` now calls
`account_core.validate_present_location_change()` before queuing a request; `decide_account_request()`
calls it again before `regenerate_account_id()` — re-reading the user's CURRENT
`present_location_json` at approval time, not trusting whatever passed at submission, which is
what makes it safe for a request that sat pending while the user's own account state changed in
the meantime. A rejected approval raises before any mutation — no `account_id` regeneration, no
`present_location_json` change, no status update — leaving the request exactly `pending`.

**Both Path A and Path B now enforce the identical present-location validation and Global/Public
boundary protection**, from one shared implementation, with no duplicated logic.

**Verified by test** (`tests/test_account_id_request_security.py`, new, 31 checks): the exact
original exploit reproduced through the real HTTP routes (`POST
/api/people/account-ids/request` then `POST /api/admin/account-ids/<id>/decide`) and confirmed
rejected at both steps; a forged/directly-inserted pending request (standing in for one that
reached `pending` before this fix, or through any future submission-route bug) rejected at
approval too, by the same re-validation, independent of submission; a request valid at submission
whose user's account state changes before approval, correctly re-validated and rejected at
decision time; a legitimate same-classification move accepted and applied end-to-end at both
submission and approval; and `_present_village_id()` confirmed `None` throughout every exploit
attempt — checked independently of the account's age/zodiac/voting-cycle state, so the earlier
report's incidental zodiac mismatch is not what is protecting this path. Full regression:
**33 test files, 1,370 checks, 0 failures** (re-run fresh this session, superseding the
previously reported 1,380/30 figure above, which predates both the Phase 0–3 work and this fix). *(24 December 2026: now 106 test files, see §24.)*

**Mobile UI exploitation surface (found during the independent post-fix audit, 2026-11-08):** the
mobile app's own "Account IDs → request a new one" screen
(`Qumanity_App/mobile/src/app/account-ids.tsx`) calls these exact two routes
(`requestNewAccount()` / `POST /api/people/account-ids/request` at submission,
`decideAccountRequest()` / `POST /api/admin/account-ids/<id>/decide` at approval), and its entry
row in `(tabs)/private.tsx` is not gated on `is_global_account` the way the Public tab is — so a
Global Account holder could reach this completely normal, un-fabricated screen and, before this
fix, queue a request through its own `onlySubcontinent` location picker that an admin's approval
could turn into an illegitimate Global-to-Public crossing, with no crafted payload needed at all.
**The mobile screen was never the security boundary, and no mobile code change was made or is
needed to close this** — the fix is the backend validation described above: the server now
validates the proposed present_location at submission and independently revalidates it against
the user's CURRENT account state at approval, which closes this path regardless of which client
(web, the account-ids.tsx screen, or a raw API call) reaches it. The screen's existing generic
`try`/`catch` error handling already displays the backend's rejection message correctly, with no
mobile-side change required. Backend authorization and validation remain the sole, authoritative
gate — hiding or restyling the mobile screen would not, by itself, have been a fix.

**Status as of this writing: implemented, tested, committed, and pushed to `origin/main`.** The
work landed as two commits, in this order (backend before UI, since the UI depends on the backend
validation and the `is_global_account` field): **`a7d43a7` "Harden Global Account authorization
and election handling"** — `app.py`, `election_core.py`, `social_core.py`, the new
`account_core.py`, the updated `tests/test_global_account.py`, the new
`tests/test_election_winner_tally.py`, the new `tests/test_account_id_request_security.py`, and 19
existing `tests/*.py` files that each gained a short `india_villages` seed block (the two newly
added test files above independently include the same seed setup); and **`a157d7a` "Add Global
Account registration and dashboard UI"** — `templates/dashboard.html`, `templates/register.html`,
`static/js/register.js`, `static/js/tutorial.js` (a pre-existing onboarding-tour step's body text
named all four tabs unconditionally; now computed live so it only names tabs the viewer actually
has), `static/css/dashboard.css` (the mobile logout-button overflow fix). Combined release: 33
files, 3,043 insertions, 77 deletions, pushed as a clean fast-forward — `origin/main` is at
`a157d7af01e1e5791de6e2449cde2945652c8659`, confirmed by a live `git ls-remote` immediately before
and after the push. **Production verification**: fetching the live production site directly
(`GET /register`, `GET /static/js/register.js`) confirms the new Global Account markup and script
are being served — direct, read-only evidence that this release (or a later one) is live. Railway's
own deployment metadata (build status, exact deployed SHA, health check) was **not** independently
confirmed in that session, because the Railway CLI's OAuth token had expired
(`railway whoami`/`railway status` both returned "Unauthorized"); re-authenticating or checking the
Railway dashboard directly remains an owner action, not something an assistant session did or
could verify here. Do not treat "the live site serves the new code" as equivalent to "Railway's
deployment record was inspected and found healthy" — the two are different kinds of evidence.

**Final regression at this release, re-run against the pushed `HEAD` (not assumed from an earlier
report)**: full backend suite, every `tests/test_*.py` run individually — **33 files, 1,370
checks, 0 failures**. *(24 December 2026: now 106 test files, see §24.)* The mobile app's cross-repo checker
(`Qumanity_App/tools/website-check/check_app_api.py`, against a disposable copy of the real
database, never production) — **156 passed, 1 failed**. That one failure,
`"board shows the post, score and vote state"`, is pre-existing and unrelated to Global Account or
C1 (tracked separately); it is **not** fixed, and this checker run should not be described as
"all passing."

---

## 10. DPG evidence and documentation

The DPG Standard evidence pack lives at `docs/dpg_evidence/` (11 numbered indicator documents +
a Forward Plan + application-form-answers compilation + copies of `API.md`/`ARCHITECTURE.md`/
`DATA_MODEL.md`). Its master working copy is a non-git directory on the owner's own machine;
`docs/dpg_evidence/` inside this repository is a copy, changed only when the owner asks for it.

**What "frozen" means here**: 5 of the pack's 17 documents (the ones touched by the 2026-11-01
correction pass — `01_sdg_relevance.md`, `08_standards.md`, `12_family_tree_evidence.md`,
`13_referral_engine_evidence.md`, `ARCHITECTURE.md`) carry an explicit banner reading
*"DPG Evidence Refresh — internal correction pass, not a DPGA resubmission."* (verified by grep
across the full pack this session — not every one of the 17 files carries this exact banner, so
describing it as universal would itself be an overstatement). **No document in this repository, in
or out of that banner, claims formal Digital Public Goods certification, DPG Registry acceptance,
or external endorsement anywhere** (independently re-confirmed by a second grep for
certification/registry-acceptance language, this session, with zero hits) — the pack is internal
evidence-preparation and
self-assessment work, written so a reviewer *could* use it to assess the project against the DPG
Standard's 9 indicators, not a record of a completed registry submission or an award received.

**Application form answers** (`docs/dpg_evidence/11_application_form_answers.md`, verified fresh
this session): **40 of 45 fields marked "Ready"**; the 5 still open are the privacy policy URL,
data export/delete, and the moderation/harassment (Report, Block, minimum age) fields — these
track directly to the same unresolved gaps listed in §13.

**Forward Plan** (`docs/dpg_evidence/10_forward_plan.md`): a prioritized, dated gap-closure list
across code gaps, legal/entity gaps (LLP registration, trademark filing, copyright assignment —
still pending), and a repository public-flip checklist (completed). It is explicitly marked "not a
required DPG document" — a supplement for a reviewer's benefit, not part of the Standard itself.

**Reconciliation pass completed 2026-11-09** — the claims below are **superseded**; they came from
an earlier, untracked research document (`docs/audit_dpg_unfinished_features_2026_11.md`,
2026-11-01) whose findings were re-verified against the actual current pack this session, not
re-stated from that document or from this handover's own prior text:
- **Family Tree and the Referral Engine are NOT absent** — `docs/dpg_evidence/12_family_tree_evidence.md`
  (339 lines) and `13_referral_engine_evidence.md` (225 lines) already exist, are substantial, and
  were spot-checked against the current code this session (a sample of their file:line citations
  all still resolve correctly) — the 2026-11-01 research document's claim was accurate only as of
  that date; both files were added the same day, after that research pass ran.
- **The election-test-cron "planned, not built" claim was genuinely stale and has now been
  corrected** (`09_do_no_harm.md`, 2026-11-09): `election_test_scheduler.py` registers a daily
  automated tick, confirmed wired up via `init_scheduler()` called unconditionally from `app.py`.
- **The SMTP/Resend claim was genuinely stale in four files, now corrected** (2026-11-09):
  `04_platform_independence.md`, `07_privacy_and_applicable_laws.md`,
  `11_application_form_answers.md`, and `docs/dpg_evidence/ARCHITECTURE.md` all still described
  SMTP/`smtplib`/`SMTP_HOST`; corrected to describe Resend's HTTPS API, which is what
  `email_core.py` has actually used since 2026-10-20. **`08_standards.md` itself was already
  correct** (fixed in its own 2026-11-01 pass, confirmed by re-reading it this session) — the
  2026-11-01 research document's claim that it still described SMTP was itself inaccurate even at
  the time it was written, or described a different file; either way, it's moot now.
- `docs/dpg_evidence/ARCHITECTURE.md`'s module-map divergence from the main `docs/ARCHITECTURE.md`
  is now down to exactly one row (`account_core.py`, added to the evidence-pack copy this
  session too) — the `family_core.py`/`profile_picture_core.py` rows the 2026-11-01 document said
  were missing are both present.
- **New this session**: Global Account (§9.3) had zero mentions anywhere in the evidence pack —
  added as `docs/dpg_evidence/15_global_account_evidence.md`.

This pass **did** correct the `dpg_evidence/` pack itself, narrowly: the five specific, verified
inaccuracies above, plus the new Global Account supplement. Nothing else in the pack was rewritten
— see the pack's own files for the exact diffs. `docs/audit_dpg_unfinished_features_2026_11.md`
remains untracked, read-only research and was not itself edited.

---

## 11. Testing and verification

**No single aggregate test-runner command exists in this repository.** Each file in `tests/` is a
standalone script using a shared convention: a disposable tempfile SQLite database set via the
`QM_DB_PATH` environment variable **before** importing `app` (required — `db.py`'s `DB_PATH` binds
at import time), a `check(label, cond)` helper that prints `[PASS]`/`[FAIL]`, and `sys.exit(1)` on
any failure. Run one file directly:

```bash
python3 tests/test_qmap.py
```

To run the full regression and get a real total, iterate every file and tally:

```bash
for f in tests/*.py; do python3 "$f" || echo "FAILED: $f"; done
```

**Fresh result, this session (2026-11-02): 30 files, 1,380 checks, 0 failures.** Per-file counts:

| File | Checks |
|---|---:|
| test_account_id_sync.py | 13 |
| test_admin_panel_council_scope.py | 40 |
| test_avatar_sweep.py | 14 |
| test_copyright_pages.py | 37 |
| test_council_updates.py | 17 |
| test_edit_master_location.py | 33 |
| test_election_test_scheduler.py | 31 |
| test_email_core.py | 46 |
| test_family_tree.py | 211 |
| test_family_tree_cascade.py | 115 |
| test_fetch_north_west_delhi_osm.py | 47 |
| test_fix_haryana_districts.py | 30 |
| test_group_members.py | 22 |
| test_identity_correction.py | 41 |
| test_import_india_villages_verify.py | 5 |
| test_india_geography_classification.py | 22 |
| test_osm_proximity.py | 44 |
| test_poems_marquee.py | 226 |
| test_post_kinds.py | 55 |
| test_provisional_locations.py | 76 |
| test_qmail.py | 32 |
| test_qmail_activation_diagnostics.py | 17 |
| test_qmail_attachments.py | 30 |
| test_qmail_drafts.py | 29 |
| test_qmail_format_extraction.py | 18 |
| test_qmail_page.py | 8 |
| test_qmap.py | 33 |
| test_qpunch.py | 25 |
| test_referral_engine.py | 12 |
| test_reply_read.py | 51 |
| **Total (30 files)** | **1,380** |

### Practical setup and development instructions

- **Environment**: Python 3 with Flask, no other framework. `.claude/launch.json` has working dev
  server configurations (`python3 app.py` on various ports); `QM_TEST_PIN` is the documented dev
  fixture PIN for locally created test accounts.
- **Running locally**: `python3 app.py` (respects `QM_DB_PATH` if set, otherwise the project's
  default DB path). Never point a dev run at a production database.
- **Disposable test database**: always set `QM_DB_PATH` to a fresh `tempfile.mkstemp()` path
  **before** any project import, in any throwaway script — this is the single most common mistake
  that silently corrupts a real database during ad hoc testing.
- **Migrations**: inspect `migrations/` directly; `tools/run_migrations.py` applies every
  `.sql`/`.py` file there against whatever DB the current `QM_DB_PATH` points at, in order.
- **Geography data**: read `static/data/subcontinent_districts.json` /
  `india_districts_tehsils.json` for the verified directory; never edit `Qumanity_Master.json`
  directly — use `scripts/edit_master_location.py` for a single controlled record change, and read
  §4 first regarding deduplication being proposal-only.
- **Working safely with GPS/consent data**: never fabricate a `0,0` coordinate; always check
  `status` before trusting a `user_location_observations` row's coordinate (`accepted` only); never
  bypass the consent-version check in `osm_proximity_core.py`/`provisional_location_core.py`.
- **Updating documentation and evidence**: the DPG evidence pack's master copy lives outside this
  repository; `docs/dpg_evidence/` here is a copy, updated only when asked. See §10 for the known,
  currently-uncorrected drift.

---

## 12. Privacy, security, consent, and data-integrity rules

These rules are load-bearing across multiple subsystems (§6, §7, §9) and must be preserved by any
future work, including the phone application:

- **Stable geography identifiers** — §4. No silent renumbering, reparenting, or deduplication.
- **Consent-based GPS collection and use** — a GPS observation is only ever stored with an explicit
  consent record (`consent_internal_storage`/`consent_centroid_aggregation`/
  `consent_external_overpass_lookup`), versioned (`consent_version`), and a change in consent
  wording requires a fresh, re-confirmed consent rather than retroactively reinterpreting an old
  one.
- **Authenticated access to personal location data only** — the Q-Map proximity endpoint's
  `session.get("user_id") != user_id → 403` pattern is the model for any future personal-data
  endpoint: never confirm or deny another user's data by varying the response shape.
- **Separation of public map data and private user data** — §7.3.
- **Rights-gated religious content** — §9.1. A collection is never served until it is explicitly
  `review_status='approved' AND marquee_eligible=1`.
- **OSM attribution and ODbL obligations are mandatory** wherever OSM-derived data is shown — the
  attribution text and link to `https://www.openstreetmap.org/copyright` must remain visible and
  clickable on Q-Map and any future map surface.
- **Controlled canonical geography changes only** — no bulk edit without an approved migration and
  crosswalk.
- **Evidence-based implementation status** — never describe a partial, pilot-only, or
  rights-pending feature as complete, certified, or fully operational (this document's own
  standard, applied throughout).
- **No sanitizer is installed anywhere in this codebase, deliberately** — Qmail/council message
  bodies use a narrow, explicit whitelist markup renderer
  (`static/js/qmail_format.js`) rather than raw HTML, precisely so no HTML-escaping layer is needed
  or expected; do not "fix" this into a generic HTML pipeline without understanding why it was
  built this way.
- **User GPS data is sensitive** and must never be exposed in a public response, a popup visible to
  another user, or a log accessible outside the owner's own operational tooling.

---

## 13. Known limitations and unresolved work

Not exhaustive — `docs/dpg_evidence/10_forward_plan.md` is the fuller tracked list. Headline items,
re-confirmed against the code this session where practical:

- ~~**No Privacy Policy / Terms of Service pages published**~~ *Published at `/privacy` and
  `/terms` since `8951636` (11 Nov 2026); content brought up to date 24 December 2026 (P0-5).*
- ~~**No "export my data" / "delete my account" self-service**~~ *Built 24 December 2026 (P0-3).*
- ~~**No Report / Block member mechanism anywhere**~~ *Built 24 December 2026 (P0-2).*
- **No published community rules, no named grievance contact.** *24 December 2026: draft texts
  written (grievance: acknowledge within 24 hours, resolve within 7 days), awaiting owner approval;
  not published.*
- ~~**No minimum-age or parental-consent gate** at registration.~~ *Owner decision 24 December
  2026: no age gate and no guardian consent to create an account; open to every person of any age,
  one account per person. Planned, not built yet: duplicate-account detection with council
  verification, and under-18 rules (no Q-Punch voting or nomination, no board posting, Qoin
  spending only with a 25+ family-tree guardian's or the village council's approval). How this maps
  to DPDP child-data consent is pending legal review.*
- ~~**Village member names are visible without sign-in**~~ *Fixed 24 December 2026 (P0-4): the
  village member list needs sign-in; only residents see names.*
- **`dpg_evidence/ARCHITECTURE.md` has drifted from the main `docs/ARCHITECTURE.md`**, and Family
  Tree + the Referral Engine are undocumented in the evidence pack — see §10. Re-syncing the pack
  is recommended as its own task.
- **`docs/API.md`/`ARCHITECTURE.md`/`DATA_MODEL.md` route/table counts are stale** relative to the
  current codebase (confirmed drifted in `docs/audit_dpg_unfinished_features_2026_11.md`).
- ~~**India location deduplication is proposal-only**~~ *Done by other means, 15–21 December
  2026: India Geography Phases B–D with a crosswalk (§24). `docs/india_dedup_migration_plan.md` is
  superseded and must not be executed.*
- **The OSM proximity worker's production-scale Overpass usage has not been load-tested against
  Overpass's fair-use policy** — flagged as an operational risk to revisit before this becomes a
  volume feature.
- **Council addresses above village cannot yet receive messages** (no elected councils above
  village exist) and **a council cannot start a conversation, only reply.**
- **Qmail/council messages and attachments are retained indefinitely** — no delete-on-request path
  yet (ties to the data-export/delete gap above).
- **Test scripts hard-code or otherwise depend on the owner's own checkout conventions** in a few
  places — not fully portable to an arbitrary new checkout without adjustment.
- **The two previously flagged phone-app API-contract discrepancies have now both been verified
  and closed, with evidence, not merely re-asserted** (checked against `check_app_api.py`'s actual
  current source and the real test runs, this session):
  - **Missing `donation` object in the registration response**: this was **not a backend defect**
    to begin with. `apply_free_registration()` has never returned a `donation` object — Qoins are
    minted server-side with no field reporting it back, which is correct, intended behavior since
    the 2026-10 payment removal (see `docs/qoins_earn_reference.md`). The checker's own assertion
    used to also expect a `donation.kind == "free"` key that the backend never sent; that stale
    expectation was removed from the check (`check_app_api.py` line ~199), which now correctly
    asserts only `s == 201 and reg.get("token") and "donation_pending_amount" not in reg`. Nothing
    in the backend changed; the check's incorrect assumption did.
  - **Vote-tally display bug after an election closes**: this **was** a genuine backend defect —
    `election_core._ensure_tallied()` tallied a cycle's winners once ever per
    `(village_id, zodiac_sign, year)`, never recomputing even after real votes arrived (Task 1B,
    §9.3/above). Fixed by always recomputing from current `election_votes` and UPSERTing the
    result. Verified by: `check_app_api.py`'s own `"week 4: winners have the most votes"` check
    (line ~365), confirmed passing in the checker run above (156 passed, 1 unrelated, pre-existing
    failure); and the dedicated
    `tests/test_election_winner_tally.py` (25/25 passing), which reproduces the exact real-database
    failure (a cycle tallied with zero votes on record) before proving it self-corrects.
- **Q-Play's Games Engine does not exist** (§22.3) — `qplay_core.give_blessing()` is real, tested
  transaction logic with no route or UI calling it anywhere; a `game_sessions` placeholder table
  exists only so it has something to validate against. Building the actual game engine, wiring a
  route to `give_blessing()`, and the Leaderboard UI are all unstarted. **Q-Play itself is now also
  deactivated** (§22.6) — the ribbon is hidden site-wide pending real users/posts/games to populate
  it; all code and tables remain in place. The planned Games Engine content is now called
  **Chausar** — design notes in `docs/chausar_game_logic.md` — and is a different, larger scope
  than the old placeholder's "Games/Leaderboard" buttons.
- **Qumanity Lok LLP is still in registration** — the IP has not yet been formally assigned;
  copyright assignment, trademark filing, and domain transfer are all gated on that completing.

---

## 14. Git and release state

- *24 December 2026: `main` is `d1df7ef` plus the launch stack. The rest of this section is a point-in-time record of the
  November release.*
- Branch `main`. Local `HEAD` = `origin/main` = **`a157d7af01e1e5791de6e2449cde2945652c8659`**
  (`a157d7a`), confirmed by a live `git ls-remote origin refs/heads/main` in this session (not a
  cached ref) immediately after the push, and re-confirmed again in the documentation-reconciliation
  pass that produced this update.
- Two commits landed this release, in this order, both already described in full in §9.3 above:
  `a7d43a7` ("Harden Global Account authorization and election handling" — backend) then `a157d7a`
  ("Add Global Account registration and dashboard UI" — website UI), on top of the prior tip
  `d5383971a246af39dc587945fcb4924e02e890a0` (the Q-Map/3D-future-vision commit). Combined release:
  **33 files, 3,043 insertions, 77 deletions**, pushed as a single clean fast-forward (`git push
  origin main`, no force, no rebase) — confirmed via `git merge-base` that the prior remote tip was
  a direct ancestor of the new local `HEAD` before the push was attempted.
- **Pre-existing, unrelated uncommitted changes remain in the working tree**, deliberately excluded
  from both commits above and still untouched by this documentation pass: 9 modified tracked files
  (`db.py`, 6 `folder_export/Earth/*.json` mirror files, `static/js/dashboard.js` — an unrelated
  wallet-balance-modal refactor, ownership unresolved, see §13 — and `tests/test_post_kinds.py`,
  dated 2026-10-27 in its own content) plus 25 untracked paths (4 `docs/audit_*_2026_11.md`
  research documents, `docs/family_tree/`, `docs/identity_cards/`, 8 untracked
  `folder_export/Earth/*` export subtrees, 7 location-data maintenance scripts under `scripts/`,
  and 4 `static/data/*.before_regen_*.json` snapshot files). These represent other, independently
  scoped work in progress and should be picked up, reviewed, and committed on their own terms by
  whoever owns that work next — not bundled into any future commit without a deliberate decision to
  do so.
- **Standing git rules for this project**: no `git add -A`/`git add .` — stage named files only.
  Never force-push. Never amend without being explicitly asked. One commit per approved task.
  `Co-Authored-By: Claude Sonnet 5 <noreply@anthropic.com>` trailer on commits made by an
  assistant session.
- No access to Railway/production from an assistant session beyond read-only, unauthenticated
  inspection of the public site — hand the user exact commands to run themselves for anything that
  needs Railway CLI/dashboard access (the CLI's OAuth token was expired at the time of this
  release; re-authentication is an owner action). Never guess or use real member/admin credentials,
  even locally.

**Update (2026-11-16) — superseded by this note, not re-verified above:** local `HEAD` =
`origin/main` = **`7699cc6f336537cba1141020a20d96146ed31295`** (`7699cc6`), confirmed by
`git rev-parse HEAD` / `git rev-parse origin/main` matching immediately after the push. Everything
in this section above is the `a157d7a` release's own record and is left as-is; see §17 below for
what landed between `a157d7a` and `7699cc6` (Family Tree Cascade, Account Recovery, LBE, the
synthetic demo route, Q-Cards, and the family-invite/member-list fixes).

**Second update (2026-11-16, later the same day):** local `HEAD` = `origin/main` =
**`a6abe6859a71b7a6f6f10b805065070b5f1beef0`** (`a6abe68`), same confirmation method as above. See
§18 below for what landed between `7699cc6` and `a6abe68` (the Q-Punch cascade from Village to
Earth, Upper House Sovereignty / the People's Vote, `geography_core.py`, and the Contextual Help
System).

---

## 15. Next-phase handover instructions for the phone application

**The website feature-development phase is complete and closed as of this handover.** Current
website state: `Qumanity_DPG`, branch `main`, `origin/main` = **`a157d7af01e1e5791de6e2449cde2945652c8659`**
(see §14 for the full release detail). The next phase is the **phone application**
(`qumanity-app` / `Qumanity_App`, a separate repository, React Native/Expo). This section is
written so a new development conversation can start the phone-app phase from this document alone,
without depending on any prior chat history.

**This is a continuation, not a greenfield start.** The phone app already has substantial,
previously-shipped work against this same backend — do not re-implement any of the following,
only extend it: sign-in and registration (`mobile/src/app/register/*.tsx`), Global Account
registration (Present Location picker with no `onlySubcontinent` restriction, `is_global_account`
consumption — see below), the Dashboard's Public-tab filtering, Q-Punch election display
(`mobile/src/components/ElectionCard.tsx` + `electionCard.logic.ts`), and the "Account IDs" screen
(`mobile/src/app/account-ids.tsx`, which already calls the Path A account-ID-request flow
described below). The living plan for this work is `Qumanity_App/docs/WEB_TO_APP_MIGRATION_PLAN.md`.

*Update, 2026-12-04: the website moved on after this section was written (Public ID unification,
onboarding checklist, profile add-vs-change, search, explore, the Back Office). The API changes the
app needs are listed in `docs/PHONE_APP_MIGRATION_PLAN.md`, summarised in §23.7. The Back Office
and Explore are web-first.*

### What is implemented on the website and verified, as of this release
- Global Account registration and classification (§9.3): a Public Account (present location in
  one of the 10 Sub-continent countries) vs. a Global Account (any other country) is decided
  **server-side only**, derived live from `present_location_json` by
  `account_core.account_access_type()` — never a client-supplied flag, never a persisted column.
- The shared present-location validator, `account_core.validate_present_location_change()`, now
  gates **every** path that can write `users.present_location_json` after registration — both the
  website's profile-change-request flow and the account-ID-request flow below (the C1 security
  correction, §9.3) — enforcing full geography-ancestry validation and a hard Global↔Public
  boundary lock in both directions.
- Election/Q-Punch winner-tally correctness (Task 1B, §9.3): a closed cycle's winners are now
  always recomputed from current votes, not frozen at first observation.
- All of the above verified by 1,370 passing backend checks (33 files; *24 December 2026: now 106 test files, see §24*) and the cross-repo checker
  (156 passed, 1 pre-existing unrelated failure — see "Known API/test limitations" below), and
  confirmed live on production by direct, read-only inspection of the deployed `/register` page
  and `register.js` (§9.3, §14).

### API contracts the phone app must reuse (not redefine)
- **Sign-in/registration**: `POST /login` and `POST /api/auth/register`, both with `client: "app"`
  to receive `{token}`; every subsequent call carries `Authorization: Bearer <token>`. See
  `docs/phone_app_api.md` (identical copy in both repos) for the full, currently-accurate contract
  table — it documents the sign-in flow, `GET /api/me`, the Account-IDs endpoints, and the Q-Punch
  election endpoints in detail; this handover does not duplicate that table.
- **Account classification**: `GET /api/me` returns `is_global_account: boolean`, derived
  server-side exactly as described above. The app must treat this as authoritative for UI
  decisions (e.g., hiding the Public tab) but must **never** assume it also grants or denies any
  specific permission — every backend permission check (board access, Q-Punch eligibility)
  re-derives its own authorization independently from `present_location_json`, not from this flag.
- **Account-ID requests ("Path A")**: `POST /api/people/account-ids/request` (submit) and
  `POST /api/admin/account-ids/<id>/decide` (admin approve/reject) — already called by
  `mobile/src/app/account-ids.tsx`. As of this release, **both** steps run the same shared
  validator described above: a request that would cross the Global↔Public boundary, or whose
  geography doesn't correctly nest, is rejected (400) at submission, and re-validated again
  (independently of what passed at submission) at approval. The app's existing generic
  `try`/`catch` error handling on this screen already surfaces a rejection correctly — no app
  change was needed for this fix and none is required now.
- **Q-Punch election data**: `GET /api/qpunch/village`, `GET /api/election/status`,
  `POST /api/election/nominate`, `POST /api/election/vote` — all already integrated
  (`ElectionCard.tsx`). `winners.male`/`.female` are **name strings**, never user ids, and
  `votes`/`winners` are `null` until the cycle's status is `"closed"` — the app must keep
  displaying these fields exactly as the backend sends them, never computing a winner or detecting
  a tie independently (there is no backend-exposed "tie" signal to read; ties are resolved inside
  `election_core._ensure_tallied()` before the response is built).

### Identity and account-type distinctions
- Identity is the 9-digit Private ID + 5-character PIN; this is the one identity system. The phone
  app must not introduce a parallel one.
- Account type (Public vs. Global) is a **derived classification**, not a stored account "kind" —
  see above. A Global Account has `present_location` stopping at Continent+Country; a Public
  Account has the full Zone→Village chain available (though not all levels are mandatory).

### Geography hierarchy and stable location-ID requirements
- Eight nested levels: Village → Tehsil → District → State → Zone → Country → Continent → Earth
  (§4) — except a Global Account, whose Present Location deliberately stops at Country. The app
  must read and write the same dotted location IDs this backend already uses (e.g.
  `CS.DL.3.4.1A`), never mint its own location identity scheme. `mobile/src/api/locations.ts`'s
  `childrenOf()`/`toStruct()`/`isComplete()` already implement this correctly for both a Public and
  a Global Present Location — reuse them, don't reimplement.

### Permission and authorization rules
- Every authorization check (Board access, Q-Punch nomination/voting) is enforced **server-side**
  and re-derives its own rule from the member's actual stored `present_location_json` — the app
  must never assume a client-side account-type flag is sufficient to gate a feature; always let the
  server's own response (200 vs. 400/403/404) be the real gate, and treat the client-side tab
  hiding as a convenience, not a security boundary.

### GPS consent and privacy requirements
- GPS/location consent follows the existing versioned-consent model already implemented
  server-side (§6, §7.1, §12) — the app must not introduce a separate, mobile-only consent flow.

### Q-Punch election restrictions
- Q-Punch (Village Council election) reachability remains **village-only** (§9.2) — a Global
  Account, and a Public Account with no resolved village, are never eligible, enforced by
  `election_core._present_village_id()`'s independent re-check of `account_access_type()`.

### Known API/test limitations (verified, not assumed)
- The cross-repo checker's one remaining failure, `"board shows the post, score and vote state"`,
  is pre-existing, unrelated to Global Account/Q-Punch, and tracked separately — it is **not**
  fixed and should not block phone-app work, but should not be mistaken for a Global-Account- or
  election-related regression if it's ever investigated.
- Railway's own deployment metadata (build logs, exact deployed SHA, health-check result) has
  **not** been independently verified by an assistant session for this release — only the live
  site's actual served content was checked. Confirming Railway's own record is an owner action.

### Deferred website improvements (not blockers to this phase, see §13 for the full list)
No Report/Block-member mechanism; no Privacy Policy/Terms of Service pages; no self-service data
export/delete; no minimum-age/parental-consent gate; some public demographic routes show village
member names pre-sign-in; `dpg_evidence/ARCHITECTURE.md` drift; stale route/table counts in
`API.md`/`ARCHITECTURE.md`/`DATA_MODEL.md`; India location deduplication unexecuted; OSM proximity
worker's Overpass usage not load-tested; councils above village can't yet receive/initiate
messages; Qmail has no delete-on-request path.

### Work intentionally paused by the owner
Qumanity Lok LLP's registration (and the resulting copyright/trademark/domain transfer) — pending,
unrelated to code, explicitly not a development task.

### Phone-app-specific next steps
Continue the existing `Qumanity_App/docs/WEB_TO_APP_MIGRATION_PLAN.md` plan from wherever it was
left — this handover does not re-litigate that plan's own phase numbering. Any new phone-app work
should be scoped and approved the same way the website work in §9.3 was (explicit, narrow task
authorization; no unilateral staging/commits/pushes).

### Where to start inspecting
`account_core.py` (the single source of truth for classification and present-location
validation), `app.py`'s `api_auth_register()`/`_profile_for()` (registration and the `/api/me`
shape), `social_core.py`'s `request_new_account()`/`decide_account_request()` (Path A),
`election_core.py`'s `_present_village_id()`/`_ensure_tallied()` (Q-Punch eligibility and
tallying), and, in the phone-app repository, `mobile/src/api/qumanity.ts` (the full typed API
client) and `docs/phone_app_api.md` (the living API-contract reference, identical in both repos).

**Open design/legal items the phone app project must respect, not re-decide on its own**: Q-Punch
reachability remains village-only (§9.2); the India location deduplication plan remains
unexecuted (§4); the DPG evidence pack has known, uncorrected drift (§10); Qumanity Lok LLP
registration (and the resulting copyright/trademark/domain transfer) is still pending (above).

---

## 16. Pre-Launch Fixes — November 2026

A separate, narrowly-scoped pre-launch task (six owner-identified issues) on top of the Global
Account/C1 release above. Three files changed; everything else below was investigated and found
either already correct or deliberately left alone.

### Registration styling — root cause found and fixed
**Root cause**: `static/css/style.css`'s global `html, body { height: 100%; background: var(--qm-bg); }`
caps `body`'s painted box at the viewport height. On any page taller than one screen — every
cosmic-themed page, registration most visibly — the content below that point falls through to
`<html>`'s own background (the original light cream, `var(--qm-bg)`), which is exactly the
reported "white background at the bottom." Confirmed live, not assumed: `body.offsetHeight` was
221px against a real `scrollHeight` of 2348px.
**Correction**, in `static/css/cosmic.css`'s existing shared selector
(`body.qm-about, body.qm-cosmic-dashboard, body.qm-cosmic-register`): `height: auto;
min-height: 100vh;`. This is the one targeted fix — `<html>`'s own background was deliberately
left untouched, since with `body` now full-height it is never visible regardless of its color.
**Verified**: desktop and 375px mobile visual checks (local dev server, screenshotted at the
bottom of the page after scrolling) both confirmed the white area was gone; `body.offsetHeight`
now equals `scrollHeight` exactly at both widths.

### Provisional locations — already implemented; one styling bug fixed
The Tehsil/Village "Can't find my Tehsil?/Village?" crowdsourced submission workflow
(`templates/register.html` + `static/js/register.js`'s `QMProvisionalLocations` module,
backed by `provisional_location_core.create_provisional_tehsil()`/`create_provisional_village()`)
was **already fully implemented** before this task — not built here. The existing geography-
ancestry validation, duplicate-prevention (normalized-name + parent match, with a clear rejection
message), `status='provisional'` (never auto-verified), and existing activation-threshold rules
were all read and confirmed correct, and were **not** modified. The only defect found was
cosmetic: the confirmation message's hardcoded `color: #6a5200` (register.css, written for a
light page) was confirmed live to render as near-unreadable dark brown against this dark theme.
Fixed with one rule in `cosmic.css`: `body.qm-cosmic-register .qm-provisional-confirm-msg { color:
var(--qm-accent-gold); }`. **No backend or JavaScript change was required or made for this task.**

### Tri Nagar — owner decision: leave both entries unchanged
`scripts/audit_india_master_locations.py` (read-only, already in the repository) confirms exactly
one Tri Nagar name collision in `Qumanity_Master.json`: two **different** tehsils under district
"Chandni Chowk" — `CS.DL.7.4` (12 villages) and `CS.DL.7.14` (23 villages) — sharing a display
name. This is not a duplicate record; both contain real, distinct geographical data. A pre-existing
script, `scripts/add_ganesh_pura_tri_nagar.py`, already documents this exact situation and quotes
the Founder's own prior ruling: *"The duplicate names are a known issue, but they are not this
task."* **Owner decision (2026-11-09): both entries are retained exactly as they are.** Neither
was merged, renamed, or deleted; their villages, ids, parent relationships, and references were
not touched; no location-cleanup or migration script was run against them. **This is recorded
here as a known, deferred geographical naming/data-quality issue — explicitly not a launch
blocker.**

### Navi Mumbai — already complete, re-verified
Ghansoli, Vashi, Nerul, and the other Navi Mumbai nodes added by `scripts/add_navi_mumbai_locations.py`
were already present, from a previous session, in: the real `Qumanity_Master.json`
(`~/Desktop/0_Earth/Qumanity_Master.json`), the committed derived file
`static/data/subcontinent_districts.json` (confirmed via `git diff` — zero changes), the live
`india_villages` SQLite table, and the actual registration API (`GET /api/subcontinent/districts`).
**No location data was changed in this task** — the insertion script was read, not re-run.

### Navigation — two items removed from exactly where they existed, no broader redesign
The site has two separate, unrelated navigation patterns — `home.html`'s own `#hm-links` nav
(Vision/How it works/Identity/Governance/Qoins/Roadmap/Explore the Future/About) and the shared
`qm-header-actions` component used by `about.html` and five other pages (which, on `about.html`,
was Home/Elements/Login/Register). Neither matched a literal "Home/Login/Register/About"
four-item target as a whole, so rather than redesign either pattern, exactly the two named items
were removed from exactly where they existed:
- **"Explore the Future"** removed from `home.html`'s nav (the single `#hm-links` markup reused
  for desktop, mobile, and the collapsed/burger menu via CSS/JS toggle — one edit covers all
  three). Retained as a homepage hero content CTA, next to "See who's here."
- **"Elements"** removed from `about.html`'s `qm-header-actions` nav, leaving
  Home/Login/Register. "Explore the Future" was added there too, as an About-page hero content
  CTA next to "Read the story." The `elements_dashboard` route/page and the one unrelated
  "Elements" footer link on the homepage were left untouched.
**No broader navigation redesign was performed** — the other five `qm-header-actions` pages
(dashboard, qmap, qmail, founders_message, the two copyright pages) never had Elements or
Explore the Future in them and were not touched.

### Deferred work, confirmed not attempted
No redesign of the 3D Explore the Future slides/engine/assets. No address-parser or pincode-lookup
code. No broader India-geography cleanup beyond the (deliberately deferred) Tri Nagar item above.

### Verification and release
- **Implementation commit**: `7840ebb` — `fix: complete pre-launch styling and navigation
  updates` — exactly `static/css/cosmic.css`, `templates/home.html`, `templates/about.html`.
- **Handover commit**: this documentation update, committed separately immediately after the
  implementation commit (see `git log` for its exact hash — not self-referenced here, since a
  commit cannot record its own hash in its own content).
- **Regression**: re-run in full against the implementation commit (`7840ebb`), not assumed from
  an earlier report — **35 test files, 1,467 checks, 0 failures**, every file exiting 0. The
  specifically-named suites all independently confirmed: `tests/test_provisional_locations.py`
  (76/76), `tests/test_global_account.py` (136/136), and the two unrelated, pre-existing
  retired-account suites `tests/test_app_token_auth.py` (25/25) and
  `tests/test_browser_session_auth.py` (72/72) — run only to confirm they still pass, never
  staged or committed as part of this release.
- **Production verification**: local dev-server verification (desktop + 375px mobile, screenshot-
  confirmed) is **not** the same claim as production verification. Whether this release was pushed
  and deployed, and what was confirmed live on `https://web-production-126c3f.up.railway.app`
  afterward, is recorded in the task's own final report, not here — this document records what
  the code does and why, not a point-in-time deployment status that a later reader could mistake
  for current.

---

## Retired-Account Authentication Security — November 2026

### Implementation

The fix itself was written by a parallel session on 2026-11-09, found already present and
uncommitted in the working tree; this release inspected it, confirmed it was correct and
complete, and committed it unchanged. Two parts, both in `app.py`:

- `_app_token_auth()` (the `@app.before_request` hook that signs a request in from a `Bearer`
  token) now also selects `is_removed` alongside `pin_hash`, and refuses the request with the
  same generic `{"error": "Please sign in again"}`, HTTP 401 used for any other invalid token —
  a malformed token, a tampered signature, an expired token, and a retired account's
  previously-valid token are all indistinguishable to the caller. No hint is given that the
  account exists or was retired.
- `_retired_session_guard()`, a new `@app.before_request` hook registered immediately after it,
  drops `session["user_id"]` on every request (except `static` and requests already carrying a
  `Bearer` header, which `_app_token_auth()` already handled) when the signed-in session's account
  has since been retired. This closes the browser-session case: a signed cookie the browser
  already holds can't be revoked server-side, so the account's `is_removed` flag is re-checked on
  every request instead. Dropping `user_id` makes the request anonymous, so `login_required`
  answers with its ordinary redirect to `/login` — again, no hint of retirement.

**Critical check, resolved by analysis, not a new fix.** The task that authorized this release
asked specifically whether a malformed or invalid `Authorization` header could let a retired
account's still-valid browser-session cookie slip past `_retired_session_guard()`. Traced by hand
through every header variant: `_app_token_auth()` is registered earlier in the file, and Flask
runs `before_request` hooks in registration order; it either rejects the request outright
(short-circuiting the chain, so `_retired_session_guard()` never runs at all) or re-establishes
`session["user_id"]` to the bearer token's own already-validated identity. No bypass is possible.
This was confirmed empirically, not just reasoned about: `tests/test_browser_session_auth.py`
Section E exhaustively tries the retired account's real pre-retirement cookie against 10 distinct
`Authorization` header values (absent, its own old valid token, invalid, `"Bearer "` with nothing
after it, bare `"Bearer"`, lowercase `"bearer <token>"`, a `"Basic ..."` scheme, expired, valid for
an unknown user id, and valid for a different active account) — every one passed. No narrow
correction was needed or made, consistent with the task's own instruction to change only what the
tests showed was actually broken.

- **Security commit**: `e045cf1` — `fix(security): reject app tokens and sessions for retired
  accounts` — exactly `app.py`, `tests/test_app_token_auth.py`, `tests/test_browser_session_auth.py`.

### Regression

Full suite re-run against the committed security fix: **35 test files, 1,467 checks, 0
failures**, every file exiting 0. The four specifically-named suites: `tests/test_app_token_auth.py`
(25/25), `tests/test_browser_session_auth.py` (72/72), `tests/test_global_account.py` (136/136),
`tests/test_provisional_locations.py` (76/76) — the latter two confirmed unaffected by this
change, as expected, since neither touches token or session authentication.

### Production verification

Pushed to `origin/main` and deployed via Railway's auto-deploy. Confirmed against
`https://web-production-126c3f.up.railway.app`, in two passes — the first incomplete, the second
conclusive.

**First pass (initial deploy):** active-account bearer-token and browser-session auth both
verified working post-deploy. Retired-account rejection could not be verified yet: retiring a test
account requires writing `is_removed = 1` for it, and the only code in this repository that ever
does this, `scripts/retire_stray_demo_accounts.py`, is deliberately hardcoded to two specific
historical ids (25, 26) and refuses any other account — there is no general-purpose retirement
route or script. An assistant session has no direct production database access and no
authenticated Railway CLI session, so no unsafe database write was attempted; the owner was asked
to perform the retirement directly.

**Second pass (owner-performed retirement, same day):** the owner created one further disposable
Global Account test registration — `user_id 97`, name "QA Verify Retired", Japan — and, after an
assistant session persisted its bearer token in the browser tab's `localStorage` (so it could
still be replayed after the account was retired) and confirmed both the token and a parallel
browser session authenticated normally (`GET /api/me` → HTTP 200 for both), the owner ran
`UPDATE users SET is_removed = 1 WHERE id = 97` directly against the production database via
Railway's SQL console.

The first attempt at this surfaced a separate, important finding before it reached a real result:
the deployment active at that moment was still `f02fe6e3`, a build that predates this security fix
entirely (`e045cf1`/`278f54a` had been pushed but not actually redeployed) — replaying the token
against stale code understandably still returned 200. **This is the reason this section states
explicitly, for any future release, that deployment must be confirmed by commit hash on the
Railway dashboard, not inferred from a successful `git push` or a bounded time-based wait** (the
technique used earlier in this release, which this incident shows is not sufficient on its own for
a change with no visible static-asset fingerprint). Once the owner redeployed from `main` and
re-ran the retirement SQL, the real test was performed:

- **Bearer-token rejection — CONFIRMED.** Replaying user 97's original pre-retirement token
  against `GET /api/me` returned **HTTP 401**, body `{"error": "Please sign in again"}` — no
  profile data, no hint the account exists or was retired.
- **Browser-session rejection — CONFIRMED, by its actual (not literal) contract.** Replaying user
  97's original pre-retirement session cookie against `GET /api/me` did not return a literal `401`
  JSON body; `/api/me` is decorated `@login_required` (session-based), and `_retired_session_guard()`
  drops `session["user_id"]`, which makes the request anonymous to `login_required` — so the
  server issued an HTTP redirect to `/login` (confirmed with `fetch(..., {redirect: "manual"})`,
  which reported `type: "opaqueredirect"`, i.e. a real redirect occurred). This is exactly the
  documented, intended design (§ Implementation above), identical to what any signed-out visitor
  gets, with no account data and no retirement hint disclosed either way.
- **Registration**: confirmed still operational throughout (ten disposable test registrations
  across this whole verification effort, see below).

**Residual test data**: ten disposable Global Account test registrations were created on
production across this verification effort, every one using Japan as both birth and present
location specifically to avoid touching any real India/Q-Punch data: user ids 94–103. Of these,
only **user id 97** ("QA Verify Retired") was actually retired (`is_removed = 1`), by the owner, as
test evidence for this section — its retired status is left intact deliberately, not reversed. The
other nine (94, 95, 96, 98–103) remain ordinary, unretired Global Accounts with no further
significance; none was modified beyond its own registration, and no real member account was
touched at any point.

### Email delivery — an incidental finding, not part of this fix

While registering disposable test accounts for the check above, `send_registration_notification()`
(unrelated to authentication — see [email_core.py](../email_core.py)) was found to be completely
silent in production: `RESEND_API_KEY` was missing from Railway's environment, so every
registration's admin-notification email was a silent no-op. Fixing this took three attempts, each
diagnosing a real, independent cause rather than guessing twice at the same one:

1. Resend's HTTPS API (the module's original transport) — once the missing key was added, every
   request was rejected by **Resend itself** with a 403 from Railway's egress IP (an IP-level
   restriction on Resend's side).
2. Resend's SMTP relay (`smtp.resend.com:587`, STARTTLS) — switched to on the reasoning that an
   HTTPS-specific restriction wouldn't apply to SMTP; instead, this failed differently, with a
   `TimeoutError` connecting to port 587, because **Railway's own network firewall blocks outbound
   SMTP entirely**, independent of which provider is on the other end.
3. **SendGrid's HTTPS API** (port 443, the same port every other outbound call this app makes
   already uses) — committed as `147f833` (SMTP attempt, superseded) and `3a6ecd3` (SendGrid,
   final). Verified live: a test registration (`user_id 103`) produced, in Railway's logs,
   `EMAIL_SEND_ATTEMPT operation=registration to=f***@qumanity.in` followed by
   `EMAIL_SEND_SUCCESS operation=registration status=202 message_id=je7-PGkAQ0CdWKuJ46haVA`, and
   the notification email was confirmed received by the owner in `founder@qumanity.in`.

`tests/test_email_core.py` was rewritten alongside each transport change (now mocking
`urllib.request.urlopen` against SendGrid's endpoint/payload shape) and currently covers 38 checks,
0 failures. This whole thread was never part of the retired-account security fix's own acceptance
criteria — it surfaced only because disposable test registrations for the security check happened
to trigger it — and is recorded here for completeness, not as a reason this release was blocked.

### Phone App implications

The website backend remains the sole source of truth for authentication and account-retirement
state; the Phone App must not invent its own token-expiry or account-status logic. The Phone App
Chat can treat a locally cached token exactly as it already does for any other 401 — no app-side
change is required, since the app only ever consumes `/api/me` and the existing 401 contract, both
confirmed unchanged (for an active account) and now confirmed correctly enforced (for a retired
one) by this release. The email-delivery fix above has no Phone App implication at all — it is a
website-side admin notification the app never calls or depends on.

### Final website status

**Qumanity Website Development Phase: COMPLETE.** The retired-account authentication fix is
committed (`e045cf1`), regression-tested (97 dedicated checks plus the full 1,467-check suite, 0
failures), deployed, and — per this release's own explicit closing condition — directly verified
against a real retired production account (`user_id 97`): its original bearer token now returns
HTTP 401, and its original browser session is now treated as anonymous, both with no data or
retirement hint disclosed. Active-account authentication, registration, and (incidentally) admin
email notifications are all confirmed working on the same production deployment. No further
retired-account work is anticipated; the email-transport history above is recorded for context,
not as an open item.

---

## 17. Family Tree Cascade, Account Recovery, LBE, the Synthetic Demo, Q-Cards, and Family-Invite/
    Member-List Fixes — November 2026

Backend work continued on `Qumanity_DPG` after §16's "Website Development Phase: COMPLETE"
declaration above — not a reopening of that phase, but ongoing Phone App backend support plus
independent Family Tree correctness work. Nine commits, `a157d7a..7699cc6`, summarized here;
§14's own git-state record above is left as the `a157d7a` release's own point-in-time snapshot,
not rewritten.

### Family Tree Cascade (`21d4016` — *family tree cascade, recursive count, and nuclear-only
recovery*)
- `family_core.recursive_member_count(conn, group_id)`: the actual "how many people does this
  unit's cascade reach" figure — founders, sons' households recursively (via
  `husband_parent_group_id`, the Daughter Rule), and unmarried daughters. This is what the Family
  Tree screen's unit card shows, and (per §17's own later fixes below) is now also what the
  Members modal's list length matches.
- **The gender-blind sync fix**: `_sync_family_membership()` used to auto-leave every married
  child out of their birth unit regardless of gender. Corrected to the real-world rule — a married
  **son** stays an active member of his birth unit (patrilocal); a married **daughter** still
  leaves hers (she joins her husband's).
- `founder_is_deceased` (`{"husband": bool, "wife": bool}`) added to the unit brief
  (`_group_brief()`), read live off `family_nodes.is_deceased` per founder — the Family Tree card's
  own 🕊️ marker source. Dormancy itself (both founders deceased) is unchanged — still
  gender-symmetric.
- `family_recovery_core.py` (new, 639 lines) + migration `037_family_recovery.py`: Rule 5 of the
  account-recovery-by-relationship flow, amended to accept a claimed relationship of parent, child,
  sibling, or spouse only — **grandparent and grandchild are refused**. Only the grandparent case
  had a dedicated test in this commit (the commit message says so explicitly); grandchild coverage
  landed later, as its own task (§17's Task 4 cross-reference: `tests/test_family_recovery.py`).

### LBE (`99106ce` — *add LBE with location search, full-screen boards, bottom dock, and audit
logging*)
Location-Based Exploration for the Admin Panel dashboard: a location search box, full-screen board
views, a bottom dock for switching between open boards, and audit logging of what an admin
viewed. `app.py` (+213), `static/js/multiview.js` (rewritten, 298 lines touched),
`static/css/dashboard.css`, `templates/dashboard.html`, plus migration `036_admin_location_views.py`
(the audit log table). The pre-existing Admin Panel itself (`e4750e4`, council-scoped queue — see
the module table in §5) predates this handover's own `a157d7a` baseline and was already documented
there; LBE is additive to it, not a replacement.
*Correction, 2026-12-04: LBE has been removed (`207a752`). `multiview.js`, the dashboard modal and
dock, and the `/api/admin/lbe/*`, `/api/admin/board/<level>` and `/api/admin/viewable-locations`
routes are gone. Its replacement is the Back Office Location Explorer plus `/explore/<id>` (§23.2).
`admin_location_views` is kept as history and is no longer written; board opens are now logged
in `staff_actions`.*

### Phase C Account Recovery (`4fef612` — *add account recovery intake and admin panel recovery
workflow*)
A member-facing recovery intake flow plus the Admin Panel's own recovery-request workflow to act
on it: `admin_queries_core.py` extended, `app.py` (+487), migration
`038_account_recovery_fallback.py`, and `docs/phone_app_api.md` gained its own recovery section
(the Phone App's contract for this flow). `tests/test_account_recovery_fallback.py` (505 lines, new).

### The Synthetic Demo Route (`cee7356` — *add public synthetic demo at /demo/rohini-sector-24*)
A public, unauthenticated demo page at `/demo/rohini-sector-24` built entirely from synthetic data
(`demo_data.py`, new, 213 lines) — no real member data is reachable through it. New template
(`templates/demo_rohini_sector_24.html`), stylesheet (`static/css/demo.css`), and its own test file
(`tests/test_demo_rohini_sector_24.py`, 270 lines). Intended for pitch/demo purposes, not a feature
real members use.

### Q-Card Backend (`15bccc8`, `fbb5546`)
A physical card carrying a QR-encoded, unguessable token that lets a member sign in without typing
their 9-digit Private ID — full design reasoning in `docs/qcard_phase1_2026_11_15.md`.
- **`15bccc8` — scan-to-login, token-hash at rest, enumeration-safe resolve.** Migration
  `039_q_cards.py` (the `q_cards` table: `token_hash`, `status` ∈ {`pending_payment`, `active`,
  `revoked`, `replaced`}, payment fields, `delivered_at`, `free_reason`). `q_card_core.resolve_token()`
  is a single indexed query with an identical code path for a valid and an invalid token — timing
  safety by construction, not by table size. `GET /api/card/<token>` returns a first name only for
  a valid active card, an identical generic refusal otherwise. `POST /api/card-login` takes the
  token plus the member's existing PIN, reusing `verify_user_pin_and_login()` — no second PIN
  scheme introduced. A replaced card's old token is refused outright (never forwarded to the
  replacement), so a found lost card can't be used to keep logging in.
- **`fbb5546` — admin actions, free-eligibility derivation, status-transition enforcement.** Six
  admin routes under `/api/admin/q-cards/` (mark paid, mark free, mark delivered, revoke, replace,
  list pending), gated by the global `_is_admin()` Founder/Admin check, not the broader
  council-scoped panel gate — money and free-grants stay with the Founder. Free eligibility is
  derived, never admin-supplied, across three categories: the Admin themself, the Admin's own
  family (reusing the Family Tree cascade above — `family_core.recursive_member_node_ids()`, a new
  sibling of `recursive_member_count()` returning the actual node-id set instead of a count, so a
  specific person's membership can be tested), and the pilot village council
  (`announcements_core.is_council_member()`). Status transitions are enforced at one Python
  `_set_status()` choke point — there is deliberately no SQL `CHECK` constraint, so this is the
  only enforcement, present in every writer (no un-revoke, no un-replace, no paid → unpaid).

### Family-Invite and Member-List Fixes (`3cfc20b`, `fd241f9`, `7699cc6`)
Three related fixes, found during Phone App integration testing against the Family Tree API:
- **`3cfc20b` — structured, consent-gated `family_relation_invite`.** When the Family Tree wizard
  matches a name to an existing Qumanity account, `family_core.notify_to_activate()` no longer
  sends a plain chat message that silently links the match with no approval step. It now queues a
  structured `people_requests` row (`kind='family_relation_invite'`) carrying `from_user_id`, the
  matched unit's `group_id`, a `target_node_id` pointing at a **fresh placeholder** (never the
  matched person's real node), and the slot's relationship label. Nothing claims or links the real
  node until the matched person explicitly accepts via the existing
  `/api/people/inbox/<id>/decide` route; declining leaves the placeholder untouched. `social_core`
  gained `inbox_history()` (`GET /api/people/inbox?include=history`) so an answered request no
  longer just disappears from the recipient's view.
- **`fd241f9` — the cascade members list and the 'admin'/'member' role fix.**
  `family_core.group_members_for()` now walks `recursive_member_node_ids()` instead of the flat
  `family_group_members` chat roster, so the Members modal's list length always matches
  `recursive_member_count()` on the same unit (previously a card could read "8 members" while its
  own Members sheet showed 3). Unclaimed tree placeholders are now included in the list, returned
  with `claimed: false` and `user_id: null`. The old three-way `'founder'/'admin'/'member'` role
  label is retired — `role` is now strictly `'admin'` or `'member'`, from
  `family_core._is_admin_of_group()` for that specific unit, never the raw `is_admin` column or
  founder-node membership alone. **Confirmed, deliberate trade-off**: a chat member added via the
  generic "Add Member by Public ID" invite who was never placed in the tree graph (no self-node) no
  longer appears in this cascade-based list — the Family Tree is the source of truth; they must be
  linked in the tree to be counted. **Confirmed, deliberate interaction**: a user who created their
  own parents' unit (common — whoever activates first founds it and gets `create_group()`'s
  creator-admin grant) correctly shows `role: 'admin'` there too, even though they are not a
  founder of that unit — `_is_admin_of_group()` is unchanged and is the intended single source of
  truth for this field.
- **`7699cc6` — `is_deceased` for unclaimed placeholders.** The one gap the above surfaced:
  `_unclaimed_member_row()` now also selects and returns `is_deceased` from `family_nodes`, so the
  Phone App's 🕊️ marker renders for a deceased founder even before anyone has claimed their node —
  matching what the Family Tree card already showed via `founder_is_deceased` above.

### Regression and release
Full suite re-run clean after every commit above (most recently 40 test files, 0 failures, after
`7699cc6`). All nine commits pushed to `origin/main`; see the §14 update note above for the
confirmed `HEAD`/`origin/main` match (`7699cc6`). Not yet reflected in `docs/MASTER_STATUS.md`,
which still records the `a157d7a` release as current — due for its own refresh pass.

---

## 18. Q-Punch Cascade, Upper House Sovereignty, the Geography Helper, and the Contextual Help
System — November 2026

Ten more commits landed between `7699cc6` (§17's own closing point) and the current `HEAD`
(`a6abe68`) — summarized here in the same spirit as §17: what shipped, why, and what's still open.
**Q-Card Backend is not repeated here** — it's already fully documented in §17 above
(`15bccc8`/`fbb5546`); nothing about it changed in this window.

### Small, self-contained fixes (`c6cb6b3`, `be22ac4`, `95dccc6`, `dd18516`)
- **`c6cb6b3` — the "Groups" rename.** The Collective Board's "Groups" button/drawer now reads
  "Local Areas" at Village level and "Sub-Groups" at Tehsil and above — wired into `board.js`'s
  own `applyLevel()`, the single existing place that already reacted to a level change.
- **`be22ac4` — `GET /api/app-version`.** A hand-maintained `LATEST_APP_VERSION` constant plus a
  public route returning `{"latest_version", "download_url"}`, for the Phone App's own
  (separately built) update-check UI to poll.
- **`95dccc6` — the missing grandchild test for Rule 5.** `21d4016`'s own commit message had
  flagged this as a follow-up; `tests/test_family_recovery.py` now asserts a grandchild is
  refused as a recovery verifier, the exact inverse of the existing grandparent case.
- **`dd18516` — the Statistics Dashboard upgrade.** Fixed a real bug — Flask's `jsonify()`
  alphabetizes dict keys on the wire, confirmed directly (`jsonify({"male":11,"female":7,
  "both":0})` → `{"both":0,"female":7,"male":11}`), which is why "Third gender" rendered before
  "Female"/"Male" — and replaced the raw-list Gender/Age/Element/Zodiac panels with a horizontal
  bar chart, a vertical column chart, and two SVG donut charts (a ~30-line stacked-circle helper,
  no new dependency). Small-count suppression (`"<5"`) is handled honestly throughout: a
  suppressed slice gets a fixed placeholder wedge size, never a fabricated percentage, and the
  whole panel hides outright (not just the numbers) when `total_humans` itself is suppressed.

### Q-Punch Cascade: Village-only to Tehsil-through-Earth (`5fbf229`, `60bbde7`, `2ae7cb6`, `b3369b0`)
Four commits, each shown as a diff and approved as its own phase before the next began.

**Schema and the geography helper (`5fbf229`).** `election_cycles` gained a `level` column
(`NOT NULL DEFAULT 'village'`, so every pre-existing row keeps meaning exactly what it already
did). Two new tables, `qpunch_councils` (one row per location/level/term) and
`qpunch_council_members` (the 8 seats under it — 1 Male + 1 Female per element), hold the
Tehsil-and-up council data; `village_council` itself is untouched, still its own 12-sign-seat
shape. **`geography_core.py`** (new module) answers "what are the direct child locations of X" —
`get_children(conn, level, location_id)` — needed because a Tehsil's own Lower House is "every
currently-serving council member across the villages under it," which first requires knowing
which villages those are. Two different lookup mechanisms live inside it, because the real data
genuinely differs: Continent→Country, Country→Zone, Zone→State and State→District all read the
same static JSON files the registration dropdowns already use (reused, not duplicated);
Tehsil→Village is a direct SQL lookup against `india_villages.tehsil_id`, the dedicated indexed
foreign key already built for exactly this — not a string match against the id, even though
today's ids happen to share a dot-prefix that could tempt one. (One place this module *does* rely
on that dot-prefix: recovering a district's own owning state from its id, since
`subcontinent_districts.json` nests districts under their state with no flat index of its own.)

**Election logic (`60bbde7`).** `get_lower_house(conn, level, location_id)` — the voting pool one
level up, computed live every time, never stored. `nomination_eligible()`/`voting_eligible()`/
`nominate()`/`cast_vote()` are all generalized in place (branching on `cycle["level"]`), with
`level='village'` (the default everywhere) taking the exact original code path unchanged — no
existing caller needed to change. A Tehsil-and-up cycle elects all 8 seats at once in a single
multi-year term (not 12 staggered per-sign cycles like village), tallied by plurality per
(element, gender) into `qpunch_councils`/`qpunch_council_members`. Votes land in a **new** table,
`qpunch_cascade_votes`, not the existing `election_votes` — a Lower House voter casts up to 8
ballots per cycle (1 Male + 1 Female, per each of 4 elements, with no "your own element"
restriction), which `election_votes`'s own `UNIQUE(cycle_id, voter, gender)` constraint was never
built to allow, and SQLite cannot widen a `UNIQUE` constraint on a live table in place. A
quarterly rotation engine (`_quarter_bounds()`/`_current_quarter()`/
`ensure_head_approval_current()`) splits each council's own term into 4 equal(-ish) quarters, one
element active at a time in Fire→Earth→Air→Water order, and resolves that quarter's Head: the
active element's Male candidate needs ≥51% of an Upper-House approval vote
(`qpunch_head_approvals`/`qpunch_head_approval_votes`, a new, separate yes/no referendum table —
again not a reuse of an existing votes table, since this is a single-candidate referendum, not a
pick-one-of-N election); short of 51%, the Female holds Head for that quarter by default.

**A real, caught-and-fixed bug**: the first draft of `current_cycle_for_location()` copied
village's own "recompute the window fresh every call" pattern — safe for village only because
`_sign_window()` is a pure function of the calendar (the same sign + today always gives the same
window). A first-ever Tehsil+ cycle's `nomination_start` has no such anchor; recomputing it from
`today` on every later call silently pushed a live nomination window forward every time the
function was read with a later date, making the cycle impossible to ever close. Found while
writing the verification script (votes kept failing "not open" after the window should have
passed) — fixed by reading a live cycle's *stored* dates once it exists, only creating a new
cycle once the previous council's own term has actually ended.

**Upper House Sovereignty / the People's Vote (`2ae7cb6`).** A correction mid-build: the Upper
House isn't just a one-time 51%-approval gate on the Male Nayak — it's the ultimate sovereign at
every level, and Head Approval is one *specific, standing instance* of that general power, not
the whole of it. `initiate_people_vote()`/`cast_people_vote()`/`tally_people_vote()` (new tables
`qpunch_people_votes`/`qpunch_people_vote_ballots`) let any member of a location's own population
call a direct referendum on anything; a PASSED vote (≥51% of ballots *cast*, the same share Head
Approval uses, not a turnout/quorum rule — a quorum would make a large population's own People's
Vote functionally impossible to pass) is recorded as binding on that location's council. Vote
counts stay hidden while a vote is open, matching `election_summary()`'s own existing
`show_votes` convention (no running tallies mid-vote, to avoid bandwagon effects). **Enforcing a
passed vote against the council's own actions is explicitly a separate, later task** — this phase
only builds the record.

**Frontend (`b3369b0`).** The Q-Punch modal's `openQp()` now fetches the cascade status/candidates
endpoints for any level above village and renders the 8-seat election, the active council and its
rotation roster, and the Head-Approval ballot; a separate, level-agnostic People's Vote card
(referendum text, Yes/No ballot, or the resolved outcome, plus a "Start a People's Vote" form)
appears for every level, village included. `tests/test_qpunch_cascade.py` and
`tests/test_people_vote.py` are both committed, covering the full election/tally/rotation/
approval and initiate/cast/tally/hidden-counts/residency-refusal flows respectively.

**New API routes**: `GET /api/election/status` / `GET /api/election/candidates` (both generalized
with optional `?level=&location_id=`, falling straight through to the original village response
when omitted — no existing caller affected), `POST /api/election/nominate`, `POST
/api/election/vote` (dispatches on payload shape: `council_id` present means a Head-Approval
ballot, otherwise a cascade seat vote), `POST /api/people-vote/initiate`, `POST
/api/people-vote/cast`, `GET /api/people-vote/status`.

**Known gaps, not yet built** — named explicitly in the task briefs that authorized this work,
not discovered later: enforcement of a passed People's Vote against the council's own decisions;
the Mentor/Manager/Agent record-keeping layer; `announcements_core.is_council_member()`,
`qmail_core.QPUNCH_REACHABLE_LEVELS`, and the Admin Panel's own council-scoping are all still
hardcoded to village-only (pre-existing, already-documented gaps — see §9.2 above — not touched
by this phase, since wiring Tehsil+ councils into them is its own, separate task).

### Contextual Help System (`a6abe68`)
Hovering a major dashboard widget (the Q-Punch button, the Qoin Wallet card, the Family Tree
intro card) now reveals a small "?" linking to `/about?from=dashboard#<anchor>`; the About page
detects `?from=dashboard`, shows a "← Back to Dashboard" button (using `history.back()`, not a
fixed `href`), and auto-expands whichever `<details>` contains the target anchor before scrolling
to it. Two of the three new anchors (`#karma`, `#family-tree`, `#qmail`) needed to be placed on
the specific existing card/bullet that actually defines that topic, not a new top-level
`<section>`, since About's own content has no standalone section for Karma or Qmail; `#punch`
(the pre-`a157d7a` Governance section, linked from `home.html`'s own nav twice) was deliberately
left unrenamed rather than broken for the sake of matching an illustrative example string.
**Known limitation, accepted as a later task**: `history.back()` returns to `/dashboard` at its
default tab, not literally the exact tab the user left — the dashboard's tab selection is pure
client-side state, never encoded in the URL.

### About page additions (same day, documenting the architecture above)
Two new sections, `#q-punch` and `#q-card`, inside the existing "The governance model, in full"
and "The mechanics, in full" `<details>` blocks respectively — the real, as-built cascade (8-seat
councils, the 4-quarter rotation, Upper/Lower House, the People's Vote) alongside the original
vision's own "Recursive levels" table (whose term lengths differ from what's actually running —
both are kept, with an explicit note pointing out the discrepancy rather than silently editing
the Founder's own earlier text). The dashboard's own Q-Punch help icon now points at `#q-punch`
instead of the older `#punch`, since that's the section that actually describes what the widget
shows above village level. The "Where Qumanity stands today" status list moved "Full Quantum
Punch" and the Q-Card's backend from "Ahead" into "Live," and added a one-line mention of the
Contextual Help System itself.

### Regression and release
Full suite re-run clean after every commit in this window (most recently 43 test files, 0
failures, after `a6abe68`). Not yet reflected in `docs/MASTER_STATUS.md`, which still records the
`a157d7a` release as current (see §17's own note — unchanged, still due for its own refresh pass).

## 19. Phone App Catch-Up, the APK Release-Hosting Move, and the Tehsil Cycle-Creation Race Fix —
November 2026

Two more commits land on top of `a6abe68` (§18's own closing point) before this one: `19d2eb4`
(the About-page `#q-punch`/`#q-card` sections and this document's own §18, both already described
in §18 above) and `5bc88af` (the APK release-hosting move, §19.3 below). This section's own commit
adds one more backend fix (§19.4) alongside itself.

### 19.1 Q-Punch Cascading Elections — no change, see §18
Nothing about the cascade architecture itself moved in this window beyond the one bug fixed in
§19.4 — the full design (the 8-seat, 4-element councils from Tehsil through Earth; the
Fire→Earth→Air→Water quarterly Head rotation; the Lower House, computed live from a location's own
child-location council members, versus the Upper House, that location's entire resident
population, sovereign over it; the 51% Head Approval ballot as one standing instance of the Upper
House's general power; and the People's Vote as that power's general form — any member can call a
referendum on anything, and a PASSED vote, ≥51% of ballots *cast* rather than of turnout, is
recorded as binding, though enforcing it against the council's own decisions is still a separate,
later task) is documented in full in §18 above and is not repeated here.

### 19.2 Phone App Catch-Up (separate repo, `Qumanity_App` — read-only verification only; this
session did not touch that repo)
Three commits landed there since this document's last word on the phone app (§15), bringing it in
step with everything §16-§18 built on the website:
- **`90e10a4` — the Family Recovery screen and verifier notifications.** A locked-out member's own
  screen (`recover-family.tsx`): the request form, a tracking code, a status checker, the new-PIN
  form, and the Private ID reveal once approved. The verifying relative's Notifications screen
  gained its own "Family recovery requests" section with Approve/Deny buttons. The same commit
  corrected the "Who are they to you?" relationship-direction question to match the asymmetric
  verification logic `family_core.py` already enforces (see §17).
- **`070e069` — the in-app Update Checker.** Fetches `GET /api/app-version` (§18's `be22ac4`) on
  launch and shows a banner when a newer version is available; "Update Now" opens the download URL
  in the browser. `app.json`'s own version was bumped to 1.0.1 to match.
- **`8104645` — the phone Q-Punch UI mirroring the web's cascade.** `CascadeElection.tsx` (the
  8-seat council, the quarterly rotation, the Head-Approval ballot, candidacy) and
  `PeopleVoteCard.tsx` (the Upper House referendum), with `QPunchSheet.tsx` switching between the
  Village (zodiac) and Tehsil+ (element) displays by level. Notable for §19.4 below: this commit's
  own message says the app "sequences the status and candidates API calls to avoid a backend race
  condition during the first Tehsil election cycle" — the phone app had already built its own
  client-side workaround for the exact bug §19.4 now fixes at the source. That workaround is
  harmless to leave in place and is still a reasonable call order on its own merits, but is no
  longer load-bearing.

### 19.3 APK Hosting Strategy (`5bc88af`)
The 1.0.1 APK is 101.44 MB — over GitHub's 100 MB per-file repository limit (the 1.0.0 build,
committed directly to `static/downloads/qumanity.apk`, had been under it). Rather than Git LFS or
shrinking the build, 1.0.1 is hosted as a **GitHub Release asset** instead — release `v1.0.1`,
asset `application-c9e06518-4acb-44cb-85dc-a9a852025ae9.apk` — uploaded directly to GitHub, outside
git history entirely. `/app` in `app.py` no longer serves `static/downloads/qumanity.apk` via
`url_for("static", ...)`; it's a plain `redirect()` straight to that Release asset's URL. The old
APK file was removed from the repo (`git rm`) so it stops bloating every future clone. **Do not
commit an APK to this repository again** — any future build goes to a new GitHub Release, with
only `/app`'s redirect URL (and `LATEST_APP_VERSION` in `app.py`) updated to point at it.

### 19.4 The Tehsil Cycle-Creation Race Fix
`current_cycle_for_location()` (the subject of §18's own cycle-anchoring fix) still had one more
bug: creating a location's first-ever election cycle read `election_cycles` for an existing row
and only inserted a new one if none was found — an unguarded read-then-write. Two concurrent
requests for the same location's first cycle (e.g. two members opening the Q-Punch sheet for the
same freshly-promoted Tehsil at once) could both read "no row," both attempt the `INSERT`, and the
second would hit `election_cycles`'s own `UNIQUE (village_id, zodiac_sign, year)` constraint
(`zodiac_sign` is always `''` for a cascade-level cycle) and crash with an uncaught
`IntegrityError` → 500. Fixed by changing the `INSERT` to `INSERT OR IGNORE`, then always
re-reading the row immediately afterward regardless of which request's insert actually landed —
both requests end up agreeing on the one real cycle. A `try/except sqlite3.IntegrityError` around
the insert is defense in depth for a failure `OR IGNORE` itself doesn't suppress (e.g. a
`FOREIGN KEY` violation): logged via `logging.getLogger(__name__)` — this module's first use of
Python's `logging` module, chosen over `flask.current_app.logger` so the database layer doesn't
need a Flask app-context dependency; it still reaches stderr with zero extra configuration — then
falling back to the same re-read. If that also finds nothing, a `RuntimeError` is raised rather
than letting `None` propagate into a confusing `TypeError` several lines later. Both
`tests/test_qpunch_cascade.py` and `tests/test_people_vote.py` still pass unchanged against the
fix; neither exercises genuinely concurrent requests, so neither hit the pre-fix bug directly, but
both confirm the single-caller path is unaffected.

### Regression and release
Full suite re-run clean after this fix: 42 test files, 0 failures. Not yet reflected in
`docs/MASTER_STATUS.md` (see §17's and §18's own notes — unchanged, still due for its own refresh
pass).

---

## 20. Chat-as-Dashboard: the Rail Pivot and the 3-Strike Temporary Access System — November 2026

**Documentation gap, flagged rather than silently bridged:** between §19's own closing point
(`a6abe68`) and this section's starting point, several real commits landed that are not separately
described anywhere in this document — registration shortening and auto-issued Q-Cards, the 4-circle
zodiac chart redesign, and the Unified Chat Architecture's first two steps (`2c27111`: `chat_core.py`
itself — the read-side aggregator across six pre-existing messaging systems, live-computed
presence, and the dual Account ID design for temporary cross-location access; `b590a01`: the
original standalone, 3-column `/chat` page). None of that is repeated or reconstructed here. This
section covers only the three commits that follow `b590a01` — `734e0cf`, `d15769c`, `dd91306` — a
pivot that builds directly on `chat_core.py` rather than replacing it.

### 20.1 The Pivot: Chat Becomes the Dashboard's Home Tab
The standalone `/chat` page is retired. `templates/chat.html`, `static/js/chat.js`, and
`static/css/chat.css` are deleted outright — their content now lives inside `templates/dashboard.html`
/ `static/js/dashboard.js` / `static/css/dashboard.css`, as a new tab rather than a second page.
`/chat` itself is kept as a plain redirect to `/dashboard` for one release (bookmarks, any stale
client-side link), meant to be deleted entirely once that's elapsed.

The old `dashboard.html`'s horizontal 4-tab bar (`qm-dash-tabs`: Global/Public/Personal/Private) is
replaced by a left icon rail (`qm-dash-rail`) with five icons — **Home** (new, now the default tab),
**Private**, **Personal**, **Public**, **Global** — reusing the exact same `qm-dash-tab`/`data-tab`
class and attribute the old tab bar used, so `dashboard.js`'s own tab-switching logic (a `panels`
object mapping tab name to DOM element, toggling `.hidden`) needed only one new map entry
(`home`), not a rewrite. Notifications, the language switcher, the time/weather/Vedic-calendar
button, and Logout all move from the old top header into the rail's own bottom cluster — same ids,
same existing `dash_extras.js`/`i18n.js` logic, relocated rather than rebuilt. A new Settings gear
in that cluster has no second settings surface behind it; it simply clicks the Private tab (reusing
its own existing click handler) and expands the `pv-settings` card that already lives there. The
`<header class="qm-header">` element itself is kept, stripped down to logo + title only, rather
than removed outright — `multiview.js`'s `measureDockOffsets()` reads `.qm-header`'s own rendered
height for the admin-only full-screen board dock's positioning, and a real header of roughly the
same height is lower-risk than relying on that function's `72px` CSS fallback for every admin
session.

**What the Home tab actually is:** the promoted content of the old `/chat` page, unchanged in
behavior — `chat_core.list_my_conversations()`'s aggregator feeding a middle conversation list
(Private chats/Family/Personal Groups vs. Governance Channels, grouped by location) and a right-hand
feed (messages, presence dots, the Members panel, the Governance-pane-only Karma badge). The one
thing dropped in the move is `/chat`'s own icon rail (Activity/Chat/Channels/Karma/Profile) — it was
always non-functional placeholders (its own module docstring said so), now superseded by the
dashboard's real one.

**What was deliberately NOT touched:** the Public and Global tabs' existing 3-column governance
panels (location-explorer sidebar, a center column with the Collective Board's post-and-vote feed,
Country/Zone Perception voting, Village Council election nomination/voting, and the Sub-Groups
create form, plus a Statistics sidebar) are kept exactly as they were. These are real, in-use
governance tools — not a chat surface this pivot could responsibly fold into "just another channel
list" without deleting live functionality nobody asked to lose. The same is true of the Private
tab's Identity/Qmail/Locations/Qoins Wallet/Karma/Election-history cards and the Personal tab's
Family Tree (zoom/scroll/edit) and Friend/Business Groups — all relocated under the new rail with
zero content changes. The only additions to the Public/Global panels are the two described in
§20.2 below: each explorer-tree node now shows its own Location ID, and the Stats modal gained a
"Request to Join" section.

### 20.2 The 3-Strike Temporary Access System
A user can request temporary access to a location they don't live in (e.g. "I coordinate a
trekking group that operates in this state each summer"), from the Stats modal reached via any
explorer-tree node, Public or Global. The request is decided by that location's own council first;
if rejected, it escalates one level up the geography hierarchy and is decided again, up to three
times total, before being closed out for good.

**Schema** (`chat_core.py`, `temporary_location_access` table, extended this pass):
- `strike_count` — rejections so far (0–3).
- `decision_level` / `decision_location_id` — whose council is being asked *right now*. These
  start equal to the request's own `location_level`/`location_id` (strike 1 is always decided by
  the target's own level) and walk upward one geography level per rejection
  (`geography_core.get_parent()`, new this pass — village→tehsil→district→state→zone→country→
  continent→earth, built from the same static JSON files and `india_villages` table the existing
  `get_children()` already reads, never a second copy of the hierarchy).
- `reason` — free text from the requester, shown to whoever decides each strike.
- `status` gained a new terminal value, `denied_final` — set on the third rejection. The
  pre-existing `revoked` status keeps its original, narrower meaning (an *active*, already-approved
  grant being pulled), never reused for an exhausted escalation.
- A new child table, `temporary_access_strikes` — one immutable row per decision (approve or
  reject), at whatever level actually decided it, who decided it and when. The parent row only
  ever holds current state; this table is the audit trail, the same "live row + append-only
  history" split `karma_entries` already uses elsewhere in this codebase.

**Who decides:** `chat_core._can_approve_temporary_access()` — the Founder always; a Village's own
Q-Punch Nayak/Nayika at Village level; at Tehsil-and-up, a seated member of that level's real,
elected Q-Punch cascade council (`election_core.is_cascade_council_member()`, new this pass — the
Tehsil+ equivalent of the Village-only `announcements_core.is_council_member()`, reading the
`qpunch_council_members`/`qpunch_councils` tables §18 built). A `GET /api/chat/temporary-access/
pending` route (`chat_core.pending_requests_for_approver()`) lists every pending request a given
user can currently decide, surfaced as a new "🔑 Access Requests" section in the existing
notifications dropdown, with Approve/Deny buttons.

**Enforcement, found to already be mostly in place rather than built fresh:** a temporary member
can chat in the foreign location's Governance Channel (`board_core._can_chat()` gained one
OR-branch for an active grant) but cannot vote, post, comment, or rate a business there — not
because new restriction code was written, but because `board_core.cast_vote()`/`create_post()`/
`add_comment()` and `karma_core.rate_business()` already gate purely on the user's own *real,
live* `present_location`, which a temporary grant never changes. The UI shows a gold "Temporary
Member" badge in the chat feed header (`chat_core.list_my_conversations()`'s new `membership`
field, `'active'` vs `'temporary'`) as a UX cue on top of that server-side gate, not a replacement
for it.

**Two bugs this pass found and fixed, not introduced by it:** (1) the `PENDING-` placeholder
`foreign_account_id` used while a request is pending only had second-resolution uniqueness
(`user_id` + timestamp), so the same user requesting two different locations within the same
wall-clock second collided on the column's own `UNIQUE` constraint — fixed by folding
`location_level`/`location_id` into the placeholder. (2) `chat_core.ensure_tables()` was only ever
called from `migrations/045_unified_chat_architecture.py`, which runs at most once per database —
a column added to that same function's body after a database had already applied that migration
would silently never reach it. Fixed by calling `ensure_tables(conn)` defensively at the top of
every public function that touches `temporary_location_access`, the same convention
`board_core.ensure_sub_tables()` and `local_area_core.ensure_tables()` already use throughout
`app.py`.

### Regression and release
Full suite re-run clean after all three commits: 44 test files, 0 failures, including 32 new
checks added to `tests/test_chat_core.py` across this arc (its sections 8–11) — the full
geography-parent traversal, the cascade council checker, the complete 3-strike escalation path
(reject → escalate ×2 → `denied_final` → blocked re-request, plus a separate request proving a
later strike can still approve), and Step 3's reason storage, Approver View, and
temporary-channel-visibility behavior. All three steps were also verified live against a seeded
local server via the Browser pane before being committed — the CSS flyout-collapse bug described
in §20.2 was found this way, not by code review alone. Not yet reflected in
`docs/MASTER_STATUS.md` (same standing note as §17–§19).

## 21. The DOB-Based Identity Rework, the Economic Engine, and the Universal Inbox — November 2026

Covers ten commits: `b6846e4`, `b02eca2`, `0b94683`, `15526e8`, `069fd5a` (the Economic Engine,
built first), then `2e75aec`, `bf0c5f3`, `1c94d77`, `23304f3`, `beea88d` (the Identity Rework,
built after it). **Verification method, stated plainly because it differs from every prior
section's "full suite re-run" closing note:** none of this arc's work added a permanent file to
`tests/`. Every claim below was live-tested during development against a throwaway scratch SQLite
DB via Flask's own `test_client()` (registering real users, building real Family Tree fixtures,
hitting the real routes), then the scratch DB was deleted — not committed as a reusable regression
test. This is a real gap, not an oversight to paper over: the routes in §21.1 and the Agent
Dashboard in §21.2 currently have **zero** automated regression coverage, unlike `chat_core.py`'s
32 checks in `tests/test_chat_core.py` (§20) or `family_recovery_core.py`'s coverage in
`tests/test_family_recovery.py`. Writing that coverage is listed as unfinished work in §13's
successor (whichever next pass updates it).

### 21.1 The DOB-Based Identity Rework

**The new 9-digit `private_id_9digit` format** (`id_generator.generate_dob_id()`, `2e75aec`):
`country_digit + reversed(DDMMYYYY)`, decreasing by how many users already share the exact same
`(dob, country_digit)` pair, so the common case (a unique birthday) gets the "base" id and the
Nth person sharing one gets `base - (N-1)`, self-healing on a collision by decrementing further.
`country_digit_for()` maps 9 of the 10 Indian Sub-continent countries to digits `1`–`9` (India=`1`
per the Founder's own decision) and **every other country on Earth — Maldives included — to
`0`**, since only 9 digits were available alongside a "Rest of World" bucket and birth location
has never been restricted to the Sub-continent. The whole function is deliberately string-based
until the final `int()` subtraction: `DDMMYYYY` is built with explicit zero-padding, never
`str(int(...))`, and the reversed string is never cast to `int` before the country digit is
prepended — a year ending in `0` (one in ten of them) would otherwise silently lose its leading
zero (verified live: DOB `2000-01-01`, India → `100021010`, not `121010`). The new
`users.dob_id_country_digit` column (`migrations/047_dob_id_country_digit.py`) stores the digit
actually used, so the "how many users share this pair" count stays a plain indexed `WHERE` clause
rather than re-deriving it from `birth_location_json` on every call.

This supersedes `id_generator.generate_private_code()` (pure `secrets.randbelow`) for every new
registration (`bf0c5f3`, `api_auth_register()`) and for `identity_core.regenerate_private_code()`
(the admin-approved ID-correction ticket flow) — the old random function is kept only as that
function's own fallback for a legacy row with no usable `dob`, never the normal path.

**Three self-service recovery paths plus the pre-existing manual one**, all on a rebuilt
`/recover-id` (3-tab `templates/recover_id.html`, `23304f3`):
1. **PIN lookup** (`POST /api/auth/recover-id-by-pin`) — Name + DOB + Birth Country + PIN reveals
   `private_id_9digit` straight from the live `users` row (never recomputed — `generate_dob_id()`
   is a one-shot minting function with a live, mutating counter, not a decode function). Never
   mutates any candidate's `pin_fails`/`pin_locked_until`: more than one account can share a
   name+dob+country, and ticking a *wrong* candidate's lockout counter on every attempt would let
   one person's legitimate recovery silently lock out an unrelated stranger. Protected by IP rate
   limiting instead (`_rate_limited`, 5/hour).
2. **Family-member OTP** (`POST /api/auth/recover-id-by-family-otp` then `/verify-family-otp`) —
   for someone who has forgotten both their ID and PIN. Verifies the submitted phone number
   against a real *nuclear* relative (parent/child/sibling/spouse) via a new
   `family_recovery_core.nuclear_family_members_with_phone()`, built from the same
   `_related_claimed_nodes()`/`NUCLEAR_RELATIONSHIPS` the existing Family-Tree recovery path
   already uses — `family_core.get_cascade()`, which an earlier draft of this task assumed
   existed, does not exist anywhere in this codebase. The OTP itself reuses `recovery_core.py`'s
   existing `otp_requests` table under a new `purpose='family_id_recovery'`
   (`request_family_id_recovery_otp()`/`verify_family_id_recovery_otp()`), sent to the *relative's*
   phone, never the requester's own. Anti-enumeration: a real vs. fake family phone number produces
   the byte-identical response shape (live-verified). The verify step re-submits all four original
   fields rather than trusting a bare `otp` — this is a public, sessionless, multi-user endpoint,
   so a code alone can't say which pending request it belongs to.
3. **The pre-existing mail-a-letter path** (`recovery_core.submit_id_recovery()`, Admin-mediated
   reveal) — entirely unchanged, kept as the page's second tab.
4. **Registration duplicate-identity intercept** (`api_auth_register()`) — a Name+DOB match against
   an existing account returns `409 duplicate_identity` with a prompt to recover instead of
   registering again; a `confirm_new_account_despite_duplicate` flag lets a genuinely different
   person with the same name and birth date proceed anyway.

**The migration** (`scripts/migrate_to_dob_ids.py`, `1c94d77`): `--confirm`-gated, one-off (not
safe to re-run — a second pass would re-assign different ids, since the "how many share this pair"
count changes). Reads `QM_ADMIN_PRIVATE_IDS` fresh and skips those, skips every `is_demo = 1` row
(the Rohini Sector 24 election pilot's 500 demo voters), skips and warns on any row with no
usable `dob`/`birth_location.country.id` rather than crashing, processes oldest-`id`-first, commits
per row, and logs every change to a new `id_migrations` audit table
(`migrations/048_id_migrations_table.py`: `user_id`, `old_private_id_9digit`,
`new_private_id_9digit`, `migrated_at`). Live-tested against a disposable copy of the real
production database (536 users: 500 demo + 36 real) before being approved to run for real — the
Admin row and all 500 demo rows came out untouched, no duplicate ids resulted, and the leading-zero
math held on real data.

**Notification** (`beea88d`): a new `email_core.send_id_change_notification()` emails a migrated
user their own real new id directly — a deliberate, logged exception to this module's own "never a
real, usable Private ID in an email body" rule (stated at the top of `email_core.py`), made
consciously for this one-time migration only. `POST /api/admin/notify-id-change` (admin-only)
reads `id_migrations WHERE notified_at IS NULL` (the column migration 049 added), so the Admin
Panel's new "📧 Notify Migrated Users of New ID" button is safe to click more than once — it only
ever reaches users not yet successfully notified. A phone-only user with no email on file is
reported back as its own `no_channel` count, never silently dropped and never routed through
Qmail — Qmail is explicitly internal-only (its own docstring: "no inbound or outbound internet
mail delivery anywhere in this system"), unreachable by someone who can't yet log in.

**Explicitly not built: Q-Card regeneration.** `q_card_core.render_card_pdf()`'s own docstring
states the QR encodes an opaque `raw_token`, "never the Private ID, the Account ID, or any other
identifier" — existing Q-Cards are unaffected by this migration. Regenerating them would also be
impossible for any existing card: only the token's *hash* is ever persisted, so there is no later
"regenerate the PDF" path, and the only way to produce a new card (`replace()`) revokes the old
one. Decision taken: do nothing — existing cards keep working exactly as before.

### 21.2 The Economic Engine (Cases)

A new member-to-member commerce/service-request system, built in three backend steps then two UI
passes, all gated behind a real `agents` row rather than a new role flag.

**Schema and escrow** (`b6846e4`): `case_core.py` owns `agents`, `suppliers`,
`supplier_ratings`, `qumanity_cases`, `case_logs`, `compass_tasks`. `wallet_core.py` gained
`lock_escrow()`/`refund_escrow()`/`release_escrow()`, reusing the existing generic `wallets` table
(one wallet per Case, `owner_type='case'`) rather than a new schema. `COMMERCE_FEE_SPLIT =
(("village", 2), ("state", 2), ("country", 1))` — a 2%/2%/1% split on resolution, floor-divided,
remainder absorbed by the Supplier's own share (the codebase's existing convention).

**State machine and authority** (`b02eca2`): `create_case()`/`assign_agent()`/`update_status()`/
`add_compass_task()`/`resolve_case()`, `CASE_TYPES = ("commerce", "service_request")`, a
`TRANSITIONS` table per type, `TERMINAL_STATUSES = {"resolved", "cancelled"}`. A new
`chat_core.can_manage_location()` — Founder/Admin, a seated village/cascade council member, or an
assigned Agent — is the one shared authority checker every Case-authority decision calls.
Deliberately **not** retrofitted into `local_area_core._is_village_admin()`, `can_administer_
channel()`, or `reports_core.is_holder_council()` — doing so would silently grant Agents authority
over Local Areas, channel admin, or citizen Reports, which was never asked for. Only
`_can_approve_temporary_access()` (§20.2) was extended to call it, as one flagged, deliberate
behavior addition: Agents can now also approve temporary-access requests for their own location.

**API surface** (`0b94683`): the Member (`/api/cases/create`, `/my-cases`, `/<id>/logs`,
`/<id>/message`, `/<id>/pay`), Agent (`/api/agent/cases`, `/<id>/assign`, `/status`, `/compass`,
`/add-supplier`, `/resolve`, `/me`, `/<id>`, `/<id>/member-cases`, `/<id>/message`), and Supplier
(`/api/supplier/profile`, `/list`) routes, behind a shared `_case_error` decorator
(`ValueError`→400, `PermissionError`→403, `LookupError`→404).

**Member UI** (`15526e8`): a "Contact Agent" button on the Village page opens a modal
(case type + description) posting to `/api/cases/create`; the resulting Case appears as a new
`kind:'case'` row on the Home tab's Universal Inbox (fetched separately via `/api/cases/my-cases`,
merged client-side — Cases are a status-driven object, not one of `chat_core`'s six existing
chat kinds) with its own status bar, TID Comments log, composer, and a "Pay to Escrow" button for
`pending_payment` Cases. That button requires a narrow exception inside `update_status()`: the
Case's own Member, but only for the exact `pending_payment → in_progress` transition, since that's
the Member locking their own Qoins into escrow.

**Agent Dashboard** (`069fd5a`, a separate page, `/agent`, gated on a real `agents` row — the
Member dashboard is untouched): a 3-column, OAP-style layout — a far-left rail (Queue, Compass,
Directory, History), a middle list, and a right workspace for the open Case, Supplier profile, or
Compass task. Reuses `style.css`'s existing `--qm-navy`/`--qm-gold` tokens, no new ones invented.
**Three real bugs found and fixed during live verification**, not introduced by code review alone:
a CSS `[hidden]` specificity collision (a class rule's `display: flex` tied with and won against
the UA `[hidden] { display: none }` rule by source order, so every workspace panel rendered
stacked simultaneously); the Queue/History list showing a stale status badge after Update Status
or Resolve (the list's own cached array was never refreshed, only the open Case's own detail);
and `case_core.add_comment()` misattributing an Agent's own composer message as `"member"` when
one test account held both roles on the same Case (fixed with a new `prefer_role` parameter and a
dedicated `/api/agent/cases/<id>/message` route, leaving the Member-facing route's behavior
unchanged).

### 21.3 The Universal Inbox's Type Filter — the 6th Tab

§20.1 already describes the Home tab's promotion from the old standalone `/chat` page. What it
predates: the type-filter row above the chat list (`qm-chat-type-filter-tabs`,
`templates/dashboard.html`) already had five buttons — **All, Private, Groups, Areas, Councils** —
mapping onto `chat_core.list_my_conversations()`'s existing kinds (`private`/`family`+`group`→
Groups, `sub`→Areas, `local`→Councils). The Economic Engine's Member UI pass (`15526e8`) added a
**sixth**, `Cases`, deliberately kept separate from `Councils` rather than folded in: a Case is a
status-driven object (its own TID Comments log, its own status bar and action buttons), not a
Governance Channel, even though both are technically "location-scoped." Cases are fetched via
their own `GET /api/cases/my-cases` call (`chat_core.list_my_conversations()` itself is untouched)
and merged into the client-side conversation list by `dashboard.js`'s `loadConversations()`.

---

## 22. Q-Play: the Dashboard Ticker and Post-Lifecycle Redesign — November 2026

Covers seven commits, built in this order: `816d2d2` (Phase 1, post lifecycle), `daeb211` (Phase
2, announcements), `94c37c3` (Phase 3, Winners Archive), `a65f6de` (Phase 4, news module),
`25f125e` (Phase 5, ribbon frontend), `8aac4fb` (Phase 7, dashboard wiring + tests), `60d8463`
(Phase 6, Games placeholder + Qoin blessing — built last despite the lower number, at the
owner's explicit sequencing). Design doc: `docs/dynamic_marquee_plan_2026_11_29.md` — written
*after* reading this codebase's real schema, specifically to correct an earlier draft that would
have duplicated `announcements_core.py`, `election_core.council_roster()`, and
`election_core.member_guide()` from scratch. **Naming note, enforced throughout:** the word
"marquee" does not appear anywhere in this feature's code, commits, or UI — see §9's own Religious
Marquee history for why that word is retired in this codebase (a prior "Poems Marquee" feature was
built, then removed entirely 2026-11-08 over a rights issue; "Q-Play" is a deliberately distinct
name for a deliberately unrelated feature).

**What it is.** A fixed-bottom ribbon (`templates/_qplay.html`, `static/css/qplay.css`,
`static/js/qplay.js`), included once in `templates/dashboard.html`, that rotates three content
streams: **Winners** (the village's own zodiac-election history), **News** (short-lived posted
items), and **Announcements** (interrupts the other two on a timer, dismissible). It tracks the
*member's own village* (from `present_location_struct`), not whichever level tab happens to be
selected in the Public board widget elsewhere on the same page — a deliberate v1 scoping choice,
since Winners is village-only anyway and "your own village's news" is a more stable concept than
"whatever you're currently browsing." A member with no village (present outside the Indian
sub-continent's village-depth data) simply gets no ribbon; `qplay.js` hides itself cleanly rather
than erroring.

### 22.1 The post lifecycle, redesigned

`board_core.py`'s `settle()` (§9's existing elevation/threshold logic, otherwise untouched) now
produces only two terminal public-board statuses instead of the old three:

- **`returned_to_author`** (was `'removed'`; a zero score now also lands here, not just negative)
  — taken off the public board, kept in the author's own private account
  (`board_core.returned_posts()`, renamed from `removed_posts()`), and the author is notified by a
  new Qmail system message (`qmail_core.send_system_message()`, sent from the same
  `QM_ADMIN_PRIVATE_IDS`-derived sender `_admin_fallback_user_ids()` already used for council
  addressing — there is no separate "System" account). A negative score still costs the author
  individual "penalty" karma exactly as before; a zero score still costs nothing either way.
- **`freeze`** (was `'frozen'` for a non-winner, `'elevated'` for a winner — both merged into this
  one status). A post that clears `THRESHOLD[level]` still elevates exactly as before (a fresh
  `'active'` copy opens at the next level, linked via the pre-existing `elevated_to` column) — but
  the *original* post's own row now also becomes `'freeze'` rather than a separate `'elevated'`
  status, so it stays visible on its own level's board (and in Q-Play) instead of disappearing
  into a status nothing else reads. **`elevated_to` being set — not the status string — is now the
  only signal that a post won.** `migrations/051_qplay_lifecycle.py` is a pure data migration (no
  new columns) that remaps every existing row's old status string to the new one; three
  diagnostic tools (`tools/simulate_lunar_year.py`, `verify_pipeline.py`, `verify_archive_writer.py`)
  that seeded raw `'frozen'` rows were updated to match.

### 22.2 New/extended modules

- **`qplay_core.py`** (new). Two unrelated things share this one file: the **News** stream
  (`qplay_news` table — `daily`/`weekly`/`monthly`/`yearly` items with real expiry windows
  24h/7d/30d/365d, a 90-day "Recent" fallback when nothing is currently active, and a hard empty
  feed — no placeholder row — when even that's empty; posting/editing restricted to Admin or an
  active village council member, identical authority to `announcements_core.can_publish_
  announcement()`, reused directly rather than re-derived); and **Qoin Blessing**
  (`give_blessing()`, §22.3 below) plus the `build_payload()` function behind
  `GET /api/qplay/<location_level>/<location_id>/payload` (the route has a `<location_level>`
  segment the original spec's URL shape didn't — every function it calls needs one).
- **`announcements_core.py`** (extended, not replaced). Four new columns on the existing
  `announcements` table — `kind` (`'manual'` | `'election_auto'`), `zodiac_sign`, `gender_target`,
  `expires_at` — plus one new function, `list_for_qplay()`, layered over the existing
  `list_for_location()`: drops already-read rows (reusing that function's own `is_read`), drops
  anything past `expires_at`, and for `election_auto` rows additionally requires the viewer's own
  `user_zodiac.sun_sign` to match. A village's active election cycle gets its own `election_auto`
  announcement created **lazily** (`election_core._ensure_election_announcement()`, called from
  inside the existing `current_cycle_for_village()`) the first time anyone's page load sees that
  cycle live — no new cron job; this codebase already prefers compute-on-read (there is exactly
  one real scheduled job in the whole app, the midnight folder-export sync) and Q-Play follows
  that same convention throughout.
- **`election_core.council_roster_window()`** (new, thin wrapper over the existing
  `council_roster()`). Returns exactly 24 entries (12 zodiac signs × Nayak/Nayika) for a village's
  trailing 12 months, with an explicit `"no_election": true` placeholder for any sign/gender slot
  with no winner in that window — never fewer than 24 entries. Exposed publicly (no login) at
  `GET /api/village/<village_id>/winners-archive`, same visibility as the pre-existing
  `/api/election/council`.

### 22.3 Games: placeholder only, not yet wired to anything

**No game engine exists.** The "Play Games" / "Leaderboard" buttons in `_qplay.html` are real
markup, visibly disabled ("— Coming Soon"), with no backing logic. What *does* exist, written
ahead of the engine so it has somewhere real to call: `qplay_core.give_blessing(conn,
giver_user_id, balak_user_id, game_session_id)` — a tested, correct, but **completely unreachable**
function. It transfers exactly 1 Qoin (= ₹1, confirmed from `wallet_core.py`'s own "1 Qoin = ₹1
flat" design, not assumed) from giver to Balak via the existing `debit_qoins()`/`credit_qoins()`,
after checking: same village (by `present_location_json`, both users); giver is not themselves a
Balak (`id_generator.age_code()` computed fresh from their *current* age — not a value frozen at
registration, so someone who ages out of the Balak bracket since registering is correctly no
longer blocked); a `game_sessions` row (new, minimal placeholder table — just `id`,
`balak_user_id`, `ended_at`; the real game engine is what will eventually populate it, nothing
does yet) exists for that Balak and ended within the last 7 days; the Balak has received fewer
than 10 blessings *from anyone* so far today (counted directly from `wallet_transactions`, since
that table has no `type`/`kind` column of its own — only free-text `reason`, matched literally);
and the giver holds at least 1 Qoin. **No route calls this function.** It is exercised only by
`tests/test_qplay.py`. Wiring a real route to it is future-engine work, not done here.

### 22.4 Verification

No new test framework — same throwaway-DB-via-the-real-migration-pipeline convention as every
other `tests/*.py` file. `tests/test_qplay.py` (new) covers the Phase 1 lifecycle transitions, the
Phase 2 zodiac/gender announcement filter, the Phase 4 news expiry/fallback rules, and the Phase 6
blessing checks (same-village, non-Balak, the 7-day window, the 10-blessing daily cap, and a
0-Qoin giver) — 37 checks, all passing. Phases 3 and 5 were verified with throwaway scratch
scripts during development (council archive edge cases; a real live-browser check of the ribbon's
scroll animation, stream switching, and mobile layout) rather than folded into a committed test
file — the same kind of gap §21 already flags for its own arc, not hidden here either.

**Full suite re-run for this handover update, measured, not assumed:** `for f in tests/*.py; do
python3 "$f" ...; done` across all **45** files in `tests/` — every file exited `0` (no failures),
and a literal count of this project's own `"[PASS]"`/`"[FAIL]"` convention across all their
combined output gives **2007 `[PASS]` lines, 0 `[FAIL]` lines**. (Not every test file necessarily
uses that exact bracket convention for every internal check — the authoritative signal is the
all-`0`-exit-codes result; the 2007/0 count is the finer-grained figure layered on top of it.)

A real, production-affecting bug was caught and fixed during this arc, worth recording as a
pattern: including `_qplay.html` in `dashboard.html` initially caused a `RecursionError` on every
`/dashboard` load, because the comment at the top of `_qplay.html` demonstrated its own Jinja
include syntax *literally*, inside an HTML comment — Jinja parses its own tags in the template
source before HTML comments mean anything to it, so the file recursively included itself. Caught
by the full-suite re-run (six unrelated tests failed on `/dashboard`), not by inspection. Any
future template comment describing Jinja syntax should describe it in prose, never spell out the
real delimiter characters.

### 22.5 Known state of the concurrently-running homepage fork

While this Q-Play arc was being built, a separate, linked Claude Code session ("Qumanity homepage
and location selection") was working in this **same shared working directory** on an unrelated
redesign (new Orbital Q logo, login page, and — most recently — dashboard i18n/dynamic location
translation). For most of this arc its edits to `static/js/register.js`, `templates/register.html`,
and `static/data/location_languages.json` sat modified-but-uncommitted alongside Q-Play's own
in-progress work; every Q-Play commit staged its own named files only and left those three
untouched. **They are no longer uncommitted** — that session committed them itself, bundled into
`efc0e2a` (`feat(i18n): implement dashboard localization and dynamic location translation engine`),
pushed before this handover section was written. Flagging the sequence here, not a still-open
item: a future developer diffing `git log` around this period will see Q-Play's seven commits and
the homepage fork's own commits (including `711c2d7`, the logo work, and `efc0e2a`) interleaved in
one linear history, from two different sessions committing to the same branch in the same
checkout — not a merge, not a conflict, just two agents taking turns on one working tree. Separately,
and unrelated to the fork: this checkout also still has a substantial pile of **untracked** files
from earlier, unrelated sessions (several `docs/*_2026_11_*.md` audit/design write-ups, a handful
of one-off `scripts/*.py` location-data fixes, some `static/data/*.before_regen_*.json` backups) —
never committed, never cleaned up, sitting in `git status` as `??`. None of them belong to Q-Play;
listed here only so a future developer doesn't mistake them for in-progress Q-Play work.

### 22.6 Deactivation — November 2026

The Q-Play MVP described above (§22.1–§22.5) was fully built, tested, and committed across seven
commits (`816d2d2` through `60d8463`), then immediately paused by the owner: with no active users,
board posts, or games yet to populate its three streams, an empty ribbon pinned to the bottom of
every dashboard page added visual clutter without showing anything real. Rather than delete the
work, the single `{% include '_qplay.html' %}` line in `templates/dashboard.html` was removed —
that is the entire change. `templates/_qplay.html`, `static/css/qplay.css`, `static/js/qplay.js`,
and `qplay_core.py` are untouched and still fully correct; so are the `qplay_news` and
`game_sessions` tables, the `/api/qplay/<location_level>/<location_id>/payload` and
`/api/village/<village_id>/winners-archive` routes, and `tests/test_qplay.py` (all 37 checks still
pass — nothing about deactivating the include affects any of this backend logic). `qplay_core.py`
is simply **dormant**: fully wired and tested, reachable only by its own test file, called by no
live page. Re-activating Q-Play in the future is a one-line change (re-adding the include), not a
rebuild.

The future Games Engine content has since been named and scoped as **Chausar**, a traditional
4-team dice-and-token board game (not a generic "games" placeholder) — full design notes,
including the planned `chausar_sessions`/`chausar_players`/`chausar_tokens`/`chausar_moves` tables
and Flask-SocketIO backend, are recorded in `docs/chausar_game_logic.md` so the design survives
this pause. None of that is built; `qplay_core`'s existing `game_sessions` placeholder table is
unrelated to it (see that doc's closing note on the two tables' relationship).

## 23. December 2026: Back Office, Search & Explore, Profile Edits, Family Tree, Onboarding and the New Dashboard Shell

**Added 4 December 2026.** Sections 0 to 22 describe the system up to the end of November. This
section covers the work committed between 1 and 4 December 2026 (`1462377` through `207a752`).
Some earlier text is now out of date, and short correction notes have been added where it matters:
the Admin Panel LBE in §17 has been removed, and §15's phone-app contract now points here. Every
route named below was checked against `app.py` when this section was written.

### 23.1 The Back Office (`/office`): role-based staff desk

One page, `/office` (`templates/office.html`, `static/js/office.js`, `static/css/office.css`),
replaces the separate admin screens as the place staff work. The left sidebar shows only what the
viewer's roles allow. The right pane shows a queue, a case, or a tool.

**Roles engine: `staff_core.py`** (`4d0f004`). `roles_for(conn, user)` merges four sources and
re-reads them on every call. Nothing is cached.

| Role | Source | Granted how |
|---|---|---|
| Mentor (Admin) | `QM_ADMIN_PRIVATE_IDS` (Founders), Earth scope | env var only. A `staff_roles` Mentor row is read, but no screen writes one yet |
| Manager | `staff_roles` table, with a Location ID scope | `POST /api/admin/staff/grant`, revoke via `/api/admin/staff/<id>/revoke` (Mentor only) |
| Council | current `village_council` term (Nayak/Nayika) and `qpunch_councils` / `qpunch_council_members` | elections only, never by hand |
| Agent | active rows of `case_core`'s `agents` table | existing Cases flow |

- `location_covers(scope_id, target_id)` is the one "is this place inside my area" rule. Since
  `ed32632` it delegates to `search_core.covers_id`.
- `staff_actions` is the audit log. `log_action()` records the actor, the role they acted in, the
  action, the target, and the before/after JSON (secret-looking keys are scrubbed). It never
  raises, so an audit failure cannot undo the action. Read it with `GET /api/admin/audit`
  (filters: `action`, `actor_user_id`, `target_type`).
- `_is_admin()` still reads only the env var. Roles add Back Office powers, not Admin Panel
  powers.

**Queue adapters: `office_core.py`** (`12d19c4`). Every queue returns the same row shape
`{queue, source, id, ref, title, requester, location, status, created_at, assignee, extra}`. The
action buttons call the existing routes for that queue, so who may approve, reply or close is still
decided in one place. Queues and who sees them (`office_core.QUEUES`):

- Mentor: Profile changes (`PC-`), Support (QS), Recovery (`RC-`).
- Mentor and village heads: Identity (`ID-`), Citizen reports (`RP-`), Council inbox (`CQ-`),
  Local Area moves (`LA-`).
- Mentor, Managers and village heads: Service requests (cases, `CS-`).
- Mentor and Managers: Unassigned and Escalated cases.
- Agents: My cases, Unclaimed here, Compass, History.

"All open" merges the non-Agent queues. Tools: Location Explorer (Mentor, Managers, any council
role, see 23.2), Agents roster (Mentor and Managers), Staff and roles and Audit log (Mentor),
Supplier directory (Agents).

**Desks.**

- **Manager desk** (`cf1c0a2`): assign a case to an Agent in scope, escalate it, and see the Agent
  roster.
  - Routes: `/api/office/cases/<id>/assign`, `/api/office/cases/<id>/escalate`,
    `/api/office/agents`.
- **Agent desk** (`2767d70`): claim an unclaimed case in their area, Case Chat, Compass,
  suppliers, and member history.
  - Routes: `/api/office/cases/<id>/claim`, `/api/office/suppliers`.
- **Shell:** `GET /api/office/me` returns the viewer's roles, sections with counts, and tools.
  `GET /api/office/queue/<key>` returns one queue (`all` for All open). Both return 403 for a
  non-staff member.

Tests: `test_staff_roles`, `test_office`, `test_manager_desk`, `test_agent_desk`,
`test_office_explorer`.

### 23.2 Search & Explore

**`search_core.py`** (`ed32632`, people added in `a5e6ff7`) is a derived index of every place,
stored in a separate SQLite file (`<db>.search.db`, attached as `qs`).

- **Building the index:** it is rebuilt in the background when stale, and routes return 503
  `{warming_up: true}` until it is ready.
- **Alternate names:** former names, new official names and short forms are kept in a table seeded
  from `static/data/place_alt_names_seed.json`. The search code holds no place names.
- **Matching tiers:**
  - 0: exact ID typed (Location ID, Public ID, Account ID).
  - 1: exact name. 2: name starts with it. 3: a later word starts with it.
  - 5: sounds the same (`poori` finds Puri). Used only when tiers 1 to 3 found fewer than 5.
  - 5.5: inside a word (`puri` finds Janakpuri), 4 letters or more, always looked for (Step 6,
    owner option B). It reuses the tier 6 trigram index, so the index is no bigger. It is never
    used to read a "Puri, Orissa" qualifier.
  - 6: closest spelling (trigram candidates, then edit distance). Used only when everything above
    found fewer than 3.
- **Qualifiers:** "Puri, Orissa" narrows by ancestor.
- **Ranking within a level:** the searcher's own District and State come first, then the larger
  member count. Three or more same-name places fold into one group row.
- **People:** found by name only inside the searcher's Family, Friends and Second-degree circles
  (`circles()`, `search_people()`). Anyone can be found by an exact Public ID or Account ID. A
  `hide_identity` member is found by name only by their own Family.
- **Privacy:** a bare 9-digit number (the shape of a Private ID) is never looked up. An Account
  ID's location chain goes only to staff whose role covers it (owner decision #7).
- **Route:** `GET /api/search?q=&kind=all|places|people&tab=all|global|public[&level=&exact=1&limit=&offset=]`.
  It is limited to 10 searches per member per second (Step 6), then returns 429 with
  `Retry-After: 1`. This is an in-memory limiter, correct only with one gunicorn worker.
- **Language:** search.js text is keyed `search.*` and the Future page `future.*` in the 12
  language catalogs, English for now. Since 2026-12-06 (localization plan Step 0) every key lives
  in `static/locales/en/<area>.json` and `static/locales/<lang>/<area>.json`, maintained by
  `scripts/i18n_extract.py` (adds missing keys, never overwrites a translation, `--check`,
  `--report`). The flat `static/locales/<lang>.json` files are rebuilt from the area files; do not
  edit them by hand. `build_ui_locales.py` and `sync_ui_locale_keys.py` moved to `scripts/_retired/`.
- **Dashboard UI:** a search icon next to the language selector (`static/js/search.js`), opened
  with `/` or Ctrl/Cmd+K. Results are grouped Places then People, recent searches are kept in
  localStorage, and phones get a full-screen sheet. A profile sheet offers Message and Add to
  Family.

**`/explore/<Location ID>`** (`dabbce6`, `explore_core.py`, `templates/explore.html`,
`static/js/explore.js`). Any signed-in member can open any place's Collective Board, read-only,
with a breadcrumb, Public/Global level strip and statistics.

- **Routes:** `/explore` opens the viewer's own deepest place. `GET /api/explore/<id>` returns
  `{place, breadcrumb, tab, resident, board, stats}`.
- **Read-only:** every `can_post`/`can_vote`/`can_comment` flag is forced off. Posting and voting
  stay on the resident's own dashboard.
- **Visitors** (non-residents) see `hide_identity` authors and commenters as "Private member"
  unless the viewer is their Family, and counts of 1 to 4 as "<5".
- **Back Office embedding:** the Location Explorer shows the same page embedded (`?embed=1`)
  after `POST /api/office/explorer/open` writes an `open_board` row to `staff_actions`
  (`207a752`).
- **Old LBE removed:** that commit also removed the old Admin Panel LBE (`multiview.js`, the
  dashboard modal and dock, `/api/admin/lbe/*`, `/api/admin/board/<level>`,
  `/api/admin/viewable-locations`). The `admin_location_views` table is kept as history and is
  no longer written.

**Staff actions on visited boards (Search plan Step 5, `492caeb`).**

- **Who:** a Mentor anywhere, a Manager inside their area, or a council member inside their area
  during their own sign's month. Earth is Mentor-only.
- **What:** return a post to its author, hide a comment, publish an official notice (an
  `announcements` row), and message the council (`qpunch_queue_messages`). Each action writes a
  `staff_actions` row.
- **Routes:** `POST /api/explore/<id>/moderate/post`, `/moderate/comment`, `/notice`,
  `/message-council`.
- **Never** posts or votes as a member (owner decision #8).

Tests: `test_search`, `test_search_people`, `test_search_polish`, `test_explore`,
`test_explore_staff`, `test_office_explorer`.

### 23.3 Profile editing: the "add vs. change" rule

`profile_edit_core.py` (`62cf9d3`, Admin side `e5916b2`) covers the four contact fields: name,
middle name, email and phone. The server compares what was submitted with what is saved and never
trusts the browser's idea of "new":

- **Empty to a value (an add):** saved immediately. A new email or phone stays unverified.
- **A value to a different value, or to empty (a change):** queued as one `PC-000123` ticket in
  `profile_change_requests` (`request_type = 'edit'`). The old value stays live until a Mentor
  approves it.
- **Both in one save:** adds apply and changes queue. A second save merges into the member's one
  pending ticket and keeps its `PC-` reference.
- **Routes:**
  - `GET/POST /api/profile/save` (response `{saved, queued, ref, state}`).
  - `POST /api/profile/save/cancel`.
  - Admin: `GET /api/admin/profile-changes`, `GET /api/admin/profile-changes/<id>` (old-vs-new
    diff), `POST /api/admin/profile-changes/<id>/decide`.
  - The Back Office Profile changes queue shows the same tickets.
- **Not covered here:** date/time of birth and locations keep their own flows.

Test: `test_profile_add_vs_change`.

### 23.4 Family Tree: compact view and Link Member

- **Close family view** (`ecb792b`, `static/js/family_tree.js`, no new API). This is the default.
  It filters the same `/api/family/tree/full` payload down to My Family, My Children, and, when
  the viewer founded the centre unit, both founders' parent units.
  - "+" and "−" handles open or close one hop: up to a founder's parents, or down to a unit's
    children.
  - "Everyone" shows the whole reachable tree.
  - The view and the open handles are per-viewer conveniences in localStorage
    (`qm.familyTree.view`, `qm.familyTree.expanded`).
  - Linked members and unlinked placeholders are drawn differently.
- **Link Member: invite and confirm** (`adec954`, `family_core.send_link_invite` /
  `cancel_link_invite`).
  - Any approved member of a unit a placeholder belongs to may ask the member with a given
    Public ID to confirm "this is me": `POST /api/family/node/<node_id>/link-invite {public_id}`.
  - Nothing in the tree changes until the invited member answers the `family_relation_invite`
    request in their People inbox ("Yes, that's me" / "Not me" / "Later", via
    `POST /api/people/inbox/<id>/decide`).
  - One waiting request per placeholder. The sender or a unit admin can withdraw it with
    `.../link-invite/cancel`.
  - Test: `test_link_member`.
- **Earlier Family Tree overhaul steps** (2 December): the kinship engine for viewer-relative group
  names (`cbdc4ac`), the full generation tree (`196d2b6`), and grandparent inference (`7db8a93`).

### 23.5 Onboarding: welcome, 4-stop tour, 5-task checklist, 9-Qoin bonus

- **Welcome:** registration sets `user_onboarding.welcome_status = 'pending'`, for assisted
  sign-ups too. The dashboard then opens with the first-day welcome (`welcome.js`) until the member
  confirms they saved their Private ID (`POST /api/onboarding/welcome`).
- **Tour:** `static/js/tutorial.js` has 4 stops: the bottom bar, your place tabs, your timeline,
  and your Private ID. It is shown once (`GET /api/onboarding`, `POST /api/onboarding/tour`
  `{status: done|skipped}`, shared with the phone app) and can be replayed from the Private tab.
- **Checklist:** `getting_started_core.py` (`728e850`) has five tasks:
  - `key`: Save your Private ID.
  - `family`: Add one family member.
  - `public`: Read or vote on a village post (country board for a Global Account).
  - `global`: See your country on Earth.
  - `contact`: Add an email or phone.

  `key`, `family` and `contact` are read live from the member's data. `public` and `global` are
  recorded when the guide reports them. Routes: `GET /api/onboarding/checklist`, and
  `POST {seen: "public"|"global"}` or `{skip: true|false}`.
- **Skip:** "Skip for now" lives in the browser session (`qm_checklist_skipped`), so it lasts until
  the next sign-in.
- **Bonus:** 9 Qoins, only for members with a `welcome_status` (joined from 2026-12-03, or
  assisted). They are held until all five tasks are done, then credited once by the `GET` that
  first sees them complete. A guarded `UPDATE ... WHERE bonus_credited_at IS NULL` means a second
  credit can't happen. The response carries `bonus.status` (`held`/`credited`) and
  `credited_now`.
- ~~**Not done yet:** translations for the new `reg_*` and checklist keys have not been added to the
  12 language files.~~ *Done: the registration area is translated in all 12 languages (`582779f`).*

Test: `test_getting_started`.

### 23.6 The new dashboard shell and UI rules

- **Fixed bottom bar** (`1462377`, `.qm-bottom-nav` in `dashboard.css`): the dashboard's tabs
  (Global, Public, Personal, Private; three for a Global Account) live in a bar pinned to the
  bottom of the screen.
- **Header** (`312c387`, `5b2562b`): a fixed header with the identity block and a copyable
  12-digit Public ID. The signed-in dashboard URL is `/dashboard/<account_id>` (the bare
  `/dashboard` redirects there). Family Tree is the default Personal view.
- **Slide-out stats ribbon** (`55da158`, fixed in `dc877c0`): statistics are no longer a grid
  column. `.qm-stats-col` is a fixed panel on the right edge, closed by default. The
  `.qm-stats-ribbon` tab (📊) is a sibling, not a child, so it stays clickable while the panel is
  off-screen. Clicking outside closes it. The board gets the full width.
- **Dark theme headers:** the newer full pages (`/register` since `153d451`, `/office`,
  `/explore`) use the same dark header pattern on the dashboard tokens (`--qm-panel-bg`,
  `--qm-border`, `--qm-gold-text`). New pages should reuse those tokens rather than add their own
  colours.
- **Overlays:** the tour uses z-index 400 to 402. The search dropdown and sheet use 9000 and
  above. A new overlay that must sit above the search should go higher still.

### 23.7 Phone App: what changes for the API contract

The app remains a client of the website's `/api` only, with `Authorization: Bearer <token>`. The
December work splits three ways:

- **Changes the app must follow:**
  - The one Public ID is `users.public_id_12` (`b162c90`). `GET /api/people/me` returns it as
    `public_id`, and `search_code` is kept as an alias carrying the same number. Every "enter a
    Public ID" lookup accepts it, and the old `account_ids.search_code` is accepted only until
    `social_core.LEGACY_SEARCH_CODE_FALLBACK_UNTIL` (2027-01-31).
  - The onboarding checklist and the 9-Qoin bonus (23.5).
  - The add-vs-change profile rule (23.3).
- **Web-first, no app screens planned yet:** the Back Office (23.1) and Explore, including staff
  actions (23.2). Their APIs are JSON and would work over a Bearer token, but they were designed
  for the website. The Location Explorer's embedded page is a web page, not an API.
- **Ready for the app when it wants it:** `GET /api/search` and `GET /api/explore/<id>` are plain
  JSON.

The full per-endpoint list, with request and response shapes and UI notes, is in
`docs/PHONE_APP_MIGRATION_PLAN.md` (added 2026-12-04). Read that before changing the app.

---

## 24. India Geography Phases A–E: revenue districts, tehsils and villages — December 2026

*Added 24 December 2026.* Between 14 and 21 December 2026 the India part of
`Qumanity_Master.json` was converted, state by state, from the old mix of electoral units (Lok Sabha
"districts", Vidhan Sabha "tehsils") to the real revenue geography: districts, sub-districts
(tehsils) and villages as listed in the Government of India's Local Government Directory (LGD).
The LGD data was read from the public `lgd-parquet-latest` release of `github.com/ramSeraph/opendata`.
LGD is used for names and structure only; Qumanity's own dotted IDs are kept.

**Rules that held throughout (and still hold):**
- Geography IDs are stable. Nothing is renumbered. A unit that goes away (merged, or replaced by a
  unit in another district) is **retired**, and every retirement writes one row to the crosswalk
  table `location_id_history` (migration 064), so old IDs held by members, wallets, posts, Qmail
  addresses and other references still resolve (`location_history_core.resolve`).
- Moving a village to another tehsil keeps the village's ID (no crosswalk row); the member chains
  that pass through it are repointed.
- Duplicate merges: the side with members survives; if both or neither have members, the lower ID
  survives. Merge only when the normalised names are identical, otherwise hold.
- Production's master holds India plus global data; only the India bytes are ever replaced
  (`india-geo-audit/phaseB/splice_india.py`), and the global part stays byte-identical. The edit tool refuses a
  write that would change the file's formatting.
- Every phase ran as: build the ops list → dry run → stop for the owner → apply → verify → splice →
  India diff 0 → derived files rebuilt and pushed.

**Phases.**

| Phase | What | Commits |
|---|---|---|
| A (14–15 Dec) | Crosswalk table and resolver, reparent/merge in `scripts/edit_master_location.py`, chain-first `covers_id`; village reparent; Qmail delivery to retired council addresses (migration 065) | `58c8f7e`, `9e1bdb8`, `0c40f8f` |
| B (15 Dec) | Delhi: 63 duplicate tehsil (Assembly seat) merges, incl. Tri Nagar `CS.DL.7.14` → `CS.DL.7.4` and Bawana `CS.DL.3.E` → `CS.DL.3.4`; collision rules for repointing (`8123020`); then 189 identical-name Delhi colony groups merged (192 crosswalk rows), incl. Ganesh Pura `CS.DL.7.4.C` → `CS.DL.7.14.12` | `fe74f27`, `c367074`, `8123020`, `a0aca74` |
| C (15 Dec) | Haryana: Hansi district `NS.HR.10`, 31 tehsil moves, Panipat village merges; Haryana = 23 districts / 94 tehsils / 7,054 villages | `ef7e677` |
| D (16–21 Dec) | Per state: Rajasthan `04d79b8`, Tamil Nadu `67739d2`, Uttar Pradesh `aa40de3`, Odisha `60538eb`, Bihar `7582fd1`, West Bengal `548b134`, Tier 1 (AN CH DN DD PY LA GA SK) `1c90f39`, Tier 2 (HP UT PB KL TR MI ME MN NL AR JK JH CT) `edd1c3e`, Tier 3 (AS KA GJ MP TS AP MH) `158350f` | as listed |

**End state after Tier 3 (21 December 2026):** the derived file `static/data/india_districts_tehsils.json`
has 784 districts and 6,265 tehsils; `india_villages` has 635,059 villages; production's crosswalk
has 5,152 rows. The India master (sha256 `5ff777fb…`) is identical on production's India working
copy and the owner's Mac.

**Still open.**
- **Delhi** is not converted yet. LGD gives Delhi 13 districts / 39 sub-districts / 353 revenue
  villages, but no ward or colony mapping, and the MCD ward table (Gazette Table III) was not found
  online. The owner chose a village-anchored method instead (21–22 December 2026), and Delhi
  converts fully.
- **Phase E** (missing villages and held units): tehsils held during Phase D, plus LGD sub-districts
  that are not in the master yet (about 1,800, holding about 127,000 villages; exact numbers come
  from each state's dry run). Village adds are reviewed per state. Order: the Puri slice first
  (Puri, Odisha is the first Q-Punch pilot, January 2027), then Delhi, then the other states.
- Units held for the owner's review: Panipat Rural's 18 unplaceable villages and Bhadaur, Rajasthan's
  87 Bhilwara–Shahpura villages, Uttar Pradesh's 325 Azamgarh villages.
- Old city names (Bombay, Madras, Calcutta and others): the bundled alternate-names seed listed
  some retired IDs. Fixed in `803b158`: the seed now uses surviving IDs, search follows the
  crosswalk, and migration 067 tidies production's copies on deploy (marks removed or moves; never
  deletes). To check on production after deploy: searching "Bombay" finds Mumbai.

**Tests.** Geography tests now read frozen fixtures under `tests/fixtures/` instead of the live
derived files (`e81b20a`), so later geography edits don't break them. Qmail and Future tests were brought up to date
in `431d195`. Full run on 24 December 2026, after the launch stack on
`d1df7ef` (each `tests/test_*.py` run on its own): **106 files, 106 pass, 0 failures**, including
Phase D Tier 2 and Tier 3.

## 25. Reading other places: heritage, watching for Qoins, Community Rating and Perception — 28 December 2026

Owner decisions of 28 December 2026 (plan "Watching other places, heritage access and Community
Rating", D1-D18, all approved as recommended). This **replaces** Search plan decision #9 ("viewing
open to all") for members: `/explore/<id>` no longer shows every Board to every signed-in member.
Statistics stay free and need no sign-in. The staff Explorer (Back Office) is unchanged.

**Who reads which Board** (`location_access_core.access_for`, enforced on the server):

| Mode | Who | Levels |
|---|---|---|
| resident | lives there (present location) | every level of their own chain |
| watch | paid subscription that has not ended | exactly the one page bought: own present country Country, Zone, State or District; another country Country, Zone or State, only with a birth link |
| staff | Admin, Mentor, Manager, council in their area | as before |
| none | everyone else | statistics and a lock card only |

Tehsil and Village Boards are never open to a non-resident (`closed_level`). **Birth link** (owner,
29 Dec 2026): a member may subscribe to a page in another country only if they or a confirmed
registered parent were born in that country (`birth_countries`, both directions; otherwise
`closed = "no_birth_link"`, no plans, purchase refused `watch.err.no_birth_link`). Birthplace pages
are not free: they are paid like any other page. Statistics of every country stay open to everyone,
including through Sub-Groups. A subscription opens only its own location id, never parents or
children (`active_watch`). Outsiders read only:
`board_core.board_view(readonly=True)` also keeps strict open-before-vote from hiding post text.

**Watching** (`location_watch`, migration 088). Owner, 29 Dec 2026: in the member's own country
1 / 7 / 30 days cost 10 / 20 / 50 Qoins, in another country 20 / 50 / 100. One transaction:
`wallet_core.debit_qoins` from the member and `credit_qoins` to the watched place's wallet (nothing
minted). **One paid place at a time**: no purchase at all (not even more days for the same place)
while a watch runs (`watch.err.one_at_a_time`); no auto-renew, no refunds; a paid watch runs to its
end even if the member moves (D16). Q-Mail reminder one day before the end (hourly job
`_run_watch_reminders`). Under 18: the spend gate asks for approval with purpose `watch:<id>:<days>`
(`minor_core._WATCH_PURPOSE_RE`); `POST /api/minor/spend` sends the request.

**Rating after a watch** (owner, 29 Dec 2026). A paid watch is rated only after it ends (while it
runs: `rating.err.watching`), and that rating is required before the next watch
(`location_access_core.feedback_due`, `watch.err.feedback_needed`). Perception is required too when
the place has it (country pages of the 10 countries, India's zones), its yearly window is open and
the member may vote and has not. Nobody is stuck: demo accounts, members under 18, accounts under 7
days old and members who now live there owe nothing; a rating given in the last 30 days counts.
UI wording is "subscribe/subscription" in every language; code and tables keep `watch`.

**Community Rating** (`location_ratings`, `location_rating_log`, migration 089): 1-5 stars,
Country to District only, by outsiders with an ended subscription (up to 12 months after),
18+, account at least 7 days old, one rating per member per place, changeable every 30 days, 10 new
ratings a day, counts 12 months. Score = Bayesian average (m 3.0, C 10), hidden below 5 raters,
rater count rounded to 5. Each level is scored on its own.

**Perception Calculator on the place page** (owner, 28 Dec 2026: "connect it with viewing and
rating"; owner chose to keep its own rule). `/api/explore` now carries `perception` on the country
pages of the 10 countries and on India's zone pages, beside `rating`. Its rule is unchanged: a free
Pro/Anti vote once a year (1 Oct - 31 Dec) by anyone not born there, last year's tally shown only
when the Founder opens it (`visibility_core.perception_visibility`). New on this page: counts follow
the <5 rule and percentages show only from 5 votes. The dashboard cards stay off
(`PERCEPTION_CALC_ENABLED = false` in dashboard.js).

**Routes** (all sign-in): `GET /api/explore/<id>` (new keys `access`, `locked`, `rating`,
`perception`, `summary`; `board` is `null` without access), `POST /api/watch` `{location_id, days,
idem_key}` (201; 400 `error_code` `watch.err.<code>`; 403 `minor.spend` with `amount`, `purpose`),
`GET /api/watch/mine` (`watching` with `starts_at`/`ends_at`, `feedback`, `max_places`; `heritage` is always `[]`), `GET/POST
/api/places/<id>/rating` `{stars}` (400 `rating.err.<code>`). Your data: export has
`places_watched` and `place_ratings`; erase removes both and the rating log.

**Screens**: `/explore` lock card with the three plans (greyed with a note while another watch
runs or a rating is owed), confirm sheet (bottom sheet on phones), subscribed / "please
rate" banners, Community Rating and Perception boxes above Statistics. Dashboard Public timeline:
"Places I can view" is the first heading of the right-side list (beside Statistics and
Announcements; bottom sheet on phones) and shows the subscription's plan, start and end; it opens a place in view mode inside
the dashboard (`/explore/<id>?embed=1` in a frame) with "Close and go back"
(`static/js/places_i_view.js`). A Sub-Groups row calls `window.QMPreviewPlace`: same view with
statistics, a locked board and Subscribe plans only when allowed. Global Accounts have no Public timeline and use `/explore`. All labels in
the 13 languages (`explore.watch.*`, `explore.rating.*`, `explore.perception.*`, `dash.view.*`).

**Tests**: `tests/test_location_watch.py`; `tests/test_explore.py` updated for the closed Board.

---

*This document supersedes all prior versions of `docs/HANDOVER.md`. For the concise, frequently
updated status tracker, see `docs/MASTER_STATUS.md`. For a partner- and public-facing overview of
the project, see `docs/QUMANITY_WHITEPAPER.md`.*

## 25. Status: 24-hour posts that climb from Village to Earth — December 2026

*Added 29 December 2026.* A member may post one **Status** (words, up to 5 pictures, or a card made
in the composer) every 24 hours. It opens in the member's village and among their family for 24
hours. One daily world round at 06:00 IST ranks every closed round: the Top 5 of each place climb to
the next level (Village → Tehsil → District → State → Zone → Country → Continent → Earth) with a
fresh 24 hours there. Design and the owner's 15 decisions:
https://claude.ai/artifact/8sdN2r8r65NhERd9HuGYdn. Owner corrections after the design are listed
below and win over the design where they differ.

**Files.** `status_core.py` (posting, edit/delete windows, votes, views, rounds, ladder, Freeze,
counters, reports, settings), `status_rewards_core.py` (Qoin amounts; minting only through
`wallet_core.mint_qoins`), `status_media_core.py` (pictures in the separate `status_media.db`,
EXIF stripped, drafts purged), `static/js/status.js` (list, 5-second viewer, family row, Freeze tab,
Private-account history), `static/js/status_composer.js`, `static/css/status.css`. Migrations
100–104. Tests: `tests/test_status_core.py`, `tests/test_status_media.py`.

**Rules held by the server (never by the page):**
- Posting and voting from age 18; accounts older than 24 hours; demo members never mint.
- **Edit** for the first `status.edit_minutes` (60) minutes; votes given before an edit stay.
  **Delete** any time during its 24 hours at Village. Once it has climbed, neither.
- **Who sees statuses:** only people whose present place is in the status's chain (and, at Village,
  the author's family through the kinship walk, link at least 72 hours old, at most 25 family votes).
  Subscribers and other outside viewers of a place see its board posts and statistics, **never** its
  statuses, live or in Freeze (owner 29 Dec 2026, replaces decision 11).
- **Votes:** ▲ or ▼, final, hidden until the round. Looking is not a vote: every resident or family
  viewer of an open round is counted once in `status_round_views`. Each round keeps score, up, down,
  views (`status_rounds.views_n`) and "looked without voting". Remembrance statuses take Pranam only,
  are not scored and do not climb.
- **Climb:** score ≥ 1 and at least `status.min_votes_to_climb` (3) up/down votes. Positive
  non-Top-5 rounds are kept in **Freeze** for `status.freeze_days` (365); a score ≤ 0 at Village is
  deleted, at Tehsil or above it ends the run. Rewards per `status_rewards_core.DEFAULTS` (Village
  6-5-4-3-2 … Earth 300-240-180-135-90, village cap 40 a day). Voters earn Karma only.
- **Reports:** `safety_core` kind `status`. When `status.report_hide_count` (3) different members
  have open reports, the status is hidden from everyone but its author until a Mentor removes it
  (`/api/office/status/<id>/remove`, audit-logged, pays nothing) or restores it (`.../restore`).
- **Settings:** every number above lives in `qm_settings`; Back Office → Status settings is
  Founder-only and every change is written to `qm_settings_log` and `staff_actions`.
- **Statistics:** `/api/status/stats/<level>/<id>` gives numbers only (open now, arrived this year,
  Top 5 this year, kept in Freeze) with the <5 rule; it is the only status data an outsider can get.

**Job.** `_run_status_tick` every 5 minutes (off under `QM_DISABLE_SCHEDULER`): runs the day's round
once after 06:00 IST (lock row in `status_job_runs`), then purges Freeze rounds whose year is over
(counters in `status_counters` are kept for ever) and old picture drafts.

**Screens.** Board: "Status" button with a badge for unseen ones. Status list: Your status · My
family (open for voting) · My village (New / Seen). Viewer: each status (each picture) shows for
5 seconds, then the next; tapping moves on; it pauses while a vote is confirmed, the Report dialog
is open, or the page is hidden. Frozen view: Posts | Statuses. Private account: yearly Status record.
All labels are in the 13-language catalogue (area `board`, `office`, `errors`).
