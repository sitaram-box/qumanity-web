# Phone App Migration Plan: catching up with the December 2026 website

**Written 4 December 2026**, against website `main` at `207a752`. Updated the same day for Step 5
(staff actions, `492caeb`) and Step 6 (inside-a-word search and the search rate limit).
**Updated 7 December 2026** with §7, board post language, translation and the voting lock
(`a11cf36`, `54e0fde`, `4093e16`).

**Status, 24 December 2026: done.** All 7 areas below are implemented in the app, in app commits
`2550444`…`1b315e7`, shipped as app 1.0.7 (5–7 December 2026). Area 6 (Back Office) stays web-first
by design, as planned. `QM_BOARD_STRICT_OPEN` is on by default (`3fcde2d`).

**Superseded for new work, 26 December 2026: app 2.0.0 is a shell that shows the website's own
pages** (owner: "Phone App should work exactly same as website. No differences please."). The app
adds `QumanityApp/<version>` to the WebView user agent, plus ` QumanityTablet` on 8-11 inch tablets
(`app_shell_core.py`). A phone stays signed in for 30 days without opening the app; a browser or a
tablet keeps the browser-session cookie. Every website page and route reaches the app with no app
change, so the per-area list below is history for the 1.0.x native app.

This is the list of website API changes the phone app (`Qumanity_App`) needs to catch up with. Every
route and response field below was checked against `app.py`, and the example responses were taken
from a test server. The app's own code was not opened for this plan, so each item says what the
website now does, not what the app currently calls.

The app stays a client of the website's `/api`. Sign-in is unchanged: `POST /login` with
`client: "app"` returns `{token}`, and every later call sends `Authorization: Bearer <token>`. All
routes below were tried with a Bearer token and work.

Background for each area is in `docs/HANDOVER.md` §23. The older contract table is
`docs/phone_app_api.md`. This plan adds to it and does not replace it.

---

## Priority order

| # | Area | Why first | Must or optional |
|---|---|---|---|
| 1 | Public ID = `public_id_12` | Wrong number shown or typed, and the old fallback ends 2027-01-31 | **Must** |
| 2 | Onboarding checklist + 9-Qoin bonus | New members are promised 9 Qoins, and the bonus is held until the checklist is done | **Must** |
| 3 | Profile add-vs-change | Name, email and phone edits now go through one new route with `PC-` tickets | **Must** (if the app edits contact fields) |
| 4 | Universal search | Same search as the website | Recommended |
| 5 | Explore (read-only boards) | Lets members open any place's board | Recommended |
| 6 | Back Office, staff roles, staff actions on boards | Website-first by design | Optional, later |
| 7 | Board post language, translation and the voting lock | The website already locks posts. The owner turns on the strict B8 rules once the app calls `/open`. | **Must** before the B8 flag is turned on |

---

## 1. Public ID unification (`b162c90`, 2026-12-02)

**What changed.** A member now has exactly one Public ID: `users.public_id_12`, the permanent
12-digit number printed on the Q-Card. The older per-Account-ID `account_ids.search_code` is no
longer shown anywhere. It is still accepted when someone types it, but only until
`social_core.LEGACY_SEARCH_CODE_FALLBACK_UNTIL` = **2027-01-31**. After that date an old
search code finds nobody.

**Endpoints.**

| Endpoint | What it returns now |
|---|---|
| `GET /api/people/me` | `{public_id, search_code, account_history, account_requests}`. `public_id` is `public_id_12`. `search_code` is kept as an alias holding the **same** number, so an app that reads `search_code` already shows the right ID. Note that `account_history[].search_code` still holds each old Account ID's legacy code, so don't display that. |
| `GET /api/me` | Does **not** include a Public ID (it never did). Read it from `/api/people/me`. |
| Any "enter a Public ID" input (`/api/people/search`, `/api/family/node/<id>/link-invite`, referral, Qmail resolve) | Accepts the 12-digit `public_id_12`. Spaces and dashes are fine ("4060 2408 5969"). |
| `GET /api/search?q=<12 digits>` | `detected: "public_id"`, one person in `people[]` with `public_id` set (see §4). |
| Board posts (`/api/board/<level>`, `/api/explore/<id>`) | `author_public_id` is `public_id_12`. |

