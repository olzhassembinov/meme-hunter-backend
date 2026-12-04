from fastapi import APIRouter, BackgroundTasks, UploadFile, File, Form, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from ..database import get_db
from ..models import Submission, SubmissionPhoto, PendingBonus, Card, Player
from ..handoff import send_to_doskaz
from ..timeutil import local_today, utcnow_naive
from ..config import settings
from ..progression import active_multiplier, card_xp
from ..spawning import RESPAWN_DELAY
from ..streak import apply_submission
from ..photos import MAX_PHOTOS, process_photo, save_photo
from ..photo_flags import flag_submission_by_id

router = APIRouter(prefix="/submissions", tags=["submissions"])


@router.post("")
async def create_submission(
    background_tasks: BackgroundTasks,
    player_id: str = Form(...),
    card_id: str = Form(...),
    lat: float = Form(...),
    lng: float = Form(...),
    photos: list[UploadFile] | None = File(None),  # 1-3 photos of the same object
    photo: UploadFile | None = File(None),          # older game builds send a single "photo"
    db: AsyncSession = Depends(get_db),
):
    card = await db.get(Card, card_id)
    if card is None or card.status != "claimed" or str(card.claimed_by_player_id) != player_id:
        raise HTTPException(status_code=400, detail="Card must be claimed by this player first")

    uploads = (photos or []) + ([photo] if photo else [])
    if not 1 <= len(uploads) <= MAX_PHOTOS:
        raise HTTPException(status_code=400, detail=f"Send between 1 and {MAX_PHOTOS} photos")
    # Re-save every photo as a clean JPEG: no GPS, phone model or capture time leaves the player's phone with it.
    # All are checked before anything is stored, so one bad file rejects the whole submission.
    jpegs = []
    for number, upload in enumerate(uploads, start=1):
        try:
            jpegs.append(process_photo(await upload.read()))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=f"Photo {number} rejected: {e}")
    filepaths = [save_photo(jpeg) for jpeg in jpegs]

    submission = Submission(
        player_id=player_id, card_id=card_id, lat=lat, lng=lng, photo_path=filepaths[0],
        created_at=utcnow_naive(),
        photos=[SubmissionPhoto(position=i, path=p) for i, p in enumerate(filepaths, start=1)],
    )
    card.status = "submitted"
    if card.spot_id:  # cards around a spot come back after a while (see app/spawning.py)
        card.respawn_at = utcnow_naive() + RESPAWN_DELAY
    db.add(submission)
    await db.commit()
    await db.refresh(submission)

    player = await db.get(Player, player_id)
    player.currency_balance += card.base_reward
    # XP is credited at the same moment as the coins; an active booster multiplies it.
    xp_gained = card_xp(card) * active_multiplier(player, utcnow_naive())
    player.xp += xp_gained
    submission.xp_awarded = xp_gained
    apply_submission(player, local_today())  # daily streak counts photo submissions
    await db.commit()

    # --- Phase 6: hand off to doskaz (only when the switch is on) ---
    if settings.doskaz_handoff_enabled:
        submission.handoff_status, _ = await send_to_doskaz(
            photo_paths=filepaths,
            name=f"TEST Meme Hunter {submission.id}",
            description="Test submission from the Meme Hunter game backend",
            address="Алматы",
            point=[lat, lng],
            category_id=28,
        )
        if submission.handoff_status == "sent":
            submission.handoff_at = utcnow_naive()
    else:
        submission.handoff_status = "held"  # kept for review, sent to doskaz later
    await db.commit()

    # Warning flags for staff (faces, number plates, near a restricted zone) are computed after the response.
    background_tasks.add_task(flag_submission_by_id, submission.id)

    # Player-facing result: the game accepted the photo. Doskaz delivery is internal.
    return {"submission_id": submission.id, "status": "sent", "reward": card.base_reward, "xp": xp_gained,
            "streak": player.current_streak}