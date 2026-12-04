import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..memes import MAX_UPLOAD_BYTES, assign_missing, image_url, process_image, save_image
from ..models import Card, Meme, Staff
from ..security import csrf_protect, log_action
from ..spawning import COINS
from ..timeutil import utcnow_naive
from .auth import require_role
from .routes import templates

router = APIRouter(prefix="/staff/game/memes", tags=["staff pages"], include_in_schema=False)
RARITIES = list(COINS)


def back(msg: str, rarity: str = "", bad: bool = False) -> RedirectResponse:
    q = f"?msg={quote(msg)}" + ("&bad=1" if bad else "") + (f"&rarity={quote(rarity)}" if rarity else "")
    return RedirectResponse("/staff/game/memes" + q, status_code=303)


async def read_upload(upload: UploadFile | None) -> bytes | None:
    """The uploaded picture, already checked and converted to WebP; None when no file was chosen."""
    if upload is None or not upload.filename:
        return None
    data = await upload.read(MAX_UPLOAD_BYTES + 1)
    return process_image(data)  # raises ValueError with a readable message


@router.get("")
async def memes_page(request: Request, rarity: str = "", msg: str = "", bad: int = 0,
                     staff: Staff = Depends(require_role("admin")), db: AsyncSession = Depends(get_db)):
    query = select(Meme).order_by(Meme.is_active.desc(), Meme.rarity, Meme.name)
    if rarity in RARITIES:
        query = query.where(Meme.rarity == rarity)
    memes = (await db.execute(query)).scalars().all()
    used = dict((await db.execute(
        select(Card.meme_id, func.count()).where(Card.meme_id.is_not(None)).group_by(Card.meme_id)
    )).all())
    counts = dict((await db.execute(
        select(Meme.rarity, func.count()).where(Meme.is_active.is_(True)).group_by(Meme.rarity)
    )).all())
    missing = (await db.execute(
        select(func.count()).select_from(Card).where(Card.meme_id.is_(None), Card.status.in_(("active", "claimed")))
    )).scalar()
    return templates.TemplateResponse(request, "staff/game_memes.html", {
        "staff": staff, "section": "game", "tab": "memes", "memes": memes, "rarities": RARITIES, "coins": COINS,
        "rarity": rarity, "used": used, "counts": counts, "missing": missing, "image_url": image_url,
        "msg": msg, "bad": bool(bad),
    })


@router.post("", dependencies=[Depends(csrf_protect)])
async def create_meme(request: Request, name: str = Form(...), rarity: str = Form(...), source: str = Form(""),
                      image: UploadFile = File(...),
                      staff: Staff = Depends(require_role("admin")), db: AsyncSession = Depends(get_db)):
    name, source = name.strip(), source.strip()
    if not name or rarity not in RARITIES:
        return back("Give the meme a name and a rarity.", bad=True)
    try:
        webp = await read_upload(image)
    except ValueError as e:
        return back(str(e), bad=True)
    if webp is None:
        return back("Choose a picture file.", bad=True)
    meme = Meme(id=uuid.uuid4(), name=name[:80], rarity=rarity, source=source[:300] or None,
                image_path=save_image(webp), is_active=True, created_at=utcnow_naive(), updated_at=utcnow_naive())
    db.add(meme)
    log_action(db, request, "meme_create", staff=staff, details={"meme_id": str(meme.id), "name": meme.name, "rarity": rarity})
    await db.commit()
    return back(f'Meme "{meme.name}" added.', rarity)


@router.post("/assign-missing", dependencies=[Depends(csrf_protect)])
async def assign_missing_memes(request: Request, staff: Staff = Depends(require_role("admin")),
                               db: AsyncSession = Depends(get_db)):
    done = await assign_missing(db)
    log_action(db, request, "meme_assign_missing", staff=staff, details={"cards": done})
    await db.commit()
    return back(f"{done} card(s) got a meme." if done else "No card could get a meme (no active memes of their rarity).",
                bad=not done)


@router.post("/{meme_id}", dependencies=[Depends(csrf_protect)])
async def update_meme(request: Request, meme_id: uuid.UUID, name: str = Form(...), rarity: str = Form(...),
                      source: str = Form(""), image: UploadFile | None = File(None),
                      staff: Staff = Depends(require_role("admin")), db: AsyncSession = Depends(get_db)):
    meme = await db.get(Meme, meme_id)
    if meme is None:
        return back("Meme not found.", bad=True)
    name, source = name.strip(), source.strip()
    if not name or rarity not in RARITIES:
        return back("Give the meme a name and a rarity.", bad=True)
    try:
        webp = await read_upload(image)
    except ValueError as e:
        return back(f'"{meme.name}": {e}', bad=True)
    changes = {k: v for k, v in {"name": name[:80], "rarity": rarity, "source": source[:300] or None}.items()
               if getattr(meme, k) != v}
    for k, v in changes.items():
        setattr(meme, k, v)
    if webp is not None:
        meme.image_path = save_image(webp)  # the old file stays on disk; the new name gives a new URL
        changes["image"] = "replaced"
    if not changes:
        return back("Nothing changed.", meme.rarity)
    meme.updated_at = utcnow_naive()
    log_action(db, request, "meme_update", staff=staff, details={"meme_id": str(meme.id), **{k: str(v) for k, v in changes.items()}})
    await db.commit()
    return back(f'Meme "{meme.name}" saved.', meme.rarity)


@router.post("/{meme_id}/toggle", dependencies=[Depends(csrf_protect)])
async def toggle_meme(request: Request, meme_id: uuid.UUID, staff: Staff = Depends(require_role("admin")),
                      db: AsyncSession = Depends(get_db)):
    meme = await db.get(Meme, meme_id)
    if meme is None:
        return back("Meme not found.", bad=True)
    meme.is_active = not meme.is_active
    meme.updated_at = utcnow_naive()
    log_action(db, request, "meme_enable" if meme.is_active else "meme_disable", staff=staff,
               details={"meme_id": str(meme.id), "name": meme.name})
    await db.commit()
    return back(f'Meme "{meme.name}" turned {"on" if meme.is_active else "off"}.', meme.rarity)

'''Admin pages for the meme library (/staff/game/memes): plain HTML forms with CSRF tokens, results shown as a message
after a redirect. Uploads are checked and converted by app/memes.py before anything is stored.'''
