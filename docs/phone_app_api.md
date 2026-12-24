# Phone app ↔ website API

*Added 2026-09-28. Identical copies live in `Qumanity_App/docs/` and `Qumanity_DPG/docs/`.*

The website (`Qumanity_DPG`, Flask) is the **single backend** for the website and the phone app. Both platforms therefore share:
- accounts (9-digit Private ID + 5-digit PIN), 12-digit search codes and wallets
- the Collective Board, Q-Punch council, village sub-groups and personal groups
- private chats
- the 0_Earth folder writes

The app is a client of the same `/api/...` routes the website's pages use. There is no separate app backend and no copy of the data.

## Sign-in for the app
| Step | Call | Notes |
|---|---|---|
| Sign in | `POST /login` `{private_id, pin, client: "app"}` | returns `{token}` in addition to the website's normal reply; 5 wrong PINs lock the ID for 15 minutes |
| Register | `POST /api/auth/register` `{…, client: "app"}` | same body as the website wizard; returns `{private_code, token}` |
| Every call | header `Authorization: Bearer <token>` | valid for 30 days; the website then treats the request exactly like a signed-in browser session |
| Change PIN | `POST /api/user/pin` `{current_pin, new_pin, client: "app"}` | old tokens stop working; a fresh token is returned |

**How the tokens are built:**
- Tokens are signed with the website's secret key (`QM_SECRET_KEY`).
- They carry a fingerprint of the PIN hash, so changing the PIN cancels them.
- A bad or expired token gets `401 {"error": "Please sign in again"}`.
- Browser logins are unchanged: the website only returns a token when the request says `client: "app"`.

## Added to the website for the app
- `GET /api/me`: the dashboard's Private-profile data as JSON. The readable IDs and the 9-digit code are left out; the code is revealed only through `POST /api/user/private-code` with the PIN.
- `POST /api/user/pin`: change PIN. The website had no change-PIN route yet, only "forgot PIN".
- `QM_HOST=0.0.0.0` makes the site reachable from phones on the same Wi-Fi. The debugger is then off unless `QM_DEBUG=1`.
- **Fix:** registration now creates the new account's 12-digit search code at once. Before this, it only appeared after a server restart (start-up backfill), so new users could not be found.

## App tour and the one-time rating (added 2026-09-29, `review_core.py`)
- `GET /api/onboarding` returns `{tour: null|"done"|"skipped", review_done}`.
- `POST /api/onboarding/tour` takes `{status: "done"|"skipped"}`.
- `POST /api/reviews` takes `{rating: 1–5, text: ≤100 characters, allow_public}`.
  - It works **once per member**: a second attempt returns 409.
  - `{decline: true}` ("No thanks") also uses that chance.
- `GET /api/reviews/public` needs no sign-in. It returns the average over all ratings and the reviews that are **both** allowed public by the member **and** approved by an admin, showing first name and village only.
- `GET /api/admin/reviews` and `POST /api/admin/reviews/<id>/approve` `{approved}` are for admins only.

The app shows the tour once after the first sign-in (skippable, and it can be replayed from Settings). Then comes the rating, whether the tour was finished or skipped.

