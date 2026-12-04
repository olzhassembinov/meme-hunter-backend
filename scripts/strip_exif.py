"""One-time cleanup: re-saves every stored hunt photo without metadata (GPS, phone model, capture time).

New uploads are already cleaned (app/photos.py); this handles photos uploaded before that.
Usage, from the backend folder (back up storage/photos first):
    python -m scripts.strip_exif --dry-run   # only count photos that still carry metadata
    python -m scripts.strip_exif             # clean them
"""
import sys
from pathlib import Path

from PIL import Image

from app.photos import PHOTO_DIR, process_photo, replace_in_place


def has_metadata(path: Path) -> bool:
    with Image.open(path) as img:
        return bool(img.getexif()) or any(k in img.info for k in ("exif", "xmp", "icc_profile", "comment"))


def main(dry_run: bool) -> None:
    files = sorted(PHOTO_DIR.glob("*.jpg"))
    dirty, failed = 0, 0
    for path in files:
        try:
            if not has_metadata(path):
                continue
            dirty += 1
            if not dry_run:
                replace_in_place(path, process_photo(path.read_bytes()))
        except (OSError, ValueError) as e:
            failed += 1
            print(f"  skipped {path.name}: {e}")
    action = "carry metadata" if dry_run else "cleaned"
    print(f"{len(files)} photo(s) checked, {dirty} {action}, {failed} could not be read.")


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--dry-run"]):
        sys.exit("Usage: python -m scripts.strip_exif [--dry-run]")
    if not PHOTO_DIR.is_dir():
        sys.exit(f"No {PHOTO_DIR} folder here: run this from the backend folder.")
    main(dry_run=sys.argv[1:] == ["--dry-run"])
