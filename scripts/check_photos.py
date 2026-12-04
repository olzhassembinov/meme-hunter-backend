"""Runs the photo warning checks (faces, number plates, near a restricted zone) on stored hunt photos.

New uploads are checked automatically; use this for photos uploaded before the checks existed,
or with --all after changing the detectors or the radius. Usage, from the backend folder:
    python -m scripts.check_photos            # photos never checked
    python -m scripts.check_photos --all      # re-check every photo that still exists
    python -m scripts.check_photos --explain  # only print detector scores for every photo, save nothing
"""
import asyncio
import sys

from sqlalchemy import null, select, update

from app.database import async_session, engine
from app.models import Submission, SubmissionPhoto
from app.config import settings
from app.photo_flags import (FACE_MODEL, FACE_MODEL_URL, PLATE_MODEL, PLATE_MODEL_URL, flag_unchecked,
                             scan_image, warnings)


def fmt(scores) -> str:
    if scores is None:
        return "  -  "
    return ",".join(f"{s:.2f}" for s in scores[:3]) or "none"


async def explain() -> None:
    """Prints the raw scores so the thresholds can be chosen by looking at real photos. Writes nothing."""
    async with async_session() as db:
        rows = (await db.execute(select(Submission.id, Submission.review_status, SubmissionPhoto.position,
                                        SubmissionPhoto.path)
                                 .join(SubmissionPhoto, SubmissionPhoto.submission_id == Submission.id)
                                 .where(SubmissionPhoto.path.is_not(None))
                                 .order_by(Submission.created_at, SubmissionPhoto.position))).all()
    print(f"Flag when face >= {settings.face_flag_min_score}, plate >= {settings.plate_flag_min_score} "
          "(FACE_FLAG_MIN_SCORE / PLATE_FLAG_MIN_SCORE in .env). Scores below 0.30 are not shown.")
    print(f"{'submission':<10} {'photo':<5} {'status':<9} {'faces':<16} plates")
    for sid, status, position, path in rows:
        s = await asyncio.to_thread(scan_image, path)
        mark = " <" if (s["face_scores"] or s["plate_scores"]) else ""
        print(f"{str(sid)[:8]:<10} {position:<5} {status:<9} {fmt(s['face_scores']):<16} "
              f"{fmt(s['plate_scores'])}{mark}")


async def main(mode: str) -> None:
    for model, url in ((FACE_MODEL, FACE_MODEL_URL), (PLATE_MODEL, PLATE_MODEL_URL)):
        if not model.is_file():
            print(f"Model missing ({model}), that check is skipped. Download it with:\n"
                  f"  mkdir -p {model.parent} && curl -L -o {model} {url}")
    if mode == "--explain":
        await explain()
        await engine.dispose()
        return
    async with async_session() as db:
        if mode == "--all":
            await db.execute(update(Submission).where(Submission.photo_path.is_not(None)).values(flags=null()))
            await db.commit()
        checked = await flag_unchecked(db)
        rows = (await db.execute(select(Submission.id, Submission.review_status, Submission.flags)
                                 .where(Submission.flags.is_not(None)).order_by(Submission.created_at))).all()
    flagged = [(sid, status, warnings(flags)) for sid, status, flags in rows if warnings(flags)]
    for sid, status, lines in flagged:
        print(f"  {str(sid)[:8]}  {status:<9} {'; '.join(lines)}")
    print(f"Checked {checked} photo(s) now; {len(flagged)} of {len(rows)} checked submission(s) have a warning.")
    await engine.dispose()


if __name__ == "__main__":
    args = sys.argv[1:]
    if args not in ([], ["--all"], ["--explain"]):
        sys.exit("Usage: python -m scripts.check_photos [--all | --explain]")
    asyncio.run(main(args[0] if args else ""))
