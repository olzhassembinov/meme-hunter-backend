"""Shows or deletes hunt photos that passed their retention period (rules in app/retention.py).

Usage, from the backend folder:
    python -m scripts.photo_retention --dry-run   # only list what would be deleted
    python -m scripts.photo_retention             # delete them now (the server also does this every hour)
"""
import asyncio
import sys

from app.config import settings
from app.database import async_session, engine
from app.retention import delete_expired_photos, expired_photos, reason
from app.timeutil import to_local, utcnow_naive


async def main(dry_run: bool) -> None:
    print(f"Rules: rejected {settings.photo_retention_rejected_days} d, sent to doskaz "
          f"{settings.photo_retention_sent_days} d, accepted {settings.photo_retention_accepted_days} d.")
    async with async_session() as db:
        now = utcnow_naive()
        subs = await expired_photos(db, now)
        for sub in subs:
            decided = sub.handoff_at if sub.handoff_status == "sent" else sub.reviewed_at
            print(f"  {sub.id}  {reason(sub):<15} decided {to_local(decided):%d %b %Y}")
        print(f"{len(subs)} submission(s) with photos past their retention period.")
        if not dry_run and subs:
            print(f"Deleted the photos of {await delete_expired_photos(db, now)} submission(s).")
    await engine.dispose()


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--dry-run"]):
        sys.exit("Usage: python -m scripts.photo_retention [--dry-run]")
    asyncio.run(main(dry_run=sys.argv[1:] == ["--dry-run"]))
