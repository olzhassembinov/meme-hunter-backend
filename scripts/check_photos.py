"""Runs the photo warning checks (faces, number plates, near a restricted zone) on stored hunt photos.

New uploads are checked automatically; use this for photos uploaded before the checks existed,
or with --all after changing the detectors or the radius. Usage, from the backend folder:
    python -m scripts.check_photos          # photos never checked
    python -m scripts.check_photos --all    # re-check every photo that still exists
"""
import asyncio
import sys

from sqlalchemy import null, select, update

from app.database import async_session, engine
from app.models import Submission
from app.photo_flags import FACE_MODEL, FACE_MODEL_URL, flag_unchecked, warnings


async def main(recheck_all: bool) -> None:
    if not FACE_MODEL.is_file():
        print(f"Face model missing ({FACE_MODEL}): faces will not be checked. Download it with:\n"
              f"  mkdir -p {FACE_MODEL.parent} && curl -L -o {FACE_MODEL} {FACE_MODEL_URL}")
    async with async_session() as db:
        if recheck_all:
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
    if sys.argv[1:] not in ([], ["--all"]):
        sys.exit("Usage: python -m scripts.check_photos [--all]")
    asyncio.run(main(recheck_all=sys.argv[1:] == ["--all"]))