**App changes.**
- Read the member's own ID from `/api/people/me` → `public_id`. Show it grouped as `XXXX XXXX XXXX`.
- Stop showing `search_code` anywhere as "your ID", including on the Account IDs screen's history
  rows.
- Inputs that ask for a Public ID should allow 12 digits with spaces, and should say "Public ID
  (on your Q-Card)".
- Never accept or send a 9-digit number in a Public ID field. A 9-digit number is the Private ID,
  the sign-in credential.

---

## 2. Onboarding: welcome, tour, checklist and the 9-Qoin bonus (`121c904`, `728e850`)

**What changed.**
- Registration now marks every new member, assisted sign-ups included, with
  `welcome_status = "pending"`.
- The website opens with a first-day welcome that asks them to confirm they saved their Private ID.
  Then it shows a 4-stop tour and a 5-task "Getting started" checklist.
- Members with a welcome status are promised **9 Qoins**. The Qoins are **held** until all five
  tasks are done, then credited exactly once by the server. The app never credits anything itself.

**Endpoints.**

| Endpoint | Request | Response |
|---|---|---|
| `GET /api/onboarding` | none | `{tour: null\|"done"\|"skipped", review_done: bool, welcome: null\|"pending"\|"done"}`. **New field:** `welcome`. |
| `POST /api/onboarding/welcome` | `{}` | Marks the welcome done (the member confirmed they saved their Private ID). Same shape as above. |
| `POST /api/onboarding/tour` | `{status: "done"\|"skipped"}` | Same shape as above. Unchanged, still shared between web and app. |
| `GET /api/onboarding/checklist` | none | See the example below. **Also credits the bonus** the first time every task is done. |
| `POST /api/onboarding/checklist` | `{seen: "public"\|"global"}` and/or `{skip: true\|false}` | Same shape as GET. |

```json
{"tasks": [{"key": "key", "done": false}, {"key": "family", "done": false},
           {"key": "public", "done": false}, {"key": "global", "done": false},
           {"key": "contact", "done": true}],
 "done_count": 1, "total": 5, "complete": false,
 "bonus": {"amount": 9, "status": "held"},
 "credited_now": false, "global_account": false, "skipped": false}
```

**The five tasks and how each becomes done.** The app shows them and never decides "done" itself.

| key | Label | Done when |
|---|---|---|
| `key` | Save your Private ID | `POST /api/onboarding/welcome` was called (welcome no longer `pending`) |
| `family` | Add one family member | The member has added anyone to their family tree (read live) |
| `public` | Read or vote on a village post (a Global Account sees "Explore your country") | The app reports `{seen: "public"}` after showing that board, or the member votes |
| `global` | See your country on Earth | The app reports `{seen: "global"}` after showing it |
| `contact` | Add an email or phone | The account has one, or a pending change request for one (read live) |

