"""Players' hunt photos: cleaned on upload, deleted after a while (see app/retention.py)."""
import io
import os
import uuid
from pathlib import Path

from .images import load_upright

PHOTO_DIR = Path("storage/photos")
MAX_PHOTOS = 3                      # photos per submission (hunt)
MAX_PHOTO_BYTES = 10 * 1024 * 1024  # same limit as nginx (client_max_body_size 10m)
MAX_PHOTO_SIDE = 4096               # keeps full phone quality for doskaz, only caps huge panoramas
JPEG_QUALITY = 90


def process_photo(data: bytes) -> bytes:
    """Checks the upload is a picture, turns it upright and re-saves it as JPEG with no metadata at all:
    no GPS position, no phone model, no capture time. Raises ValueError with a readable message."""
    img = load_upright(data, MAX_PHOTO_BYTES).convert("RGB")  # JPEG has no transparency
    img.thumbnail((MAX_PHOTO_SIDE, MAX_PHOTO_SIDE))
    out = io.BytesIO()
    img.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return out.getvalue()


def save_photo(jpeg: bytes) -> str:
    """Stores a processed photo under a random name and returns its path."""
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    path = PHOTO_DIR / f"{uuid.uuid4()}.jpg"
    path.write_bytes(jpeg)
    return str(path)


def replace_in_place(path: Path, jpeg: bytes) -> None:
    """Overwrites a stored photo safely: write a temporary file next to it, then swap it in one step."""
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(jpeg)
    os.replace(tmp, path)


def delete_photo_file(photo_path: str) -> bool:
    """Deletes a stored photo. Only files inside storage/photos are touched. True if a file was removed."""
    path = Path(photo_path).resolve()
    if PHOTO_DIR.resolve() not in path.parents or not path.is_file():
        return False
    path.unlink()
    return True


def photo_paths(sub) -> list[str]:
    """Stored photo files of a submission, in order (deleted ones are skipped). Needs sub.photos loaded,
    which the Submission model does automatically (lazy="selectin")."""
    return [p.path for p in sub.photos if p.path]
