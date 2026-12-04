# Meme Hunter — Backend

Backend of **Meme Hunter**, a location-based mobile game (Unity, Android/iOS) that turns the collection of
accessibility data about city infrastructure into a game. Players walk to real places, "catch" meme cards there
and photograph the place (ramps, entrances, tactile paving, parking signs). Staff review the photos, and accepted
data can be handed over to [doskaz.kz](https://doskaz.kz) ("Доступный Казахстан"), the national accessibility map.

This README is the reference for anyone working against the backend: the Unity client, designers, and their tools.
**What is implemented right now, and what is not, is in [STATUS.md](STATUS.md).** The history of how the backend
was built phase by phase is in [docs/phase-guide.md](docs/phase-guide.md).

---

## At a glance

| | |
|---|---|
| Stack | Python 3.13, FastAPI, SQLAlchemy 2 (async), Alembic, PostgreSQL 17 + PostGIS 3.6, Jinja2 (staff pages) |
| Production URL | `https://api.zyangame.online` |
| Hosting | Kamatera VPS (Ubuntu): nginx with HTTPS → uvicorn on `127.0.0.1:8000`; Postgres in Docker |
| Player auth | None yet: the client sends its `player_id` with each request |
| Admin auth | Staff site login (admin role) or `X-Admin-Key` header (API); username/password login for the staff web pages |

## How data flows

```
Player app ──► GET /cards/nearby ──► POST /cards/{id}/claim ──► POST /submissions (photo)
                                                                     │  coins credited instantly
                                                                     ▼
                                              Staff review page (/staff): accept / reject,
                                              fill in 6 accessibility groups
                                                                     │  admin presses "Send to doskaz"
                                                                     ▼
                                                               doskaz.kz request
```

- Players never see review results or anything about doskaz. The reward is paid at submission time.
- Cards exist only inside an active **play area** (currently the KBTU campus) and never inside a
  **restricted** or **dangerous** zone (roads, construction, etc.).

---

## Game API (used by the Unity client)

Base URL: `https://api.zyangame.online` (local development: `http://localhost:8000`).
Interactive docs: `/docs` (Swagger UI).

Conventions:
- IDs are UUID strings.
- Errors have the shape `{"detail": "<message>"}`.
- Coordinates are WGS84 decimal degrees (`lat`, `lng`).

### `GET /health`
Liveness check. → `200 {"status": "ok"}`

### `GET /privacy-notice`
The consent text, read from `docs/privacy-notice.md`:
```json
{ "version": 1, "short_text": "**Before you start hunting** …", "full_text": "### Who processes your data …" }
```
Both texts are Markdown. Show `short_text` with a "Read the full text" link (`full_text`) and an "I agree" button
before registration; send `version` back.

### `POST /players`
Create a player (registration = choosing a name, after agreeing to the privacy notice).

Request (JSON):
```json
{ "display_name": "Olly", "birth_year": 2004, "consent_version": 1 }
```
- `display_name`: 1–40 characters, spaces around it are trimmed.
- `birth_year`: optional, 1900 … current year (`422` otherwise). Only the year is stored, never shown to anyone else.
- `consent_version`: the `version` from `GET /privacy-notice`. Missing or outdated → `409 {"detail": "Accept the
  current privacy notice first (version 1, see GET /privacy-notice)"}` and **no account is created**.
  (While an old game build is still in use, `REQUIRE_CONSENT_ON_REGISTER=false` on the server lets registration
  through without it; such players get `consent_required: true`.)

Response `200`: the player profile (same shape as `GET /players/{player_id}`). The client stores `id` and sends it
with every later request.

### `PATCH /players/{player_id}`
Change the nickname and/or year of birth. Send only what changes:
```json
{ "display_name": "Olly K" }        { "birth_year": 2004 }        { "birth_year": null }
```
`birth_year: null` clears it. Response `200`: the profile. `422` for an empty name or impossible year, `404` unknown player.

### `POST /players/{player_id}/consent`
The player agreed to the current privacy notice (accounts created before consent existed, or after the notice got a
new version). Request `{ "version": 1 }`; wrong version → `409`. Response `200`: the profile.

### `GET /players/{player_id}`
Player profile: coins, XP, rank, XP booster and daily streak. Use it to refresh the profile screen and the booster timer.

Response `200`:
```json
{
  "id": "8c05163d-…", "display_name": "Olly",
  "currency_balance": 50, "level": 1,
  "xp": 650, "rank": "rank_2", "xp_to_next_rank": 850,
  "booster": { "active": true, "multiplier": 2, "expires_at": "2026-11-26T12:00:00Z", "seconds_left": 41230 },
  "current_streak": 6, "streak_freeze_count": 1, "streak_done_today": false,
  "birth_year": 2004, "consent_version": 1, "consent_required": false
}
```
- `xp_to_next_rank` is `null` at the top rank.
- Without an active booster: `"booster": {"active": false, "multiplier": null, "expires_at": null, "seconds_left": 0}`.
- `level` is legacy and always `1`; use `rank`.
- `current_streak` is the streak as it stands now: `0` if it has already burned out (more missed days than freezes),
  even before the next catch. `streak_done_today` is `true` once the player has submitted a photo today (Almaty day):
  show the flame lit; `false`: today's catch is still needed. See "Daily streak".
- `birth_year` is `null` until the player gives it: ask for it once (then `PATCH`).
- `consent_required: true` means the player has not agreed to the current privacy notice (old account, or the
  notice changed): show it and call `POST /players/{id}/consent` before letting them play.
- `404 {"detail": "Player not found"}`, `422` for a malformed id.

### `POST /players/{player_id}/boosters/xp`
Buy an XP booster with coins. It lasts 24 hours.

Request (JSON): `{ "multiplier": 2 }` (`2` or `5`)

Response `200`: the updated profile (as above).
- `400 {"detail": "Not enough coins"}`; `422` if the multiplier is not 2 or 5.
- Buying while a booster is active **replaces** it (new multiplier, new 24 h). Boosters do not stack.

### `POST /players/{player_id}/streak-freeze/buy`
Buy one streak freeze for 40 coins. No request body. A player can hold at most 2 freezes.

Response `200`: the updated profile (as above).
- `400 {"detail": "Not enough coins"}`, `400 {"detail": "Freeze limit reached"}`, `404 {"detail": "Player not found"}`.

### `GET /players/{player_id}/collection`
Cards the player has caught (rejected photos are not listed).

Response `200`:
```json
{
  "total": 7,
  "by_rarity": { "common": 4, "rare": 2, "epic": 1, "legendary": 0 },
  "cards": [
    { "card_id": "ae8bbba4-…", "rarity": "rare", "collected_at": "2026-11-24T12:30:00Z", "coins": 20, "xp": 100,
      "meme_id": "d0a70419-…", "meme_name": "Blue circle", "meme_image_url": "/memes/d0a70419-…/image?v=1796351683",
      "meme_image_url_png": "/memes/d0a70419-…/image?v=1796351683&format=png" }
  ]
}
```
Newest first. `xp` is what was actually credited (including a booster). `meme_*` are `null` for cards caught before
the card had a meme: show a picture by rarity for those. A meme turned off later still shows here.

### `GET /leaderboard?player_id=<uuid>&limit=20`
Players ranked by XP (ties: earlier registration first). `limit` 1–100, default 20. `player_id` is optional.

Response `200`:
```json
{
  "top": [ { "position": 1, "display_name": "Olly", "xp": 650, "rank": "rank_2", "cards": 7 } ],
  "me":  { "position": 14, "display_name": "Aru", "xp": 100, "rank": "rank_1", "cards": 1 }
}
```
`me` is the requesting player's own entry (also when outside the top), `null` without `player_id`.
Player ids are never exposed here.

### `GET /memes`
The active meme library, so the client can download the pictures once and keep them.

Response `200`:
```json
{
  "library_version": "2026-12-04T02:35:20.749880Z",
  "memes": [ { "id": "d0a70419-…", "name": "Blue circle", "rarity": "rare", "image_url": "/memes/d0a70419-…/image?v=1796351683",
      "image_url_png": "/memes/d0a70419-…/image?v=1796351683&format=png" } ]
}
```
- `library_version` changes whenever any meme is added, edited, turned off or on (`null` with an empty library).
  Re-download the list when it differs from the stored one.
- `image_url` (WebP) and `image_url_png` (PNG, for Unity) are relative to the API host (`https://api.zyangame.online`).

### `GET /memes/{meme_id}/image`
The meme picture, at most 1024 px: WebP by default, **PNG with `?format=png`** (Unity cannot decode WebP; transparency
is kept). Public, no login. Cached for a year: the `?v=` part of the URL changes when the picture changes, so always
use the URL as given (`image_url_png` / `meme_image_url_png` already contain `&format=png`). Turned-off memes still
serve their picture. The PNG copy is stored next to the WebP file (made on upload, or on the first request for older
memes).

### `GET /cards/nearby?lat=<float>&lng=<float>`
Cards a player can hunt.

Response `200`:
```json
[
  { "id": "ae8bbba4-…", "rarity": "rare", "approx_lat": 43.256, "approx_lng": 76.943,
    "meme_id": "d0a70419-…", "meme_image_url": "/memes/d0a70419-…/image?v=1796351683",
      "meme_image_url_png": "/memes/d0a70419-…/image?v=1796351683&format=png" }
]
```
- Returns **all** active cards inside the play area. `lat`/`lng` are accepted but not used for filtering yet (no radius).
- Positions are rounded to 3 decimals (~100 m). The exact position is revealed only by `claim`.
- `rarity` is one of `common`, `rare`, `epic`, `legendary`.
- `meme_id` / `meme_image_url` / `meme_image_url_png`: the meme this card shows; `null` if the card has none (show a picture by rarity).

### `POST /cards/{card_id}/claim`
Start hunting a card. It becomes reserved for this player.

Request (form-data): `player_id`

Response `200`:
```json
{ "card_id": "ae8bbba4-…", "lat": 43.2552918, "lng": 76.9436849, "rarity": "rare",
  "expires_at": "2026-11-25T14:30:00Z", "meme_id": "d0a70419-…", "meme_image_url": "/memes/d0a70419-…/image?v=1796351683",
      "meme_image_url_png": "/memes/d0a70419-…/image?v=1796351683&format=png" }
```
- `400 {"detail": "Card not available to claim"}`: the card is already claimed or caught, inactive, or outside the play area.
- Cards are **shared**: once claimed, nobody else can take it.
- The claim lasts **30 minutes** (`expires_at`, UTC). After that the card is released for everyone, and a late
  submission gets `400 "Card must be claimed by this player first"`.

### `POST /submissions`
Send the photos (1–3) of a claimed card.

Request (multipart form-data):

| Field | Type | Notes |
|---|---|---|
| `player_id` | text | must be the player who claimed the card |
| `card_id` | text | |
| `lat`, `lng` | text (float) | where the player stood |
| `photos` | file, 1–3 times | the photos of the object, in order; JPEG, PNG or WebP, max 10 MB each, 30 MB per request (nginx) |
| `photo` | file | older builds: a single photo (still accepted; counts as one of the 1–3) |

Response `200`:
```json
{ "submission_id": "6ce1a298-…", "status": "sent", "reward": 20, "xp": 100, "streak": 6 }
```
- `status` is always `"sent"` once the photo is stored and the coins are credited. The client must not interpret it further.
- `reward` = the card's coins; they are added to `currency_balance` immediately.
- `xp` = XP credited for this catch (card coins × 5, × booster multiplier if one is active).
- `streak` = the daily streak after this catch (the first catch of a day raises it; later catches that day leave it).
- `400 {"detail": "Card must be claimed by this player first"}`.
- `400 {"detail": "Send between 1 and 3 photos"}`.
- `400 {"detail": "Photo 2 rejected: …"}` if a file is empty, over 10 MB or not a picture. Nothing is stored and the
  card stays claimed, so the client can retry.
- Each photo is re-saved as JPEG (quality 90, longest side at most 4096 px, turned upright) **without any metadata**:
  no GPS tag, phone model or capture time is stored. See "Photo privacy and retention".
- The card becomes `submitted` and disappears from the map. If it belongs to a spot, a **new card appears at the
  same place one hour later** (see "Spots and respawn").

### Rarity, rewards and progression

| Rarity | Coins (beta cards) | XP (coins × 5) |
|---|---|---|
| common | 10 | 50 |
| rare | 20 | 100 |
| epic | 40 | 200 |
| legendary | 80 | 400 |

Coins and XP are stored per card (`base_reward`), so other values are possible.
XP only grows; coins are spent (XP boosters, streak freezes).

| Rank id | Minimum XP |
|---|---|
| `rank_1` | 0 |
| `rank_2` | 500 |
| `rank_3` | 1500 |
| `rank_4` | 3500 |
| `rank_5` | 7000 |

Rank ids are placeholders; the client maps them to display names. XP booster prices: ×2 = 50 coins, ×5 = 150 coins,
24 hours. All these numbers live in `app/progression.py`.

### Memes

Admins keep a meme library (staff page "Game → Memes"). Every new card (respawned or placed by an admin) gets a
**random active meme of its rarity** and keeps it for good. If the library has no active meme of that rarity, the
card has none (`meme_id: null`) and the client shows a picture by rarity. Older cards can be given memes with the
"Give memes to cards without one" button. Memes are never deleted, only turned off (no longer given to new cards).

### Daily streak

The streak counts **days with at least one submitted photo** (opening the app does not count). Days are Almaty
calendar days (midnight in Almaty, not UTC).

| Last catch was… | On today's first catch |
|---|---|
| never | streak = 1 |
| today | nothing changes |
| yesterday | streak + 1 |
| N days ago, missed days ≤ freezes held | one freeze is used per missed day, streak + 1 |
| N days ago, missed days > freezes held | streak starts again at 1, freezes are kept |

Streak freeze: 40 coins, at most 2 held. Numbers live in `app/streak.py`.

### Spots and respawn

A **spot** is a real place worth photographing (a ramp, an entrance, a parking sign). The cards around a spot are
its slots:

- When a card is caught, a new card appears at the same position **1 hour** later (a new `id`; the caught card stays in the collection).
- The new card's rarity depends on how many photos the spot already has (not rejected), `need = max(0, 1 − photos / 10)`:

| Rarity | Chance when the spot has no photos | Chance with 10+ photos |
|---|---|---|
| legendary | 15% | 5% |
| epic | 25% | 10% |
| rare | 35% | 25% |
| common | 25% | 60% |

  Chances move linearly in between, so players are pulled towards places with little data.
- Coins follow the rarity: 10 / 20 / 40 / 80.
- No respawn if the place is now inside a blocked zone or outside the play area, or if the spot is deactivated.
- Cards without a spot (created directly) do not respawn.
- A background job inside the app runs every minute: it releases expired claims and creates due respawns.
  All numbers are in `app/spawning.py`.

---

## Admin API (`/admin/...`)

Used by the staff "Game" page and for setup tasks. Access: a browser logged in to the staff site as **admin**
(changing requests must also send the session's CSRF token in `X-CSRF-Token`; the Game page does this), or the
`X-Admin-Key` header (`ADMIN_API_KEY` in `.env`, for Postman/curl). Volunteers get `403`.
Every change is written to the `staff_actions` audit log (`api-key` as the user when the key was used).

| Method & path | Body | What it does |
|---|---|---|
| `POST /admin/zones` | `{"name", "kind", "geojson"}` | Create zone(s). `kind`: `play_area`, `restricted` or `dangerous`. `geojson`: a Polygon/MultiPolygon, Feature or FeatureCollection (output of geojson.io works as is). Returns created zones and `cards_deactivated` |
| `GET /admin/zones` | – | Active zones with geometry (`?include_inactive=true` for all) |
| `POST /admin/zones/{id}/deactivate` | – | Turn a zone off (deactivated cards are not restored) |
| `POST /admin/cards` | `{"lat", "lng", "rarity"?, "base_reward"?, "bonus_reward"?}` | Create a card. `rarity`: common/rare/epic/legendary; `base_reward` defaults to that rarity's coins (10/20/40/80). Within 15 m of an active spot the card becomes its slot. `409` if inside a blocked zone or outside the play area |
| `GET /admin/cards` | – | Cards on the map (active and claimed; `?include_inactive=true` for all) with rarity, status, coins, `spot_id` |
| `POST /admin/cards/{id}/deactivate` | – | Remove an active or claimed card from the map (`409` otherwise) |
| `POST /admin/spots` | `{"name", "lat", "lng"}` | Create a spot. Existing cards within 15 m without a spot become its slots (`cards_linked`). `409` if the point is not allowed |
| `GET /admin/spots` | – | Spots with `photos`, `need`, `cards_active`, `cards_claimed`, `cards_respawning` |
| `POST /admin/spots/{id}/deactivate` | – | Stop respawning at this spot (cards already on the map stay) |
| `GET /admin/submissions` | – | Raw list of submissions (legacy, prefer the staff pages) |
| `POST /admin/submissions/{id}/review?decision=` | – | Legacy review endpoint (prefer the staff pages) |

Zone rules:
- **play_area:** if at least one is active, cards may exist only inside one. With none, the whole map is open.
- **restricted / dangerous:** no cards inside, even within the play area.
- Creating a zone deactivates existing cards that break the rules.
- The rules use `cards.location`, which Postgres computes from `lat`/`lng`, so cards inserted with plain SQL follow them too.

## Staff web pages (`/staff`)

Browser UI for volunteers and admins: `https://api.zyangame.online/staff`.

| Page | Who | Purpose |
|---|---|---|
| `/staff/login` | all staff | username + password (accounts are created with `scripts/create_staff.py`) |
| `/staff/queue` | all staff | Pending / Accepted / Rejected tabs, photo thumbnails, distance player↔card (red if > 50 m) |
| `/staff/submissions/{id}` | all staff | Large photo, map with card and player positions, accessibility form (6 groups: movement, limb, vision, hearing, intellectual, kids; full/partial/no/unknown), Accept / Reject with reason. Keyboard: A accept, R reject, N skip |
| `/staff/game/memes` | admin only | Meme library: add (name, rarity, source/rights holder, picture), edit, replace the picture, turn off/on; filter by rarity; counts of active memes per rarity; "Give memes to cards without one". Uploads: PNG/JPEG/WebP up to 5 MB, checked with Pillow, turned upright, shrunk to 1024 px, metadata removed, stored as WebP in `storage/memes/` |
| `/staff/game` | admin only | Map of zones, spots and cards. Draw a zone (click corners or type them, choose kind), place a spot or a card by clicking the map or typing latitude/longitude, turn any of them off from its popup or from the lists under the map. Clicks on existing shapes are ignored while adding. Esc cancels |
| "Send to doskaz" form | volunteers and admins | On accepted submissions: object name, address, category → sends the photo and a summary to doskaz |

Roles (stored in the `staff` table, separate from players):
- **volunteer** (database value `reviewer`): reviews submissions and sends them to doskaz.
- **admin**: everything above plus the "Game" section (`/staff/game`) and the admin API.

Photos are only served to logged-in staff.

### Security of the staff site

- **Login rate limit:** 5 failed logins within 15 minutes lock that IP and that username for 15 minutes (in memory,
  reset on restart). The page answers `429` and does not check the password while locked.
- **CSRF:** every staff form has a hidden `csrf_token` tied to the session; a POST without it gets `403`.
- **Headers:** Content-Security-Policy (scripts only from this site, unpkg for Leaflet, or inline blocks with a
  per-request nonce), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy`, HSTS on the server.
- **Session cookie:** signed, `HttpOnly`, `SameSite=Lax`, HTTPS-only on the server, 12-hour lifetime, renewed at login.
- **Audit log:** table `staff_actions` records logins (also failed and blocked), logouts, accept, reject,
  send-to-doskaz and every Game/Memes change with the staff member, submission, IP and time.
- **Passwords:** bcrypt hashes; `create_staff` requires at least 12 characters.
- **API docs** (`/docs`, `/openapi.json`) are off on the server (`DOCS_ENABLED=false`).

### Accessibility of the staff site (WCAG 2.2 AA)

Checked on 2026-12-04 with **axe-core 4.10** (rule sets wcag2a/aa, wcag21a/aa, wcag22aa, best-practice) on every
staff page in light and dark mode, plus manual keyboard and screen-reader checks. Result: **0 violations**; the only
"needs review" items are inside Leaflet's own map controls and attribution.

- **Contrast (1.4.3):** text on coloured buttons is white in light mode and near-black in dark mode (all ≥ 4.5:1);
  turned-off memes dim only the picture, not the text.
- **Keyboard (2.1.1):** everything on the Game map can be done without a mouse: spot and card forms have
  Latitude/Longitude fields, zones take a list of corners (`lat, lng` per line). Map clicks just fill these fields in.
- **Focus (2.4.7, 2.4.1):** visible 3 px focus ring on all links and buttons; a "Skip to content" link appears on the
  first Tab.
- **Structure (1.3.1, 2.4.6):** one `h1` per page (visually hidden on the queue and review pages), labelled
  navigation, `aria-current` on the active section and tab, named table columns.
- **Not colour only (1.4.1):** "far from the card" in the queue also has a ⚠ icon and hidden text.
- **Messages (4.1.3, 3.3.1):** login errors use `role="alert"`, Game map results are announced through a live region.
- **Target size (2.5.8):** text buttons are at least 24 px high.

To re-run: start the app locally, then run axe-core in a browser (e.g. the axe DevTools extension) on each `/staff` page.

### Server hardening (done 2026-12-03)

- Firewall (`ufw`): only ports 22, 80, 443 are open.
- Postgres listens on `127.0.0.1:5432` only (`compose/compose.yml`); DataGrip connects through an SSH tunnel.
- SSH: key login only (`PasswordAuthentication no`, `PermitRootLogin prohibit-password`), `fail2ban` bans repeated failures.
- nginx: only `api.zyangame.online` over HTTPS reaches the app (the plain-HTTP catch-all config was removed).
- Daily database backup at 02:00 Almaty (`db-backup.timer` → `/usr/local/bin/backup-db.sh` → `/root/backups`, 14 days kept).

## Photo privacy and retention

- **On upload** (`app/photos.py`): every hunt photo is checked with Pillow and re-saved without metadata.
- **Retention** (`app/retention.py`): a background job deletes photo files once they are no longer needed. Periods
  count from the staff decision and can be changed in `.env`:

  | Submission | Photo deleted | Setting |
  |---|---|---|
  | rejected | 14 days after rejection | `PHOTO_RETENTION_REJECTED_DAYS` |
  | sent to doskaz | 30 days after sending (`handoff_at`) | `PHOTO_RETENTION_SENT_DAYS` |
  | accepted, not sent | 90 days after acceptance | `PHOTO_RETENTION_ACCEPTED_DAYS` |
  | pending | never, until reviewed | |

  Only the files go (all photos of the submission): `path`/`photo_path` become empty and `photo_deleted_at` is set; the submission row (place, status,
  reviewer, reward) stays. The job runs at startup and then every hour; `PHOTO_RETENTION_ENABLED=false` stops it.
  Staff pages show "Photo deleted on …" and hide "Send to doskaz" for such submissions.
- **Scripts** (from the backend folder):
  - `python -m scripts.photo_retention --dry-run` lists photos past their period; without `--dry-run` deletes them now.
  - `python -m scripts.strip_exif --dry-run` counts stored photos that still carry metadata; without `--dry-run`
    cleans them (one-time, for photos uploaded before 2026-12-04; back up `storage/photos` first).
- **Warning flags** (`app/photo_flags.py`): after each upload a background check marks photos that are probably
  unsuitable; staff see a yellow box above the photo and a ⚠ chip in the queue. Nothing is rejected automatically.

  | Flag | How | Threshold (`.env`) |
  |---|---|---|
  | faces | OpenCV YuNet face detector; only counts faces, no identification, no face data stored | `FACE_FLAG_MIN_SCORE` (0.6) |
  | number plates | YOLOv9-tiny plate detector (`open-image-models`, MIT, ONNX Runtime) on the whole photo and four overlapping quarters, so small plates in parking photos are found | `PLATE_FLAG_MIN_SCORE` (0.4) |
  | near restricted zone | PostGIS `ST_DWithin` to active `restricted` zones | `RESTRICTED_FLAG_RADIUS_M` (300 m) |

  Every photo of a submission is checked; the staff box says which one ("photo 2: 1 face(s)").
  Result in `submissions.flags` (JSON, null = not checked yet; totals plus a `photos` list per photo). Photos are scaled to 1280 px for the check (about
  0.5–1 s each on one core, after the player's response). Missed photos are picked up by the hourly job (50 at a time);
  `PHOTO_FLAGS_ENABLED=false` turns the checks off. The two model files are not in git: download them once into
  `storage/models/`:
  ```bash
  mkdir -p storage/models
  curl -L -o storage/models/face_detection_yunet_2023mar.onnx \
    https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx
  curl -L -o storage/models/yolo-v9-t-640-license-plates-end2end.onnx \
    https://github.com/ankandrew/open-image-models/releases/download/assets/yolo-v9-t-640-license-plates-end2end.onnx
  ```
  A missing model only skips its check (`faces`/`plates`: null). `python -m scripts.check_photos` checks unchecked
  photos, `--all` re-checks every photo, `--explain` prints the raw detector scores of every photo without saving
  anything (use it to choose the thresholds).
- **Player-facing text:** `docs/privacy-notice.md` (what we store, why, how long, rights under Law 94-V).

## Doskaz handoff

- Automatic sending on submission is **off** (`DOSKAZ_HANDOFF_ENABLED=false`); submissions are stored with `handoff_status = held`.
- A volunteer or admin sends selected accepted submissions from the review page (`held`/`failed` → `sent`/`failed`).
- Doskaz auth is a manually copied `ACCESS_TOKEN` cookie value (`DOSKAZ_ACCESS_TOKEN`). It expires and must be refreshed by hand.

---

## Data model (main tables)

| Table | Key columns |
|---|---|
| `players` | `id`, `display_name`, `birth_year`, `consent_version`, `consent_at`, `currency_balance`, `level` (legacy), `xp`, `xp_booster_multiplier`, `xp_booster_expires_at`, `current_streak`, `last_active_date` (Almaty date), `streak_freeze_count`, `created_at` |
| `cards` | `id`, `lat`, `lng`, `location` (PostGIS point, computed), `rarity`, `base_reward`, `bonus_reward`, `status` (`active`/`claimed`/`submitted`/`inactive`), `claimed_by_player_id`, `claimed_at`, `spot_id`, `respawn_at`, `meme_id` |
| `submission_photos` | `id`, `submission_id`, `position` (1–3), `path` (null after retention deleted it) |
| `submissions` | `id`, `player_id`, `card_id`, `lat`, `lng`, `photo_path` (copy of photo 1, legacy), `handoff_status` (`held`/`sent`/`failed`), `review_status` (`pending`/`accepted`/`rejected`), `reviewer_id`, `reviewed_at`, `reject_reason`, `accessibility` (JSON), `xp_awarded`, `handoff_at`, `photo_deleted_at`, `flags` (JSON warnings), `created_at` |
| `zones` | `id`, `name`, `kind`, `area` (PostGIS geometry), `is_active`, `created_at` |
| `spots` | `id`, `name`, `lat`, `lng`, `location` (computed), `is_active`, `created_at` |
| `memes` | `id`, `name`, `rarity`, `source` (where the picture is from / rights holder), `image_path`, `is_active`, `created_at`, `updated_at` |
| `staff` | `id`, `username`, `password_hash` (bcrypt), `role`, `is_active` |
| `pending_bonuses` | legacy, no longer written |

All timestamps are stored as UTC. Staff pages show Almaty time.
The schema is managed with **Alembic** (`alembic/versions/`). Never create or change tables by hand.

---

## Running locally

Requirements: Python 3.13+, PostgreSQL with PostGIS (Postgres.app or Homebrew, or `docker compose up -d`).

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# create .env with the variables below
alembic upgrade head        # creates / updates all tables
python -m scripts.create_staff <username> admin
uvicorn app.main:app --reload
```

`.env` variables:

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | e.g. `postgresql+asyncpg://localhost/memehunter` |
| `DOSKAZ_BASE_URL` | default `https://doskaz.kz` |
| `DOSKAZ_ACCESS_TOKEN` | doskaz `ACCESS_TOKEN` cookie value |
| `ADMIN_API_KEY` | key for the `X-Admin-Key` header |
| `SESSION_SECRET` | random string that signs the staff login cookie (`python -c "import secrets; print(secrets.token_hex(32))"`) |
| `SESSION_HTTPS_ONLY` | `true` on the server (HTTPS), `false` locally |
| `DOSKAZ_HANDOFF_ENABLED` | `false` (default): no automatic sending to doskaz |
| `DOCS_ENABLED` | `true` (default) locally; `false` on the server hides `/docs` and `/openapi.json` |

`.env.db` (only for `compose.yml`): `DB_USER`, `DB_PASSWORD`, `DB_NAME`.

Schema changes: edit `app/models.py`, then
```bash
alembic revision --autogenerate -m "what changed"   # review the generated file
alembic upgrade head
```

## Deploying to the server

The server follows the `dev` branch. The app runs as the systemd service `memehunter`
(`/etc/systemd/system/memehunter.service`, uvicorn on 127.0.0.1:8000 behind nginx); the database is the Docker
container `db` with restart policy `unless-stopped`. Both start by themselves after a reboot.

On the server, in `/root/backend`:

```bash
docker exec db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > ~/backup-$(date +%F).sql   # backup first
git pull
uv pip install -r requirements.txt     # only if requirements.txt changed (e.g. Pillow was added for memes)
uv run alembic upgrade head
systemctl restart memehunter
curl -s https://api.zyangame.online/health
```

nginx (`/etc/nginx/conf.d/api.conf`) allows requests up to `client_max_body_size 30m` (three phone photos);
after changing it run `nginx -t && systemctl reload nginx`.

Useful commands:

| Command | What it does |
|---|---|
| `systemctl status memehunter` | is the app running |
| `journalctl -u memehunter -n 100` | last 100 log lines (`-f` to follow live) |
| `systemctl restart memehunter` | restart after a code change |
| `docker ps` | is the database container up |
| `systemctl list-timers db-backup.timer` | when the next nightly backup runs; files are in `/root/backups` |
| `fail2ban-client status sshd` | IPs currently banned for SSH attempts |

## Repository layout

```
app/
  main.py            app setup, routers, staff session cookie, security headers
  config.py          settings from .env
  database.py        async engine and sessions
  models.py          SQLAlchemy models (tables)
  schemas.py         request/response models for players
  routers/           game API (players, cards, submissions, leaderboard, memes) and admin API (admin, admin_zones, admin_spots), doskaz debug route
  staff/             staff web pages: login, review queue, review screen, doskaz sending, game map
  templates/staff/   HTML templates for the staff pages
  static/            CSS for the staff pages, game.js (the Game map page)
  zones.py           zone rules (play area, blocked zones)
  progression.py     XP, ranks and XP booster numbers
  streak.py          daily streak rules and streak freeze numbers
  spawning.py        claim timeout, card respawn, rarity chances (background job)
  security.py        staff-site security: headers/CSP, CSRF, login rate limit, audit log
  handoff.py         sending a submission to doskaz
  doskaz_client.py   HTTP client for doskaz.kz
  images.py          shared upload checks: is it a picture, turn upright, drop metadata (Pillow)
  photos.py          hunt photos: clean JPEG on upload, safe file deletion
  retention.py       photo retention rules and the hourly deletion job
  photo_flags.py     warning flags for staff: faces, number plates, near a restricted zone
  privacy.py         privacy notice text/version for the consent screen (from docs/privacy-notice.md)
  memes.py           meme picture conversion to WebP, picking a meme for a new card
  timeutil.py        UTC storage / Almaty display helpers
alembic/             database migrations
scripts/             create_staff.py, photo_retention.py, strip_exif.py, check_photos.py
docs/                phase-guide.md (build history), privacy-notice.md (player-facing data text)
STATUS.md            current state of the backend
```