**Bonus rules (server-side, for the app's wording only).**
- `bonus.amount` is 9 for members with a welcome status, and 0 otherwise (members who joined
  before 2026-12-03). If it is 0, don't mention a bonus.
- `bonus.status` is `"held"` until complete, then `"credited"`.
- `credited_now: true` appears on exactly one response, the one that credited it. Show a
  celebration then, and refresh the wallet balance.
- A second credit is impossible. The guard is `UPDATE ... WHERE bonus_credited_at IS NULL`.

**App changes.**
- After sign-in, if `GET /api/onboarding` → `welcome == "pending"`, show a "Keep your key" screen
  (save your Private ID), then call `POST /api/onboarding/welcome`.
- Show the checklist card on the Private/home screen until `complete`. Call
  `GET /api/onboarding/checklist` on each app open.
- **Skip.** `{skip: true}` is stored in the **website session cookie** (`qm_checklist_skipped`),
  which a Bearer-token client does not keep between requests. The app should therefore keep its
  own "skipped until next sign-in" flag locally and not rely on the `skipped` field.
- The tour: the website's tour has 4 stops (bottom bar, place tabs, timeline, Private ID). The app
  may keep its own tour, but must report it with `POST /api/onboarding/tour` so the member isn't
  shown both.
- Translations: the new checklist strings are English only on the website too (the 12 language
  files are not yet updated).

---

## 3. Profile editing: add vs. change (`62cf9d3`, `e5916b2`)

**What changed.** The four contact fields (name, middle name, email, phone) follow one rule,
decided on the server:

- **Empty to a value (add):** saved at once. A new email or phone is unverified.
- **A value to a different value, or to empty (change):** queued as a **`PC-000123`** ticket for a
  Mentor to approve. The old value stays in use until then.
- **One save can do both.** A member has at most one pending ticket, and a later save merges into
  it.

Date/time of birth and locations are **not** part of this. They keep their existing flows.

**Endpoints.**

| Endpoint | Request | Response |
|---|---|---|
| `GET /api/profile/save` | none | `{values: {name, middle_name, email, phone}, verified: {email, phone}, pending: null\|{ref, fields, reason, created_at}}` |
| `POST /api/profile/save` | any of `{name, middle_name, email, phone}` plus `reason` | `{saved: [...], queued: [...], ref: "PC-000001"\|null, state: {…as GET}}`, or 400 `{error}` (bad email/phone, already in use, too long) |
| `POST /api/profile/save/cancel` | `{}` | Withdraws the member's own pending ticket, or 404 if none is waiting |

A field left out of the body is untouched. A field sent as `""` is a request to clear it, which
counts as a change.

```json
{"saved": ["email"], "queued": ["name"], "ref": "PC-000001",
 "state": {"values": {"name": "Meera Joshi", "email": "m@example.com", "middle_name": "", "phone": ""},
           "verified": {"email": false, "phone": false},
           "pending": {"ref": "PC-000001", "fields": {"name": "Meera J"}, "reason": "typo",
                       "created_at": "2026-12-04 04:46:52"}}}
```

**App changes.**
- Use this one route for name, middle name, email and phone edits. Send only the fields the member
  touched.
- After saving, say which fields saved now and which went for approval, with the `PC-` number.
  Show the pending values under the live ones, with a "Withdraw" action.
- Ask for a reason only when a filled field is being changed or cleared.
- Treat `verified.email` / `verified.phone` as display only.

---

## 4. Universal search: `GET /api/search` (`ed32632`, `a5e6ff7`)

**What it does.** One search box for places and people, with the same matching as the website:

- exact ID;
- exact name, name starts with, or a later word starts with;
- sounds alike (`poori` finds Puri);
- inside a word, for 4 letters or more (`puri` finds Janakpuri, with `match: "inside"`, ranked
  after closer matches);
- closest spelling (`bhubneswar` finds Bhubaneswar);
- alternate names (`orissa` finds Odisha);
- "Puri, Orissa" qualifiers.

The searcher's own District and State rank first.

**Request.** `GET /api/search?q=<text>`. Optional parameters:

| Param | Meaning |
|---|---|
| `kind` | `all` (default), `places`, `people` |
| `tab` | `all` (default), `global` (Earth/Continent/Country), `public` (Zone to Village) |
| `level` | Only this level (`village`, `tehsil`, …). Default 20 rows instead of 3 |
| `limit`, `offset` | Rows per level, and paging within one `level` |
| `exact=1` | Exact names only. Expands a folded group row ("Puri, 11 villages") with `level=village&exact=1` |

**Response.**
```json
{"query": "rohini", "detected": "text", "read_as": [],
 "groups": [{"level": "village", "more": false, "items": [
     {"type": "place", "id": "CS.DL.3.4.1B", "level": "village", "name": "Rohini Sector 25",
      "context": "Bawana, North West Delhi, Delhi", "match": "prefix", "near": true}]}],
 "people": []}
```

- `detected` is one of `text`, `location_id`, `public_id` or `account_id`.
- `read_as` explains how a qualifier was read.
- `groups` are ordered best first. A row with `type: "group"` is a folded set of same-name places.
- `people[]` items: `{type: "person", user_id, name, public_id, account_id, place, location,
  gender, age_group, profile_picture_url, hidden, you, can_open_chat, match}`. Staff whose role
  covers that location also get the Account ID's place chain.

**Privacy (the server enforces it, and the app must not work around it).**
- People are found **by name** only inside the searcher's Family, Friends and Second-degree
  circles. Anyone can be found by their exact Public ID or Account ID.
- A `hide_identity` member is found by name only by their own Family, and otherwise appears masked
  (`hidden: true`).
- A bare 9-digit number (a Private ID) is never looked up and returns nothing.

**Errors.**
- 503 `{warming_up: true}` for about a minute after a website deploy, while the place index
  builds. Show "Search is getting ready" and retry.
- 429 `{rate_limited: true}` with `Retry-After: 1` after more than 10 searches in one second by the
  same member. Normal typing with a debounce never reaches it. If it happens, wait a second and
  send only the latest query.

**App changes.**
- A search screen grouped as Places then People. Tapping a place opens Explore (§5). Tapping a
  person opens a profile sheet with Message (`POST /api/people/open-chat` or
  `POST /api/people/message`) and Add to Family (`POST /api/people/invite` into the member's family group; the website first creates and moves a "My Family" group via `/api/people/groups/create` and `/api/people/groups/<id>/move` when none exists).
- Debounce typing (about 250 ms). Keep recent searches on the device only.
- `/api/people/search` (the older single-profile lookup) still exists. Prefer `/api/search` for any
  new screen.

---

## 5. Explore: read-only boards, `GET /api/explore/<Location ID>` (`dabbce6`)

**What it does.** Any signed-in member can open **any** place's Collective Board read-only, with
its level chain and statistics. Use `EARTH` for Earth. Location IDs may contain `/` (for example
`IND/CS`), so encode each part and keep the slashes.

**Response.**
```json
{"place": {"id": "CS.DL.3.4.1B", "level": "village", "name": "Rohini Sector 25", "label": "Village"},
 "breadcrumb": [{"level": "earth", "label": "Earth", "id": "EARTH", "name": "Earth"}, "…"],
 "tab": "public", "resident": false,
 "board": {"group": "Rohini Sector 25", "members": "<5", "qoins": 0, "readonly": true,
           "can_post": false, "posts": [{"id": 1, "title": "…", "content": "…", "author": "…",
           "author_public_id": "…", "status": "active", "score": 4, "voting_end": "…",
           "can_vote": false, "comments": []}]},
 "stats": {"total_humans": "<5", "gender": {"male": "<5", "female": "<5", "both": 0},
           "age_bands": [{"code": "A1", "label": "0–24", "count": 0}], "elements": {"Air": "<5"},
           "karma_total": 0},
 "notices": [], "staff": null}
```

**Rules the server enforces (the app only displays them).**
- **Every write flag is false**, even for residents. Posting and voting stay on the member's own
  board (`/api/board/...`), so this endpoint cannot be used to post or vote.
- For a visitor (`resident: false`):
  - a `hide_identity` author or commenter is shown as `author: "Private member"` with
    `author_private: true` and no ID or photo, unless the viewer is their Family;
  - `members` and stats counts of 1 to 4 arrive as the **string** `"<5"`.

  The app must accept number-or-string in those fields.
- Errors: 404 for an unknown Location ID, and 503 `{warming_up: true}` as in §4.

**`notices` and `staff`** come from Step 5 (staff actions, `492caeb`).
- `notices` is a list of `{id, title, body, at}`: official notices for the place, shown to
  everyone.
- `staff` is `null` for everyone except staff. The app can ignore it (see §6).

**App changes.**
- A read-only board screen: breadcrumb (each crumb opens that level), a Public/Global level strip,
  posts (open/voting first, then frozen), a full-post view with comments, and a statistics panel.
- For residents, add a "Go to my board" button to the app's normal board screen.
- No vote, comment, edit or delete controls on this screen.

---

## 6. Staff roles, the Back Office, and staff actions on boards (web-first)

These were designed for the website. **No phone-app work is planned for them.** They are listed so
the app doesn't break if a staff member uses it, and in case a mobile Back Office is wanted later.

**Roles.** `staff_core.roles_for()` decides roles on the server:

- **Mentor:** Founders (env var).
- **Manager:** `staff_roles`, scoped to a Location ID.
- **Council:** the current Nayak/Nayika, or a Q-Punch council member.
- **Agent:** `agents`.

Nothing about roles appears in `/api/me` except the existing `is_admin`.

| Endpoint | Purpose | Notes for a future mobile Back Office |
|---|---|---|
| `GET /api/office/me` | `{name, public_id, roles: [{role, label, level, location_id, location_name}], sections, tools}` | 403 for a non-staff member. The app's safe "is this person staff?" check |
| `GET /api/office/queue/<key>` | `{items: [{queue, source, id, ref, title, requester, location, status, created_at, assignee, extra}]}` | `key` comes from `sections[].items[].key`, or `all`. Refs: `PC-`, `ID-`, `RP-`, `CQ-`, `LA-`, `RC-`, `CS-`, `QS-` |
| `GET /api/office/cases/<id>`, `POST …/assign`, `…/claim`, `…/escalate` | Manager and Agent case desks | Same permission checks as the website |
| `GET /api/office/agents`, `GET /api/office/suppliers` | Agent roster (Mentor/Manager), supplier directory (Agent) | |
| `POST /api/office/explorer/open` | `{location_id, source, via}` → `{place, url}` and an audit row | Returns a **web page** URL (`/explore/<id>?embed=1`). In the app, call `/api/explore/<id>` instead |
| `GET /api/admin/staff`, `POST /api/admin/staff/grant`, `POST /api/admin/staff/<id>/revoke`, `GET /api/admin/audit` | Mentor-only staff management and audit log | Keep on the web |
| **Step 5 (`492caeb`):** `POST /api/explore/<id>/moderate/post {post_id, reason}`, `/moderate/comment {comment_id, reason}`, `/notice {title, body}`, `/message-council {subject, body}` | Staff return a post, hide a comment, publish a notice, message the council | 403 with a reason when the role doesn't cover the place, or when a council member is outside their sign's month. Each action writes `staff_actions`. They never post or vote |

**App implications.**
- **Returned posts.** A member's post can now be returned to them by staff as well as by the vote.
  `GET /api/board/removed` items gain `by_staff: bool` and `reason`, and `at` is the moderation
  time when staff returned it. The app's "returned posts" list should show the reason when
  `by_staff` is true.
- **Hidden comments** simply stop appearing in board responses. No app change is needed.
- **Official notices** are ordinary `announcements` rows for that place, so the app's existing
  announcements display picks them up.

---

## 7. Collective Board: post language, translation and the voting lock (`a11cf36`, `54e0fde`, `4093e16`)

**What changed.** Owner decisions B1 to B12 of the board translation plan (6 December 2026):

- Every board post now has a language, read from its script when it is posted. The author can
  correct it.
- A member can read a post from another language in their mother tongue. The heading is translated
  from the list, and the body once the post is opened.
- **Voting lock.** Opening a post the member can vote on locks it until they vote +1, 0 or −1. Until
  then they cannot open any other post, on any board. The lock is stored on the server, so it
  survives a refresh, signing out, and moving between the website and the app.
- Comments open only once a post is frozen (`status: "freeze"`). The server already refused comments
  on other posts; the website now hides the comment box too.

**The B8 flag, and why the current app keeps working.** Two rules need an app that calls
`/open`. Both are behind the server setting `QM_BOARD_STRICT_OPEN`, which is **on** by default since
app 1.0.7 shipped (set it to `0` to switch it off):

| | Flag off (`QM_BOARD_STRICT_OPEN=0`) | Flag on (default) |
|---|---|---|
| Post bodies in `GET /api/board/<level>` | Every post has its body, as before | A post the member still has to vote on has `content: null` and `locked_body: true`. An untitled one has a 90-character `teaser`. The body comes from `/open`. |
| `POST /api/board/vote` without `/open` first | Accepted, as before | A member's **first** vote on an active post is refused: 403 `board.open_first`. Changing a vote never needs a new open (B9). |

The lock itself works for every client from the start. An app that never calls `/open` never
creates a lock, so with the flag off nothing changes for the current app. The owner turns the flag
on only after confirming the app update is live. Until then, website and app members follow
different rules, and that is expected.

**New and changed endpoints.** All take the Bearer token. The new errors below carry an `error_code`
next to the existing English `error`.

| Endpoint | What it does |
|---|---|
| `GET /api/board/<level>` | Each post gains `lang_code` (e.g. `"hi"`, or null), `lang_name` (`{code, name, native}` or null), `translate_to` (`{code, name, native}` of the reader's mother tongue, or null when no link should show), `locked_body` and, when the body is withheld, `teaser`. Additive. |
| `POST /api/board/post`, `POST /api/board/<id>/edit` | Accept an optional `lang_code` (English or one of the 12). Send it only when the author picked a language; leave it out and the server detects it. The response includes `lang_code` and `lang_source` (`author` or `detected`). |
| `POST /api/board/detect-language` | Body `{title, content}`. Returns `{lang_code, language: {code, name, native}, choices: [...]}` for a "Written in: Hindi · change" chip. Runs locally on the server and stores nothing. |
| `POST /api/board/<id>/open` | Opens a post: `{post: {id, title, content, lang_code, status, level, score, voting_end, my_vote}, locked, can_vote}`. `locked: true` means the member must vote before opening another post. Opening the same post again is always fine. **409** `board.vote_pending` with `pending: {...}` (below) when a different post is waiting for their vote: show the vote popup for that post instead. 404 for a post they cannot see. |
| `POST /api/board/<id>/minimize` | The member set the post aside unvoted. Stamps the lock; the lock stays. 404 when that post is not waiting for their vote. |
| `GET /api/board/pending` | `{pending, released}`. `pending` is the post waiting for a vote, or null: `{post_id, level, group_id, title, teaser, lang_code, voting_end, opened_at, minimized}`. It never includes the body. `released` is a **one-time** notice, `{post_id, reason, title}`, when a lock ended without a vote because voting became impossible. `reason` is `closed` (the window ended), `gone` (deleted, or returned by staff) or `moved` (the member moved away from that place). |
| `GET /api/me` | Adds `board_pending` and `board_released`, with the same values as above, so the app can show the waiting bar at start-up without a second call. |
| `POST /api/board/vote` | Unchanged body `{post_id, value}`. The vote also releases the lock, in the same transaction. Flag on: 403 `board.open_first` (see the B8 table). |
| `POST /api/board/<id>/translate` | Body `{part: "head"}` or `{part: "body"}`. Head: `{title, untitled, author, source, target, cached}`. `title` is the title translated, or the start of an untitled post ending in "…". `author` is the author's name written in the reader's script; it is done on the server and never sent to the translation service. Body: `{content, source, target, cached}`. The body of a post the member still has to vote on is translated only after `/open` (403 `board.open_first`). |

**Translate errors.** Show the original text with a short message:

| `error_code` | Status | Message to show |
|---|---|---|
| `translate.unavailable` | 503 | "Translation is not available right now." |
| `translate.paused` | 503 | "Translation is paused until next month." (the monthly spending cap, B11) |
| `translate.limit` | 429 | "You have translated many posts this hour. Please try again later." (30 per member per hour, B11) |
| `translate.failed` | 502 | "Translation is not available right now." |
| `translate.bad_language`, `translate.too_long` | 400 | Hide the link. |

Translation needs the server's translation key. Until the owner adds one, every translate call
returns `translate.unavailable`, so the app must handle that from the first release.

**Who is never locked (B7).** `locked` is false, and no popup is needed, for:
- the member's own post;
- frozen and elevated posts, and council updates;
- boards the member does not live in (Explore, birth places);
- demo accounts.

**App changes.**
1. **Opening a post.** Call `POST /api/board/<id>/open` and show the body it returns, not the list's
   `content`. On 409 `board.vote_pending`, show the vote popup for `pending`. After that vote, open
   the post the member tapped.
2. **While `locked` is true:**
   - The Android Back button, swiping the screen away and the close button all show the vote popup
     instead of closing.
   - The popup has three large buttons: +1 Support (green), 0 Neutral (white), −1 Oppose (red). Each
     button carries a word, so colour is never the only signal.
   - The popup also has "Back to reading", which returns to the post.
   - A minimise button calls `/minimize` and shows the waiting bar.
3. **Waiting bar.**
   - On start-up, read `board_pending` from `/api/me`, or call `GET /api/board/pending`.
   - When it is set, show a bar reading "1 post is waiting for your vote", with the title and an
     Open button that calls `/open` again.
   - When `board_released` is set, show its message once. The message follows `reason`: "Voting
     closed on this post before you voted", "This post was removed before you voted", or "You
     moved away from this place, so this post no longer needs your vote".
4. **Translate link.**
   - Show "Translate to {translate_to.native}" only when `translate_to` is set.
   - Tapping it calls `part: "head"` and replaces the title and the author's name.
   - When the post is opened, call `part: "body"` too.
   - Label translated text "Machine translation from {lang_name}" with a "Show original" link.
   - Remember "show translated" per post on the device (B5). Nothing is stored on the server.
5. **Comments.** Show the comment box only when `status` is `"freeze"`.
6. **Compose (optional).**
   - Call `detect-language` as the author types (the website waits 600 ms after typing stops).
   - Show "Written in: X · change".
   - Send `lang_code` only if the author changed it.
7. **Text.** The website's labels are in the catalog under `board.*` (for example
   `board.translate_link`, `board.vote_to_close`, `board.support`, `board.neutral`,
   `board.oppose`, `board.waiting_one`), in English and Hindi.
8. **When the update is live,** tell the owner, so the B8 flag can be turned on.

**Privacy.** The Privacy page now says that the text of a post a member asks to translate (never
names or IDs) is sent to a translation service, and that the translation is kept for the next
reader. Every translation is labelled. Use the same wording in the app if it shows its own privacy
text.

---

## 8. Smaller changes the app may notice

- `/api/explore` and `/api/search` both need the place index, which is built after each deploy.
  Handle 503 `warming_up` the same way in both.
- Board comments in `/api/board/<level>` now carry an `id`, and comments hidden by staff are left out.
- The website's Admin Panel "LBE" routes (`/api/admin/lbe/*`, `/api/admin/board/<level>`,
  `/api/admin/viewable-locations`) were **removed** in `207a752`. If the app ever called them,
  switch to `/api/explore/<id>`.
- The website dashboard URL is now `/dashboard/<account_id>`. That only matters to the app for
  links opened in a browser.
- Ages (24 Dec 2026, `minor_core.py`): `GET /api/me` now carries `is_minor`, `adult_from`,
  `can_vote_qpunch`, `qpunch_vote_from` and `voting_age`. When `is_minor` is true, show the Board
  read-only (no post, comment or vote buttons) and hide business screens. When `can_vote_qpunch`
  is false (under 18), hide Q-Punch voting and perception votes; standing as a candidate stays
  25 to 60 as before. The server refuses these with
  403 (400 for perception) and `error_code` `minor.*`. Qoin spending needs an approved request (`/api/minor/spend`), and
  messages to anyone outside the member's family, guardians and council are refused. The website
  page is `/me/guardians`; the app can link there until it has its own screen.

---

## 9. Suggested order of app work

1. **Public ID** (§1). Small change, and it has a deadline (2027-01-31).
2. **Onboarding** (§2): welcome check, checklist card, `seen` reports from the board screens, and
   the bonus celebration.
3. **Profile edits** (§3).
4. **Search** (§4), then **Explore** (§5). Explore makes search results useful.
5. **Returned-post reasons** (§6).
6. **Board lock and translation** (§7). Ship it before the owner turns on `QM_BOARD_STRICT_OPEN`.
7. A mobile Back Office only if the owner asks for one.

Before starting, re-check each endpoint here against the website's `main`. The website may have
moved on after 4 December 2026.