## Registering someone else, Account IDs, election labels (2026-09-29)
- **Register a new member:** `POST /api/auth/register` with `assisted: true`.
  - On the website, the signed-in member is the helper and stays signed in as themself.
  - In the app, the helper has signed out and sends `helper_private_id` + `helper_pin`. These are checked **before** the account is created, with the same 5-tries lock as sign-in; a wrong PIN returns 403.
  - The helper is the referrer and is stored in `users.referred_by_user_id`.
  - **Historical, as of this section's original 2026-09-29 date, no longer current**: at the time
    this section was written, registration involved a **cash donation** split between the 8
    location wallets, the helper and the new member. **That payment path was removed on
    2026-10-11** (`ed23d01 chore(payments): remove Razorpay integration; Qoins are earned only`)
    — confirmed against the current code: `wallet_core.py`'s own module docstring states "Qoins
    are earned, never purchased: there is no payment or donation path," and `app.py`'s
    registration route never reads a `donation_amount` field at all. **What happens now instead**:
    `wallet_core.apply_free_registration()` mints a single, free (not paid, not cash) ₹1-reference
    Qoin and splits it 10 paise at a time across the same 8 location tiers, the referrer, and the
    new member (with no referrer, their share folds into the new member's) — the *split
    mechanism* survives structurally, but nothing is donated and no money changes hands. The
    registration response itself carries no `donation` object, by design (see "No payments" below).
  - Nobody is signed in afterwards: the reply carries `assisted: true` and no token.
- **Account IDs:**
  - `GET /api/people/me` returns `account_history` (with row `id`) and `account_requests`.
  - `POST /api/people/account-ids/switch` takes `{row_id}`. The member's Public and Global pages follow the active one.
  - `POST /api/people/account-ids/request` takes `{present_location}`, one pending request at a time.
  - The council approves with `/api/admin/account-ids…`. Automatic approval through a local shop's payment is not built; it needs a shop/payments module.
  - **2026-11-08 (C1 security correction):** both of the above now run the same present-location
    validation the website's profile-change flow always has — full geography-ancestry checks,
    real-village existence, and a hard Global↔Public account-boundary lock, re-checked
    independently at both submission and approval. A request that would flip the account's
    classification (e.g. a Global Account requesting a Subcontinent village) is rejected (400) at
    submission and never reaches the council; a request that was valid when submitted but would
    no longer be valid by approval time (because the member's own account state changed while it
    sat pending) is rejected at approval too. The app's existing generic error handling on this
    screen (`mobile/src/app/account-ids.tsx`) already surfaces a rejection's message correctly —
    no app-side change was needed.

### Global Account (2026-11-08)
A member whose Present Location's country is outside the 10 Public Account Activation countries
(India, Nepal, Bhutan, Bangladesh, Myanmar, Sri Lanka, Pakistan, Balochistan, Afghanistan,
Maldives) registers as a **Global Account** instead of a Public Account. This is decided
**server-side only**, derived live from `present_location_json`'s country — never a client-sent
flag, never a persisted column.
- **Registration**: for a Global Account, `present_location` in the `POST /api/auth/register` body
  must stop at `{continent, country}` — no `state`/`zone`/`district`/`tehsil`/`village` key.
  Submitting any of those is rejected (400), not silently dropped.
- **`GET /api/me`** now returns `is_global_account: boolean`. Use it for UI decisions (e.g. hiding
  the Public tab), but never as a substitute for a real authorization check — every backend
  permission check re-derives its own rule from `present_location_json` independently.
- **Q-Punch (village election)**: a Global Account can never be eligible — `GET
  /api/qpunch/village`, `POST /api/election/nominate`, `POST /api/election/vote` all reject it
  (404/400) at the backend, regardless of what the app's own UI shows or hides.
- Birth location is unaffected — it has never been restricted to the 10 countries, for either
  account type.
- **Election history:** "Lok Sabha" is now **National Election** and "Vidhan Sabha" is **State Election**.
  - `/api/election-sentiment/country|state/<id>` percentages appear on Country and State pages only.
  - Party lists were updated to each country's latest election (see `election_core.PARTIES_BY_COUNTRY`).

## Routes the app uses
- **Locations:** `/api/world-data`, `/api/subcontinent`, `/api/subcontinent/districts`, `/api/india-villages/<tehsil or district id>`
- **Registration helpers:** `/api/zodiac/preview`
- **Board:** `/api/board/<level>`, `/api/board/post`, `/api/board/vote`, `/api/board/comment`, `/api/board/removed`
- **Council and sub-groups:** `/api/qpunch/<level>`, `/api/qpunch/volunteer`, `/api/subgroups…`, `/api/chat/<id>`
- **People:**
  - search and profile: `/api/people/search`, `/api/people/me`
  - groups: `/api/people/groups…`
  - requests: `/api/people/invite`, `/api/people/message`, `/api/people/inbox…`
  - private chats: `/api/people/chats…`
- **Wallet:** `/api/wallet/balance[/<tier>/<id>]` (Earth's id is `EARTH`), `/api/wallet/history`, `/api/wallet/donate` (simulated), `/api/qoins/config`, `/api/qoins/preview`
- **Account:** `/api/election-history`, `/api/user/languages`, `/api/user/private-code`, `/api/auth/forgot-pin/*`, `/api/auth/recover-id`
- **Statistics:** `/api/location/stats/<level>/<id>`, `/api/earth/stats`
- **Connection check:** `/api/zodiac/current`

## Checking it
`python3 Qumanity_App/tools/website-check/check_app_api.py` runs 87 checks. It registers two people, then goes through:
- sign-in, posting and voting, all 8 boards and councils
- search by 12-digit code, a message request that is accepted, private and family chats
- wallet, election history, languages, and a PIN change
- bad and missing tokens, and that the website dashboard still works

It works on a **temporary copy** of the database and a temporary 0_Earth folder, so it can be run at any time.

## Monthly sign election (pilot: Rohini Sector 24, `CS.DL.3.4.1A`) — added 2026-09-29

Every month belongs to one sun sign. The election for that sign runs in 4 weeks:

| Week | Dates (Libra 2026) | What happens |
|---|---|---|
| 1 · Candidates come forward | 23–30 Sep (8 days from the sign's start) | Same-sign men and women aged 25–60 living here stand; at most **3 per gender** (chosen at random when more stand) |
| 2–3 · Voting | 1–14 Oct (14 days) | Every same-sign resident aged 5+ votes once — men for a male candidate, women for a female candidate |
| 4 · Results | 15–22 Oct | Most votes wins (tie → earliest nomination). Winners serve **1 year** (15 Oct 2026 – 14 Oct 2027) |

- `GET /api/qpunch/village` → adds `election` (sign, element, status, `week`, `weeks[4]`, `candidates{male,female}`, `turnout`, `eligible_voters`, `winners` + term) and `guide` (`my_sign`, `my_gender`, `role`, `text`, `action` = `stand`/`vote`/null, `can_stand`, `can_vote`, `voted_genders`). Only on the pilot village.
- `GET /api/election/status` → also `guide`, `weeks`, `week`. `GET /api/election/summary` → the `election` object.
- `GET /api/notifications/summary` → `election` = `{sign, week, action, text}` when the member has something to do (counted in `total`).
- `POST /api/election/nominate` `{reason, why_vote, changes, past_work?}` · `POST /api/election/vote` `{candidate_user_id, gender}`.
- Admin automation: `POST /api/admin/election/auto-nominate` (week 1), `POST /api/admin/election/auto-vote` `{turnout?}` (weeks 2–3).

## Dashboard parity calls — added 2026-09-29
`GET /api/timebox`, `GET /api/lunar/phase`, `GET /api/karma/me` (app: Private → Time-box & Kundali) ·
`GET|POST /api/perception/{country|zone}/<id>[/vote]` (Country and Zone pages) ·
`GET /api/referrer/me`, `POST /api/referrer/apply {note}` (Q-Punch) ·
`POST /api/dashboard/edit-request {name?, email?, phone?, dob?, tob?, reason}` (Private → Change my profile).

## Website changes of Oct 2026 that the app follows (synced 2026-10-06)

- **Server:** release builds talk to `https://qumanity.in` (Railway); `expo start` builds still default to the Mac on the same Wi-Fi. The sign-in screen can override either.
- **No payments (removed 2026-10):** `/api/payment/order`, `/api/payment/verify` and `/api/registration/donation-preview` are gone, along with the app's Razorpay WebView. Qoins are earned through civic activity, never purchased (see `docs/qoins_earn_reference.md`).
- **Registration:** no referral code or volunteer PIN any more. The only referrer is the member doing an assisted registration.
  - Registration is always free; there is no fee or payment step.
- **Hidden results:** `/api/election-sentiment/...` returns `{visible:false, reason}` until 2028 (or until the Founder opens it). Perception GETs return `pro_count/anti_count: null`, `results_visible:false` and `results_reason`. Voting still works.
- **New endpoints the app uses:**
  - `GET /api/me/kundali`: Moon-based Vedic chart SVG, planet table, house strength, elements and dasha. **New website route, added 2026-10-06.**
  - `GET /api/karma/collective/<level>/<id>`;
  - `GET /api/scoreboard/india`;
  - `GET /api/founder-message?lang=`;
  - `POST /api/user/languages {preferred: code}`;
  - `/api/me` adds `birth_location_struct` and `preferred_language`.

## 2026-10-26 sync: profile pictures, middle names, referral by Public ID, Family Tree

### Profile pictures
- **Upload:** `POST /api/profile/picture`, multipart/form-data, field **`picture`**.
  - png/jpg/jpeg/webp only, max **3 MB**; the extension and the declared type must agree.
  - It takes effect immediately; no council approval.
  - The website re-encodes every upload to a 256×256 JPEG and strips EXIF data, including GPS location.
  - App: `Q.uploadProfilePicture({uri, name, type})` uses `client.upload()`. It doesn't set a JSON Content-Type, so fetch adds the multipart boundary.
- **Serve:** `GET /api/users/<id>/profile-picture`.
  - The website decides **per viewer**: for a member with `hide_identity`, only their family gets the picture; everyone else gets a 404.
  - So the app always sends the sign-in token (`authHeaders()`) on image requests, and `<Avatar>` falls back to initials on a 404.
- **Where the URLs come from:**
  - `/api/me` → `profile_picture_url` (added 2026-10-26, website `ca3a10f`), plus `profile_picture_updated_at`, used to refresh the cached image after an upload;
  - board posts → `author_profile_picture_url`; comments, chat messages and member rows → `profile_picture_url`;
  - private chats → `with_profile_picture_url`; people search → `profile_picture_url`.
  - Inbox rows carry only `from_user_id`; the app builds the URL with `Q.pictureUrlFor(id)`.

### Middle name
- `POST /api/auth/register` accepts an optional `middle_name`, and `/api/me` returns it. The website shows `name` unchanged and keeps the middle name as a separate field.
- To change it later: `POST /api/dashboard/edit-request {middle_name, reason}`, approved by the council like the other name fields.

### Referral by Public ID
- `POST /api/auth/register` accepts `referred_by_public_id` (the 12-digit search code). A blank or unknown value is ignored, never an error.
- In an assisted registration the helper always wins, so the app hides the field while "I'm registering someone else" is on.
- The app remembers the signed-in member's Public ID on the phone (`lib/remembered.ts`, key `qm_public_id`) and pre-fills "Referred By" with it. The member can clear it.

### Family Tree (family units)
- `GET /api/family/status` → `{activated, groups:[{id, name, is_admin, is_founder, members}]}`.
  - Activation (the 6-step wizard, `POST /api/family/activate`) **stays on the website**. Until a member has activated, the app's Family Tree screen links them there.
- `GET /api/family/node/<unit id>/neighborhood` → `{group_id, name, husband, wife, is_dormant, is_admin, members, unmarried_children[], parent_groups[] (with side), child_groups[]}`.
  - Despite "node" in the path, the id is a family unit. A non-member gets **404** (not 403), and the app shows "Ask to join".
- `GET /api/family-groups/<id>/members` → `{members: MemberRow[]}`, with admins first.
  - Personal group chats (`/api/people/groups/<id>/messages`) return the same `members` row shape.
- **Invite:** `POST /api/family-groups/<id>/invite {user_id}`. It takes a **resolved user_id, never a Public ID**: first `GET /api/people/search?q=<12 digits>`, show the person, then invite. Admins only.
  - The invite arrives in `/api/people/inbox` as `kind: "family_group_invite"`, with `family_group_name`; accepting adds the invited person.
- `POST /api/family-groups/<id>/join-request` (the inbox kind is `family_group_join`) and `POST /api/family-groups/<id>/leave`.

Checks for all of the above are in `tools/website-check/check_app_api.py` (138 pass as of 2026-10-26).

## Android APK distribution — 2026-11-12

The Android app is hosted by the website itself; there is no store listing yet.

- **File:** `static/downloads/qumanity.apk` (91,708,421 bytes), committed in `d75b661`.
- **Link:** `GET /app` (`app.py`, `download_app()`) answers `302` to `/static/downloads/qumanity.apk`, so the file is served as a normal static download. Public, no login. It is an **APK, not a landing page**: it installs on Android only, and the phone asks the user to allow installs from the browser.
- **QR code:** `docs/pitch_materials/qumanity_app_qr.png`. It was generated outside the repo with a dynamic-QR service and encodes the short link `https://qrco.de/bh6DAQ`, which currently redirects to `https://qumanity.in/app`. The chain is therefore QR → `qrco.de` → `/app` → the APK. If that service's redirect is ever switched off, the QR stops working; a static QR that encodes `https://qumanity.in/app` directly does not depend on it.
- **Updating the APK:** replace the file at the same path and redeploy. The QR and the `/app` link do not change.

## Account recovery fallback: "I don't have a Family Tree" — 2026-11-14

Backend and Admin Panel only in this pass -- **the Phone App sign-in UI itself has not been
built**. This is the fourth option the sign-in screen's recovery menu should eventually offer,
alongside Forgot PIN (OTP), Forgot Private ID (Admin-ticket), and Family Tree recovery -- for a
member who can use neither of the other two self-service paths and has no usable Family Tree.
The app never needs to know this reuses `admin_queries` internally; it only ever calls the one
public route below.

**`POST /api/recovery/admin-ticket`** — public, no session, no `Authorization` header needed.

Request body (all four fields required):
```json
{
  "name": "Full Name",
  "date_of_birth": "1990-05-15",
  "present_location": {
    "continent": {"id": "O_AS", "name": "Asia"},
    "country": {"id": "O_AS_IND", "name": "India"},
    "state": {"id": "CS.DL", "name": "Delhi"},
    "zone": {"id": "IND/CS", "name": "Central State"},
    "district": {"id": "CS.DL.3", "name": "North West Delhi"},
    "tehsil": {"id": "CS.DL.3.4", "name": "Bawana"},
    "village": {"id": "CS.DL.3.4.1A", "name": "Rohini Sector 24"}
  },
  "contact_method": "phone",
  "contact_value": "+911234567890"
}
```
- `present_location` is the **exact same canonical location object** every other route in this
  app already uses (continent/country, or the full state→village chain for a Subcontinent
  country) -- the same shape `/api/auth/register` accepts for `present_location`. For a Global
  (non-Subcontinent) country, only `continent`/`country` are sent; every other level is rejected
  if present, not silently dropped.
- `contact_method` is exactly one of `"phone"`, `"email"`, `"member_private_id"`.
- `contact_value` holds the value for whichever method was chosen:
  - `phone`: digits, spaces, hyphens, optional leading `+`, 7-20 characters.
  - `email`: a normal email address.
  - `member_private_id`: **another Qumanity member's** 9-digit Private ID (digits only, any
    formatting is stripped server-side) -- someone who might help the Admin reach or verify the
    requester. This is never the requester's own Private ID (the form must not collect that --
    the whole point of this path is that they don't have it), and it does not need to be a
    relative or Family Tree connection.

Success — `201`:
```json
{
  "status": "received",
  "message": "Your request has been sent to the Admin. They will contact you using the details you provided.",
  "reference": "REC-000123"
}
```
`reference` is a safe, non-enumerable string (`REC-` + a zero-padded number) -- never the raw
internal ticket id. There is deliberately **no status-check route** for this reference (unlike
the Family-Tree recovery flow's tracking code) -- the Admin contacts the person directly using
the details they submitted; show the confirmation message above and nothing else.

Errors:
- `400 {"error": "<validation message>"}` — missing/malformed field, invalid date of birth
  (not a real past date), unsupported `contact_method`, malformed `contact_value` for the chosen
  method, or a location that fails the same structural/ancestry checks registration itself
  applies to a fresh `present_location`.
- `429 {"error": "Too many requests. Please try again later."}` — rate-limited, 5 requests per
  hour per caller IP.

**Enumeration behavior:** when `contact_method` is `"member_private_id"`, this route **never**
looks that id up against real accounts, format-validates only (exactly 9 digits after stripping
non-digit characters) -- its success/failure and timing never depend on whether that id is real.
Resolving it happens later, Admin-side, only after the Admin has independently verified the
requester's identity.

No raw PIN, revealed Private ID, or any other sensitive value is ever returned by this route, and
nothing it returns requires the Phone App to know anything about `admin_queries`, ticket
categories, or the Admin Panel.

## December 2026 website changes the app follows — added 2026-12-22

The full contract, with request and response examples, is in `docs/PHONE_APP_MIGRATION_PLAN.md`
(written 4–7 December 2026). The app implemented all of it in app 1.0.7 (app commits
`2550444`…`1b315e7`). In short:

| Area | Routes | What the app must do |
|---|---|---|
| Public ID (`b162c90`) | `GET /api/people/me` → `public_id` | Show `public_id_12` (the 12-digit Q-Card number) as the member's Public ID. The old `account_ids.search_code` is still accepted when typed only until **2027-01-31**. Never put a 9-digit Private ID in a Public ID field. |
| Onboarding (`121c904`, `728e850`) | `GET /api/onboarding`, `POST /api/onboarding/welcome`, `POST /api/onboarding/tour`, `GET`/`POST /api/onboarding/checklist` | Show the welcome while `welcome == "pending"`; read the 5-task checklist. The server holds and credits the 9-Qoin bonus; the app never credits anything. The website keeps "skip checklist" in its session cookie, so the app keeps its own flag. |
| Profile add vs. change (`62cf9d3`, `e5916b2`) | `GET`/`POST /api/profile/save`, `POST /api/profile/save/cancel` | Adding a value saves at once; changing or clearing one opens a `PC-000123` ticket for a Mentor. |
| Universal search (`ed32632`, `a5e6ff7`) | `GET /api/search?q=` | Same matching and ranking as the website; limited to 10 searches a second per member. |
| Explore (`dabbce6`) | `GET /api/explore/<Location ID>` (`EARTH` for Earth) | Read-only boards for any place, with counts under 5 shown as `"<5"`. |
| Board language and voting lock (`a11cf36`, `54e0fde`, `4093e16`) | `POST /api/board/<id>/open`, `POST /api/board/detect-language`, `GET /api/board/<level>` | Call `/open` before reading or voting. `QM_BOARD_STRICT_OPEN` is **on** by default since `3fcde2d`: a locked post has no body in the list, and a first vote without `/open` is refused (403 `board.open_first`). |
| Back Office | `/office` and its staff routes | Website-only by design; no app work planned. |
