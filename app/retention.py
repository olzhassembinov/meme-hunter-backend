"""Photo retention: a hunt photo is only kept while we need it, then the file is deleted.

The submission row stays (place, status, reviewer, reward); only the picture goes, and photo_deleted_at
records when. Periods are counted from the staff decision, and can be changed in .env:
  rejected                       -> PHOTO_RETENTION_REJECTED_DAYS (14) after the rejection
  sent to doskaz                 -> PHOTO_RETENTION_SENT_DAYS (30) after sending
  accepted, never sent to doskaz -> PHOTO_RETENTION_ACCEPTED_DAYS (90) after the acceptance
  not reviewed yet               -> kept until someone reviews it
"""
import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .database import async_session
from .models import Submission
from .photos import delete_photo_file
from .photo_flags import flag_unchecked
from .timeutil import utcnow_naive

log = logging.getLogger("retention")
RETENTION_INTERVAL_SECONDS = 60 * 60  # once an hour


def expired_condition(now: datetime):
    """SQL condition: submissions whose photo has passed its retention period."""
    rejected_before = now - timedelta(days=settings.photo_retention_rejected_days)
    sent_before = now - timedelta(days=settings.photo_retention_sent_days)
    accepted_before = now - timedelta(days=settings.photo_retention_accepted_days)
    return and_(
        Submission.photo_path.is_not(None),
        or_(
            and_(Submission.review_status == "rejected", Submission.reviewed_at <= rejected_before),
            and_(Submission.handoff_status == "sent", Submission.handoff_at <= sent_before),
            and_(Submission.review_status == "accepted", Submission.handoff_status != "sent",
                 Submission.reviewed_at <= accepted_before),
        ),
    )


def reason(sub: Submission) -> str:
    if sub.handoff_status == "sent":
        return "sent to doskaz"
    return sub.review_status


async def expired_photos(db: AsyncSession, now: datetime) -> list[Submission]:
    return list((await db.execute(
        select(Submission).where(expired_condition(now)).order_by(Submission.created_at)
    )).scalars())


async def delete_expired_photos(db: AsyncSession, now: datetime | None = None) -> int:
    """Deletes every expired photo file and marks its submission. Returns how many were handled."""
    now = now or utcnow_naive()
    subs = await expired_photos(db, now)
    for sub in subs:
        for photo in sub.photos:  # every photo of the hunt; a file already gone is fine, the row is still cleaned
            if photo.path:
                delete_photo_file(photo.path)
                photo.path = None
        if sub.photo_path:  # older rows written before submission_photos existed
            delete_photo_file(sub.photo_path)
        sub.photo_path = None
        sub.photo_deleted_at = now
    await db.commit()
    return len(subs)


async def retention_loop() -> None:
    while True:
        try:
            if settings.photo_retention_enabled:
                async with async_session() as db:
                    deleted = await delete_expired_photos(db)
                if deleted:
                    log.warning("retention: deleted %d expired photo(s)", deleted)
            if settings.photo_flags_enabled:  # catch-up for photos whose background check was missed
                async with async_session() as db:
                    checked = await flag_unchecked(db, limit=50)
                if checked:
                    log.warning("photo flags: checked %d photo(s)", checked)
        except Exception:  # keep the loop alive; the next run retries
            log.exception("photo retention job failed")
        await asyncio.sleep(RETENTION_INTERVAL_SECONDS)
