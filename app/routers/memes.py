import asyncio
import uuid
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..memes import ensure_png, image_url
from ..models import Meme

router = APIRouter(prefix="/memes", tags=["memes"])


@router.get("")
async def list_memes(db: AsyncSession = Depends(get_db)):
    """The active meme library for the game client. library_version changes whenever any meme is added or edited,
    so the client can keep its downloaded pictures until it changes."""
    memes = (await db.execute(
        select(Meme).where(Meme.is_active.is_(True)).order_by(Meme.rarity, Meme.name)
    )).scalars().all()
    latest = (await db.execute(select(func.max(Meme.updated_at)))).scalar()
    return {
        "library_version": latest.isoformat() + "Z" if latest else None,
        "memes": [{"id": m.id, "name": m.name, "rarity": m.rarity, "image_url": image_url(m),
                   "image_url_png": image_url(m, "png")} for m in memes],
    }


@router.get("/{meme_id}/image")
async def meme_image(meme_id: uuid.UUID, format: Literal["webp", "png"] = "webp",
                     db: AsyncSession = Depends(get_db)):
    """Public picture of any meme (also turned-off ones, which stay in player collections), WebP by default or
    PNG with ?format=png (Unity cannot decode WebP). The URL carries a version (?v=...), so the picture can be
    cached for a year."""
    meme = await db.get(Meme, meme_id)
    if meme is None or not Path(meme.image_path).is_file():
        raise HTTPException(status_code=404, detail="Meme not found")
    cache = {"Cache-Control": "public, max-age=31536000, immutable"}
    if format == "png":
        return FileResponse(await asyncio.to_thread(ensure_png, meme.image_path), media_type="image/png",
                            headers=cache)
    return FileResponse(meme.image_path, media_type="image/webp", headers=cache)
