from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Form, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..database import get_db
from ..models import Card, Meme
from ..memes import image_url
from ..zones import not_allowed
from ..spawning import CLAIM_TIMEOUT

router = APIRouter(prefix="/cards", tags=["cards"])


@router.get("/nearby")
async def nearby_cards(lat: float, lng: float, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Card, Meme).join(Meme, Meme.id == Card.meme_id, isouter=True)
        .where(Card.status == "active", ~not_allowed(Card.location))  # never in a safety zone or outside the play area
    )
    # Approximate position only (3 decimals ~ 100 m): the exact place is revealed by /claim.
    return [
        {"id": c.id, "rarity": c.rarity,
         "approx_lat": round(c.lat, 3), "approx_lng": round(c.lng, 3),
         "meme_id": c.meme_id, "meme_image_url": image_url(m), "meme_image_url_png": image_url(m, "png")}
        for c, m in result.all()
    ]


@router.post("/{card_id}/claim")
async def claim_card(card_id: str, player_id: str = Form(...), db: AsyncSession = Depends(get_db)):
    card = await db.get(Card, card_id)
    if card is None or card.status != "active":
        raise HTTPException(status_code=400, detail="Card not available to claim")
    if (await db.execute(select(not_allowed(Card.location)).where(Card.id == card.id))).scalar():
        raise HTTPException(status_code=400, detail="Card not available to claim")

    card.status = "claimed"
    card.claimed_by_player_id = player_id
    card.claimed_at = datetime.now(timezone.utc).replace(tzinfo=None)  # Store as naive UTC datetime
    await db.commit()

    expires_at = card.claimed_at + CLAIM_TIMEOUT  # after this the card is released for everyone
    meme = await db.get(Meme, card.meme_id) if card.meme_id else None
    return {"card_id": card.id, "lat": card.lat, "lng": card.lng, "rarity": card.rarity,
            "expires_at": expires_at.isoformat() + "Z",
            "meme_id": card.meme_id, "meme_image_url": image_url(meme),
            "meme_image_url_png": image_url(meme, "png")}

'''nearby_cards is unchanged from before: lat/lng are accepted but not used to filter yet — every active card comes back, proving the response shape before real distance filtering exists. 
claim_card is the new piece this revision calls for: this is the exact moment the backend hands over a card's real lat/lng to the client — not before, and this response is where that data exists. 
Claiming also locks the card (status="claimed", tagged with who and when) so a second player can't claim the same card, and — as phase 5 enforces — only the claiming player can submit against it.'''