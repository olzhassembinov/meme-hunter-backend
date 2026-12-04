# Status — Backend

Last updated: 2026-12-04
Deployed: **yes**, production `https://api.zyangame.online` runs `dev` at `0471fc6` (deployed 2026-12-04) as the systemd service `memehunter`

## Implemented and working

- Player registration and profile: `POST /players`, `GET /players/{id}` (coins, XP, rank, XP booster, daily streak)
- Progression: XP for every catch (coins × 5), ranks derived from XP, XP booster bought with coins (×2 / ×5 for 24 h)
- `GET /leaderboard` (top by XP plus the player's own position) and `GET /players/{id}/collection`
- Daily streak counted on photo submissions (Almaty days); streak freeze bought with coins (40 coins, max 2 held)
- Card hunting: `GET /cards/nearby` (approximate positions), `POST /cards/{id}/claim` (reveals the exact position, reserves the card for 30 minutes, `expires_at` in the response)
- Spots and respawn: a caught card comes back at its spot after 1 hour, rarity weighted towards spots with few photos; background job every minute; admin `POST/GET /admin/spots`
- Photo submission: `POST /submissions` with 1–3 photos; coins credited instantly; the response always returns `status: "sent"`
- Zones (PostGIS): `play_area` (cards only inside it, currently the KBTU campus) and `restricted`/`dangerous` (no cards inside); enforced in nearby, claim and admin card creation
- Admin API (admin login on the staff site or `X-Admin-Key`): create/list/deactivate zones, create cards, spots
- Staff web pages (`/staff`): login (admin and volunteer roles), review queue, review screen with photo, map, distance and 6-group accessibility form, accept/reject with reason
- Photo warning flags for staff (deployed 2026-12-04, v2: YOLOv9-tiny plate detector, thresholds in `.env`); faces, number plates, near a restricted zone; yellow box on the review page, ⚠ chip in the queue (migration 0011)
- Up to 3 photos per submission (deployed 2026-12-04): `photos` field (old `photo` still accepted), table `submission_photos` (migration 0013), gallery on the review page, flags per photo; nginx accepts 30 MB per request
- Year of birth and recorded consent (deployed 2026-12-04): `GET /privacy-notice`, consent version/time stored, `PATCH /players/{id}`, `POST /players/{id}/consent`; `REQUIRE_CONSENT_ON_REGISTER=false` on the server until the game sends consent
- Photo data protection (deployed 2026-12-04): photos re-saved without metadata on upload; automatic deletion 14 d after rejection, 30 d after sending to doskaz, 90 d after acceptance (migration 0010); player-facing text `docs/privacy-notice.md`
- Staff pages meet WCAG 2.2 AA (deployed 2026-12-04): axe-core 0 violations, Game map usable by keyboard
- Staff site security (deployed 2026-12-04): login rate limit (5 failures / 15 min), CSRF tokens, security headers with CSP, `staff_actions` audit log with the real client IP, `/docs` off on the server, staff passwords at least 12 characters
- Staff "Game" section for admins (deployed 2026-12-04): map of zones, spots and cards with drawing/placing/turning off; `GET /admin/cards`, `POST /admin/cards/{id}/deactivate`
- Meme library (deployed 2026-12-04): admin page "Game → Memes", cards get a meme of their rarity, public `GET /memes` and `GET /memes/{id}/image`, `meme_id`/`meme_image_url` in nearby, claim and collection
- Volunteer accounts: see Submissions only (no Game section) and may send accepted submissions to doskaz (checked on the server 2026-12-04)
- Doskaz handoff: automatic sending switched off; volunteers and admins send selected accepted submissions with a button
- Database migrations with Alembic (revisions 0001–0013 on the server)
- HTTPS through nginx; the app listens on 127.0.0.1 only
- Server hardened (2026-12-03): firewall (22/80/443 only), Postgres bound to localhost, SSH key-only + fail2ban, plain-HTTP nginx catch-all removed, system updates, nightly database backups (14 days)
- The app runs as a systemd service and the database container restarts automatically; both come back after a server reboot (checked 2026-11-26)
- Beta data on the server: KBTU campus play area and 3 spots (ramp, wheelchair parking sign, tactile tiles) with 7 card slots each

## In progress

- Branch `feature/meme-png` (tested locally): meme pictures also as PNG (`?format=png`, fields `image_url_png` /
  `meme_image_url_png`) because Unity cannot decode WebP
- Next: the two algorithms below (designed for the thesis, implementation later)

## Planned, not implemented yet

1. **Spot priority formula.** Decides where cards appear and how rare they are. Each candidate place gets a priority
   score from how little is known about its accessibility: few or no doskaz.kz records nearby (doskaz used only as
   starting data, so the game does not depend on it), few photos already collected in the game, and the kind of place
   from an independent map / POI source (entrances, crossings, parking, public buildings). Higher priority means more
   cards and rarer cards there. Today only the light rule exists: spots with fewer photos get rarer cards on respawn
   (`app/spawning.py`).
2. **Hunting areas.** Cards are placed near the areas a player usually visits, because people rarely go to unfamiliar
   places. Open design question: rebuild a per-player priority table often, or use a visit-count threshold per period.
   Needs location history per player, so it must be reflected in the privacy notice before it is built.

## Known gaps / not implemented yet

- `level` is legacy and always 1; use `rank`
- Rank names are placeholders (`rank_1` … `rank_5`)
- Cards created before the meme library have no meme until an admin presses "Give memes to cards without one"
- **No player authentication**: anyone who knows a `player_id` can act as that player
- Only the light priority rule exists (photo count per spot); the full priority formula and hunting areas are planned (see above)
- **`/cards/nearby` has no radius**: it returns every active card in the play area
- Coins can only be spent on the XP booster and streak freezes (no shop)
- No stats page; no automatic doskaz review-status feedback
- Doskaz token is copied by hand and expires
- **Data is stored in France (Kamatera EU-FR)**: Kazakhstan's personal data law requires storage inside Kazakhstan; acceptable for the diploma beta, a Kazakhstan host is needed for a real launch
- No age rule for minors: only the year of birth is stored; age limits are left to the app store ratings
- No way for a player to delete their own account (needs player authentication first); deletion requests are handled by hand
- Staff CSS/JS have no cache-busting: after a deploy, browsers may show the old style until a hard reload
- iOS: backend-side nothing blocks it (HTTPS meets App Transport Security)

## Recent changes

1. `0471fc6` Up to 3 photos per submission, deployed
2. `509c966` Year of birth and recorded consent to the privacy notice, deployed
3. `b540915` Neural number-plate detector, tunable flag thresholds, deployed
4. `c4535b9` Photo warning flags for staff (faces, plates, restricted zones), deployed
5. `ec4cbec` Accessibility fixes (WCAG 2.2 AA) for the staff pages, deployed
6. `da512d4` Photo metadata stripping, photo retention, privacy notice, deployed
7. `4c5cab5` Staff security, Game section and meme library merged into `dev` and deployed (2026-12-04)
8. `e6a547b` Progression, spawning and streak merged into `dev` and deployed; app runs as a systemd service
9. `2f13ba8` Daily streak and streak freeze
10. `f0ae866` Spots, 30-minute claim timeout and card respawn
10. `b5ad768` XP, ranks, XP booster, leaderboard and collection
10. `8d2c98d` README rewritten as API/ops reference; STATUS.md added
