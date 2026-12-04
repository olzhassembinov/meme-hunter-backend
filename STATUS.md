# Status — Backend

Last updated: 2026-12-04
Deployed: **yes**, production `https://api.zyangame.online` runs `dev` at `e6a547b` (deployed 2026-11-26) as the systemd service `memehunter`

## Implemented and working

- Player registration and profile: `POST /players`, `GET /players/{id}` (coins, XP, rank, XP booster, daily streak)
- Progression: XP for every catch (coins × 5), ranks derived from XP, XP booster bought with coins (×2 / ×5 for 24 h)
- `GET /leaderboard` (top by XP plus the player's own position) and `GET /players/{id}/collection`
- Daily streak counted on photo submissions (Almaty days); streak freeze bought with coins (40 coins, max 2 held)
- Card hunting: `GET /cards/nearby` (approximate positions), `POST /cards/{id}/claim` (reveals the exact position, reserves the card for 30 minutes, `expires_at` in the response)
- Spots and respawn: a caught card comes back at its spot after 1 hour, rarity weighted towards spots with few photos; background job every minute; admin `POST/GET /admin/spots`
- Photo submission: `POST /submissions` with one JPEG; coins credited instantly; the response always returns `status: "sent"`
- Zones (PostGIS): `play_area` (cards only inside it, currently the KBTU campus) and `restricted`/`dangerous` (no cards inside); enforced in nearby, claim and admin card creation
- Admin API (admin login on the staff site or `X-Admin-Key`): create/list/deactivate zones, create cards, spots
- Staff web pages (`/staff`): login (admin and volunteer roles), review queue, review screen with photo, map, distance and 6-group accessibility form, accept/reject with reason
- Doskaz handoff: automatic sending switched off; volunteers and admins send selected accepted submissions with a button
- Database migrations with Alembic (revisions 0001–0007 on the server, 0008 on `feature/staff-security`)
- HTTPS through nginx; the app listens on 127.0.0.1 only
- Server hardened (2026-12-03): firewall (22/80/443 only), Postgres bound to localhost, SSH key-only + fail2ban, plain-HTTP nginx catch-all removed, system updates, nightly database backups (14 days)
- The app runs as a systemd service and the database container restarts automatically; both come back after a server reboot (checked 2026-11-26)
- Beta data on the server: KBTU campus play area and 3 spots (ramp, wheelchair parking sign, tactile tiles) with 7 card slots each

## In progress

- Branch `feature/staff-security` (tested locally, not deployed): login rate limit (5 failures / 15 min → 15-min lock),
  CSRF tokens on staff forms, security headers with CSP, `staff_actions` audit log (migration 0008), volunteers may
  send to doskaz, admin API also accepts an admin staff login, `/docs` off on the server (`DOCS_ENABLED=false`),
  staff passwords at least 12 characters
- Branch `feature/game-admin` (on top of staff-security, tested locally, not deployed): staff "Game" section for
  admins (`/staff/game`): map with zones, spots and cards; draw zones, place spots and cards by clicking, turn them
  off; lists under the map. New `GET /admin/cards`, `POST /admin/cards/{id}/deactivate`; new cards near a spot become
  its slots and get the rarity's coins; admin API changes need the CSRF token with a staff login and are audit-logged
- Branch `feature/memes` (on top of game-admin, tested locally, not deployed): meme library (migration 0009, new
  dependency Pillow). Admin page "Game → Memes" (add, edit, replace picture, turn off/on, record the source/rights
  holder; uploads checked, resized to 1024 px, metadata removed, stored as WebP). New cards get a random active meme
  of their rarity (`cards.meme_id`); public `GET /memes` (with `library_version`) and `GET /memes/{id}/image`;
  `meme_id`/`meme_image_url` added to nearby, claim and collection
- Next: deploy staff-security + game-admin + memes together

## Known gaps / not implemented yet

- `level` is legacy and always 1; use `rank`
- Rank names are placeholders (`rank_1` … `rank_5`)
- Cards created before the meme library have no meme until an admin presses "Give memes to cards without one"
- **No player authentication**: anyone who knows a `player_id` can act as that player
- Only the light priority rule exists (photo count per spot); the full priority formula and hunting areas are not implemented
- **`/cards/nearby` has no radius**: it returns every active card in the play area
- **One photo per submission** (multi-photo planned)
- Coins can only be spent on the XP booster and streak freezes (no shop)
- No stats page; no automatic doskaz review-status feedback
- Doskaz token is copied by hand and expires
- **Data is stored in France (Kamatera EU-FR)**: Kazakhstan's personal data law requires storage inside Kazakhstan; acceptable for the diploma beta, a Kazakhstan host is needed for a real launch
- No automatic photo deletion and no EXIF stripping yet (planned)
- iOS: backend-side nothing blocks it (HTTPS meets App Transport Security)

## Recent changes

1. `e6a547b` Progression, spawning and streak merged into `dev` and deployed; app runs as a systemd service
2. `2f13ba8` Daily streak and streak freeze
3. `f0ae866` Spots, 30-minute claim timeout and card respawn
4. `b5ad768` XP, ranks, XP booster, leaderboard and collection
5. `8d2c98d` README rewritten as API/ops reference; STATUS.md added
