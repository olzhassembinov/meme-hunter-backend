# Status — Backend

Last updated: 2026-12-04
Deployed: **yes**, production `https://api.zyangame.online` runs `dev` at `ec4cbec` (deployed 2026-12-04) as the systemd service `memehunter`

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
- Photo data protection (deployed 2026-12-04): photos re-saved without metadata on upload; automatic deletion 14 d after rejection, 30 d after sending to doskaz, 90 d after acceptance (migration 0010); player-facing text `docs/privacy-notice.md`
- Staff pages meet WCAG 2.2 AA (deployed 2026-12-04): axe-core 0 violations, Game map usable by keyboard
- Staff site security (deployed 2026-12-04): login rate limit (5 failures / 15 min), CSRF tokens, security headers with CSP, `staff_actions` audit log with the real client IP, `/docs` off on the server, staff passwords at least 12 characters
- Staff "Game" section for admins (deployed 2026-12-04): map of zones, spots and cards with drawing/placing/turning off; `GET /admin/cards`, `POST /admin/cards/{id}/deactivate`
- Meme library (deployed 2026-12-04): admin page "Game → Memes", cards get a meme of their rarity, public `GET /memes` and `GET /memes/{id}/image`, `meme_id`/`meme_image_url` in nearby, claim and collection
- Volunteer accounts: see Submissions only (no Game section) and may send accepted submissions to doskaz (checked on the server 2026-12-04)
- Doskaz handoff: automatic sending switched off; volunteers and admins send selected accepted submissions with a button
- Database migrations with Alembic (revisions 0001–0010 on the server)
- HTTPS through nginx; the app listens on 127.0.0.1 only
- Server hardened (2026-12-03): firewall (22/80/443 only), Postgres bound to localhost, SSH key-only + fail2ban, plain-HTTP nginx catch-all removed, system updates, nightly database backups (14 days)
- The app runs as a systemd service and the database container restarts automatically; both come back after a server reboot (checked 2026-11-26)
- Beta data on the server: KBTU campus play area and 3 spots (ramp, wheelchair parking sign, tactile tiles) with 7 card slots each

## In progress

- Branch `feature/photo-flags` (tested locally, not deployed): yellow warning flags for staff on hunt photos: faces
  (OpenCV YuNet), possible number plates (OpenCV Haar cascade), taken within 300 m of a restricted zone; computed in
  the background after upload and hourly for missed ones; migration 0011 (`submissions.flags`); new dependency
  `opencv-python-headless`; face model downloaded separately into `storage/models/`; `scripts/check_photos.py`
- Next: deploy photo-flags, then `birth_year`, then multi-photo submissions, then the priority formula and hunting areas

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
- Player age is not collected yet (planned: `birth_year`, decision on minors after reading the law)
- No way for a player to delete their own account (needs player authentication first); deletion requests are handled by hand
- Staff CSS/JS have no cache-busting: after a deploy, browsers may show the old style until a hard reload
- iOS: backend-side nothing blocks it (HTTPS meets App Transport Security)

## Recent changes

1. `ec4cbec` Accessibility fixes (WCAG 2.2 AA) for the staff pages, deployed
2. `da512d4` Photo metadata stripping, photo retention, privacy notice, deployed
3. `4c5cab5` Staff security, Game section and meme library merged into `dev` and deployed (2026-12-04)
4. `e6a547b` Progression, spawning and streak merged into `dev` and deployed; app runs as a systemd service
5. `2f13ba8` Daily streak and streak freeze
6. `f0ae866` Spots, 30-minute claim timeout and card respawn
7. `b5ad768` XP, ranks, XP booster, leaderboard and collection
8. `8d2c98d` README rewritten as API/ops reference; STATUS.md added
