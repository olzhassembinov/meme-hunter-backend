"""Meme library helpers: image processing, picking a meme for a new card, public image URLs."""
import io
import uuid
from pathlib import Path

from PIL import Image
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .images import load_upright
from .models import Card, Meme

MEME_DIR = Path("storage/memes")
MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB per uploaded file
MAX_SIDE = 1024                     # longest side after resizing, in pixels


def process_image(data: bytes) -> bytes:
    """Checks that the upload really is a PNG/JPEG/WebP picture, turns it upright, shrinks it to MAX_SIDE,
    drops all metadata (EXIF, GPS, camera...) and returns it as WebP. Raises ValueError with a readable message."""
    img = load_upright(data, MAX_UPLOAD_BYTES)
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, format="WEBP", quality=85, method=4)  # nothing but pixels is written: metadata is gone
    return out.getvalue()


def save_image(webp: bytes) -> str:
    """Stores the processed picture under a new random name (so a replaced picture also gets a new URL),
    plus a PNG copy for clients that cannot decode WebP (Unity)."""
    MEME_DIR.mkdir(parents=True, exist_ok=True)
    path = MEME_DIR / f"{uuid.uuid4().hex}.webp"
    path.write_bytes(webp)
    ensure_png(str(path))
    return str(path)


def png_path(webp_path: str) -> Path:
    return Path(webp_path).with_suffix(".png")


def ensure_png(webp_path: str) -> Path:
    """The PNG copy of a stored meme picture, made once on first use (memes uploaded before PNG existed)."""
    target = png_path(webp_path)
    if not target.is_file():
        with Image.open(webp_path) as img:
            img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
            tmp = target.with_suffix(".tmp")
            img.save(tmp, format="PNG", optimize=True)
            tmp.replace(target)
    return target


def image_url(meme: Meme | None, fmt: str | None = None) -> str | None:
    """Public URL of a meme picture; the version number changes whenever the meme is edited.
    fmt="png" gives the PNG copy (the default is WebP)."""
    if meme is None:
        return None
    url = f"/memes/{meme.id}/image?v={int(meme.updated_at.timestamp())}"
    return url + "&format=png" if fmt == "png" else url


async def pick_meme_id(db: AsyncSession, rarity: str) -> uuid.UUID | None:
    """A random active meme of this rarity, or None if the library has none."""
    return (await db.execute(
        select(Meme.id).where(Meme.is_active.is_(True), Meme.rarity == rarity).order_by(func.random()).limit(1)
    )).scalar_one_or_none()


async def assign_missing(db: AsyncSession) -> int:
    """Gives a meme to every active or claimed card that has none (when a meme of its rarity exists)."""
    cards = (await db.execute(
        select(Card).where(Card.meme_id.is_(None), Card.status.in_(("active", "claimed")))
    )).scalars().all()
    done = 0
    for card in cards:
        meme_id = await pick_meme_id(db, card.rarity)
        if meme_id:
            card.meme_id = meme_id
            done += 1
    return done
