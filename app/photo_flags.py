"""Yellow warning flags for staff: does a hunt photo probably show something it should not?

Three checks, run in the background after an upload (and hourly for anything missed):
  faces            - YuNet face detector (OpenCV). Only counts faces; nothing identifies a person and no face data
                     is stored, so this is detection, not biometric identification.
  plates           - OpenCV's Haar cascade for (Russian-format) number plates; KZ plates have the same shape.
  near_restricted  - the photo was taken within RESTRICTED_FLAG_RADIUS_M of an active "restricted" zone.

A flag never rejects anything by itself: it is a hint for the volunteer, who decides.
The result is stored in submissions.flags, e.g.
  {"version": 1, "faces": 1, "plates": 0, "near_restricted": {"zone": "Military unit", "meters": 120}}
"faces"/"plates" are null when that check could not run (model file missing or photo already deleted).
"""
import asyncio
import logging
from pathlib import Path

from sqlalchemy import cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from geoalchemy2 import Geography

from .config import settings
from .database import async_session
from .models import Submission, Zone
from .zones import point

log = logging.getLogger("photo_flags")

FLAGS_VERSION = 1
FACE_MODEL = Path("storage/models/face_detection_yunet_2023mar.onnx")
FACE_MODEL_URL = ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
                  "face_detection_yunet/face_detection_yunet_2023mar.onnx")
FACE_MIN_SCORE = 0.8   # YuNet confidence; lower finds more faces but also more false ones
PLATE_MIN_NEIGHBORS = 8  # higher = fewer false plates (tactile tiles and brick patterns can look plate-like)
WORK_SIDE = 1280       # photos are scaled down to this longest side before checking (speed on a 1-core server)


def _load_scaled(path: str):
    import cv2
    img = cv2.imread(path)
    if img is None:
        return None
    h, w = img.shape[:2]
    scale = WORK_SIDE / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    return img


def _count_faces(img) -> int | None:
    import cv2
    if not FACE_MODEL.is_file():
        return None
    h, w = img.shape[:2]
    detector = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (w, h), score_threshold=FACE_MIN_SCORE)
    _, faces = detector.detect(img)
    return 0 if faces is None else len(faces)


def _count_plates(img) -> int:
    import cv2
    cascade = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_russian_plate_number.xml")
    gray = cv2.equalizeHist(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY))
    found = cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=PLATE_MIN_NEIGHBORS, minSize=(48, 14))
    # a number plate is a wide rectangle: drop square-ish hits
    return sum(1 for (_, _, w, h) in found if 2.0 <= w / h <= 6.5)


def check_image(path: str) -> dict:
    """Runs the picture checks on one stored photo (CPU work, call it in a thread)."""
    try:
        img = _load_scaled(path) if path and Path(path).is_file() else None
        if img is None:
            return {"faces": None, "plates": None}
        return {"faces": _count_faces(img), "plates": _count_plates(img)}
    except Exception:  # a broken file or model must not stop the other submissions from being checked
        log.exception("photo check failed for %s", path)
        return {"faces": None, "plates": None}


async def nearest_restricted(db: AsyncSession, lat: float, lng: float) -> dict | None:
    """The closest active restricted zone within the radius, or None."""
    here = cast(point(lat, lng), Geography)
    dist = func.ST_Distance(cast(Zone.area, Geography), here)
    row = (await db.execute(
        select(Zone.name, dist.label("meters"))
        .where(Zone.is_active.is_(True), Zone.kind == "restricted",
               func.ST_DWithin(cast(Zone.area, Geography), here, settings.restricted_flag_radius_m))
        .order_by(dist).limit(1)
    )).first()
    return {"zone": row.name, "meters": round(row.meters)} if row else None


async def flag_submission(db: AsyncSession, sub: Submission) -> dict:
    image = await asyncio.to_thread(check_image, sub.photo_path)
    flags = {"version": FLAGS_VERSION, **image,
             "near_restricted": await nearest_restricted(db, sub.lat, sub.lng)}
    sub.flags = flags
    return flags


async def flag_submission_by_id(submission_id) -> None:
    """Background task after an upload: own database session, never raises."""
    if not settings.photo_flags_enabled:
        return
    try:
        async with async_session() as db:
            sub = await db.get(Submission, submission_id)
            if sub is not None:
                await flag_submission(db, sub)
                await db.commit()
    except Exception:
        log.exception("photo flags failed for submission %s", submission_id)


async def flag_unchecked(db: AsyncSession, limit: int | None = None) -> int:
    """Checks submissions that still have a photo but no flags yet. Returns how many were checked."""
    query = (select(Submission).where(Submission.flags.is_(None), Submission.photo_path.is_not(None))
             .order_by(Submission.created_at))
    if limit:
        query = query.limit(limit)
    subs = list((await db.execute(query)).scalars())
    for sub in subs:
        await flag_submission(db, sub)
        await db.commit()  # one by one: a crash halfway keeps what was done
    return len(subs)


def warnings(flags: dict | None) -> list[str]:
    """Human-readable lines for the staff pages."""
    if not flags:
        return []
    out = []
    if flags.get("faces"):
        out.append(f"{flags['faces']} face(s) detected")
    if flags.get("plates"):
        out.append(f"{flags['plates']} possible number plate(s)")
    near = flags.get("near_restricted")
    if near:
        where = "inside" if near["meters"] == 0 else f"{near['meters']} m from"
        out.append(f"taken {where} restricted zone \"{near['zone']}\"")
    return out
