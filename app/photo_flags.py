"""Yellow warning flags for staff: does a hunt photo probably show something it should not?

Three checks, run in the background after an upload (and hourly for anything missed):
  faces            - YuNet face detector (OpenCV). Only counts faces; nothing identifies a person and no face data
                     is stored, so this is detection, not biometric identification.
  plates           - YOLOv9-tiny number-plate detector (open-image-models, MIT), trained on plates of many
                     countries; finds plates at an angle and does not confuse them with shop signs.
  near_restricted  - the photo was taken within RESTRICTED_FLAG_RADIUS_M of an active "restricted" zone.

A flag never rejects anything by itself: it is a hint for the volunteer, who decides.
The result is stored in submissions.flags, e.g.
  {"version": 3, "faces": 1, "plates": 0, "near_restricted": {"zone": "Military unit", "meters": 120},
   "photos": [{"position": 1, "faces": 0, "plates": 0}, {"position": 2, "faces": 1, "plates": 0}]}
"faces"/"plates" at the top are totals over all photos of the hunt; "photos" has the count per photo.
They are null when that check could not run (model file missing or photo already deleted).
Both model files live in storage/models/ (not in git); README "Photo privacy and retention" has the download commands.
"""
import asyncio
import logging
import threading
from pathlib import Path

from sqlalchemy import cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from geoalchemy2 import Geography

from .config import settings
from .database import async_session
from .models import Submission, Zone
from .zones import point

log = logging.getLogger("photo_flags")

FLAGS_VERSION = 3
MODEL_DIR = Path("storage/models")
FACE_MODEL = MODEL_DIR / "face_detection_yunet_2023mar.onnx"
FACE_MODEL_URL = ("https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/"
                  "face_detection_yunet/face_detection_yunet_2023mar.onnx")
PLATE_MODEL = MODEL_DIR / "yolo-v9-t-640-license-plates-end2end.onnx"
PLATE_MODEL_URL = ("https://github.com/ankandrew/open-image-models/releases/download/assets/"
                   "yolo-v9-t-640-license-plates-end2end.onnx")
# Flag thresholds come from .env (FACE_FLAG_MIN_SCORE, PLATE_FLAG_MIN_SCORE), so they can be tuned without a deploy.
# 0.8 for faces missed a face seen through glass with glare, hence the lower default of 0.6.
SCAN_SCORE = 0.3       # lowest score collected at all, so `check_photos --explain` can show near misses
WORK_SIDE = 1280       # photos are scaled down to this longest side before checking (speed on a 1-core server)

_plate_detector = None
_plate_lock = threading.Lock()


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


def _face_scores(img) -> list[float] | None:
    import cv2
    if not FACE_MODEL.is_file():
        return None
    h, w = img.shape[:2]
    detector = cv2.FaceDetectorYN.create(str(FACE_MODEL), "", (w, h), score_threshold=SCAN_SCORE)
    _, faces = detector.detect(img)
    return [] if faces is None else sorted((float(f[-1]) for f in faces), reverse=True)


def _get_plate_detector():
    """Loaded once and reused; one thread for inference so the small server stays responsive."""
    global _plate_detector
    if _plate_detector is None:
        import onnxruntime as ort
        from open_image_models import create_detector
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 1
        opts.inter_op_num_threads = 1
        _plate_detector = create_detector(str(PLATE_MODEL), backend="yolo_v9", class_labels=["License Plate"],
                                          conf_thresh=SCAN_SCORE, providers=["CPUExecutionProvider"],
                                          sess_options=opts)
    return _plate_detector


def _iou(a, b) -> float:
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x2 - x1) * max(0, y2 - y1)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union else 0.0


def _plate_scores(img) -> list[float] | None:
    """Plates in parking photos are small, and the model sees the picture at 640 px. So it looks at the whole
    photo and at four overlapping quarters (each seen at double detail), then merges boxes found twice."""
    if not PLATE_MODEL.is_file():
        return None
    h, w = img.shape[:2]
    tw, th = int(w * 0.6), int(h * 0.6)
    views = [(0, 0, img)] + [(x, y, img[y:y + th, x:x + tw]) for x in (0, w - tw) for y in (0, h - th)]
    boxes = []  # (score, x1, y1, x2, y2) in full-image pixels
    with _plate_lock:  # one shared ONNX session
        detector = _get_plate_detector()
        for ox, oy, view in views:
            for d in detector.predict(view):
                b = d.bounding_box
                boxes.append((float(d.confidence), b.x1 + ox, b.y1 + oy, b.x2 + ox, b.y2 + oy))
    kept = []
    for box in sorted(boxes, reverse=True):
        if all(_iou(box[1:], k[1:]) < 0.3 for k in kept):
            kept.append(box)
    return [k[0] for k in kept]


def scan_image(path: str) -> dict:
    """Raw detector scores for one stored photo (CPU work, call it in a thread)."""
    try:
        img = _load_scaled(path) if path and Path(path).is_file() else None
        if img is None:
            return {"face_scores": None, "plate_scores": None}
        return {"face_scores": _face_scores(img), "plate_scores": _plate_scores(img)}
    except Exception:  # a broken file or model must not stop the other submissions from being checked
        log.exception("photo check failed for %s", path)
        return {"face_scores": None, "plate_scores": None}


def _count(scores: list[float] | None, minimum: float) -> int | None:
    return None if scores is None else sum(1 for s in scores if s >= minimum)


def check_image(path: str) -> dict:
    scores = scan_image(path)
    return {"faces": _count(scores["face_scores"], settings.face_flag_min_score),
            "plates": _count(scores["plate_scores"], settings.plate_flag_min_score)}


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


def _total(values: list[int | None]) -> int | None:
    known = [v for v in values if v is not None]
    return sum(known) if known else None


async def flag_submission(db: AsyncSession, sub: Submission) -> dict:
    per_photo = []
    for photo in sub.photos:
        if photo.path:
            result = await asyncio.to_thread(check_image, photo.path)
            per_photo.append({"position": photo.position, **result})
    flags = {"version": FLAGS_VERSION,
             "faces": _total([p["faces"] for p in per_photo]),
             "plates": _total([p["plates"] for p in per_photo]),
             "near_restricted": await nearest_restricted(db, sub.lat, sub.lng),
             "photos": per_photo}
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
    photos = flags.get("photos") or []
    if len(photos) > 1:  # say which photo of the hunt has the problem
        for p in photos:
            found = [f"{p['faces']} face(s)" if p.get("faces") else "",
                     f"{p['plates']} possible number plate(s)" if p.get("plates") else ""]
            found = [f for f in found if f]
            if found:
                out.append(f"photo {p['position']}: " + ", ".join(found))
    else:
        if flags.get("faces"):
            out.append(f"{flags['faces']} face(s) detected")
        if flags.get("plates"):
            out.append(f"{flags['plates']} possible number plate(s)")
    near = flags.get("near_restricted")
    if near:
        where = "inside" if near["meters"] == 0 else f"{near['meters']} m from"
        out.append(f"taken {where} restricted zone \"{near['zone']}\"")
    return out
