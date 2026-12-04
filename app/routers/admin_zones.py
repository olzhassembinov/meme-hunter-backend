import json
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..admin_auth import log_admin, require_admin
from ..database import get_db
from ..models import Card, Spot, Zone
from ..spawning import COINS
from ..memes import pick_meme_id
from ..zones import PLAY_AREA, ZONE_KINDS, not_allowed, point, polygons_from_geojson

router = APIRouter(prefix="/admin", tags=["admin: zones & cards"], dependencies=[Depends(require_admin)])


class ZoneCreate(BaseModel):
    name: str = Field(min_length=1)
    kind: str  # "restricted", "dangerous" or "play_area"
    geojson: dict  # FeatureCollection from geojson.io, a Feature, or a Polygon/MultiPolygon geometry


class CardCreate(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rarity: str = "common"
    base_reward: int | None = None  # default: the usual coins for the rarity (spawning.COINS)
    bonus_reward: int = 20

LINK_RADIUS_M = 15  # a new card this close to an active spot becomes that spot's slot


async def deactivate_disallowed_cards(db: AsyncSession) -> int:
    """After zones change: active and claimed cards that are now inside a blocked zone,
    or outside every play area, stop existing for players."""
    result = await db.execute(
        update(Card)
        .where(Card.status.in_(("active", "claimed")), not_allowed(Card.location))
        .values(status="inactive")
        .execution_options(synchronize_session=False)
    )
    return result.rowcount


@router.post("/zones")
async def create_zones(data: ZoneCreate, request: Request, db: AsyncSession = Depends(get_db)):
    if data.kind not in ZONE_KINDS:
        raise HTTPException(status_code=400, detail=f"kind must be one of {ZONE_KINDS}")
    try:
        shapes = polygons_from_geojson(data.geojson)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    created = []
    for i, shape in enumerate(shapes, start=1):
        name = data.name if len(shapes) == 1 else f"{data.name} #{i}"
        # ST_MakeValid repairs self-crossing shapes that hand drawing sometimes produces.
        area = func.ST_MakeValid(func.ST_SetSRID(func.ST_GeomFromGeoJSON(json.dumps(shape)), 4326))
        zone = Zone(id=uuid.uuid4(), name=name, kind=data.kind, area=area, is_active=True)
        db.add(zone)
        await db.flush()
        created.append({"id": zone.id, "name": name, "kind": data.kind})
    removed = await deactivate_disallowed_cards(db)
    log_admin(db, request, "zone_create", {"zones": [{"id": str(z["id"]), "name": z["name"]} for z in created],
                                           "kind": data.kind, "cards_deactivated": removed})
    await db.commit()
    return {"zones": created, "cards_deactivated": removed}


@router.get("/zones")
async def list_zones(include_inactive: bool = False, db: AsyncSession = Depends(get_db)):
    query = select(Zone, func.ST_AsGeoJSON(Zone.area)).order_by(Zone.created_at)
    if not include_inactive:
        query = query.where(Zone.is_active.is_(True))
    rows = (await db.execute(query)).all()
    return [
        {"id": z.id, "name": z.name, "kind": z.kind, "is_active": z.is_active,
         "created_at": z.created_at, "geometry": json.loads(geo)}
        for z, geo in rows
    ]


@router.post("/zones/{zone_id}/deactivate")
async def deactivate_zone(zone_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db)):
    zone = await db.get(Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="Zone not found")
    zone.is_active = False
    log_admin(db, request, "zone_deactivate", {"zone_id": str(zone.id), "name": zone.name, "kind": zone.kind})
    await db.commit()
    # Cards that were deactivated by this zone are not brought back automatically: create new ones if needed.
    return {"id": zone.id, "is_active": False}


@router.post("/cards")
async def create_card(data: CardCreate, request: Request, db: AsyncSession = Depends(get_db)):
    if data.rarity not in COINS:
        raise HTTPException(status_code=400, detail=f"rarity must be one of {tuple(COINS)}")
    blocked = (await db.execute(
        select(Zone.name, Zone.kind)
        .where(Zone.is_active.is_(True), Zone.kind != PLAY_AREA,
               func.ST_Intersects(Zone.area, point(data.lat, data.lng)))
        .limit(1)
    )).first()
    if blocked:
        raise HTTPException(status_code=409, detail=f"Point is inside {blocked.kind} zone '{blocked.name}'")
    if (await db.execute(select(not_allowed(point(data.lat, data.lng))))).scalar():
        raise HTTPException(status_code=409, detail="Point is outside the play area")
    here = point(data.lat, data.lng)
    spot = (await db.execute(
        select(Spot)
        .where(Spot.is_active.is_(True),
               func.ST_DWithin(func.Geography(Spot.location), func.Geography(here), LINK_RADIUS_M))
        .order_by(func.ST_Distance(func.Geography(Spot.location), func.Geography(here)))
        .limit(1)
    )).scalar_one_or_none()
    card = Card(lat=data.lat, lng=data.lng, rarity=data.rarity,
                base_reward=data.base_reward if data.base_reward is not None else COINS[data.rarity],
                bonus_reward=data.bonus_reward, status="active", spot_id=spot.id if spot else None,
                meme_id=await pick_meme_id(db, data.rarity))
    db.add(card)
    await db.flush()
    log_admin(db, request, "card_create", {"card_id": str(card.id), "rarity": card.rarity,
                                           "lat": card.lat, "lng": card.lng, "spot": spot.name if spot else None})
    await db.commit()
    return {"id": card.id, "lat": card.lat, "lng": card.lng, "rarity": card.rarity, "status": card.status,
            "base_reward": card.base_reward, "spot_id": card.spot_id, "meme_id": card.meme_id}


@router.get("/cards")
async def list_cards(include_inactive: bool = False, db: AsyncSession = Depends(get_db)):
    """Cards on the map: active and claimed (all cards with include_inactive=true)."""
    query = select(Card).order_by(Card.spot_id.nulls_last(), Card.rarity, Card.lat)
    if not include_inactive:
        query = query.where(Card.status.in_(("active", "claimed")))
    cards = (await db.execute(query)).scalars().all()
    return [
        {"id": c.id, "lat": c.lat, "lng": c.lng, "rarity": c.rarity, "status": c.status,
         "base_reward": c.base_reward, "spot_id": c.spot_id, "meme_id": c.meme_id}
        for c in cards
    ]


@router.post("/cards/{card_id}/deactivate")
async def deactivate_card(card_id: uuid.UUID, request: Request, db: AsyncSession = Depends(get_db)):
    card = await db.get(Card, card_id)
    if card is None:
        raise HTTPException(status_code=404, detail="Card not found")
    if card.status not in ("active", "claimed"):
        raise HTTPException(status_code=409, detail=f"Card is {card.status}, only active or claimed cards can be removed")
    card.status = "inactive"
    card.claimed_by_player_id = None
    card.claimed_at = None
    log_admin(db, request, "card_deactivate", {"card_id": str(card.id), "rarity": card.rarity})
    await db.commit()
    return {"id": card.id, "status": card.status}

'''Admin-only tools (admin staff login or X-Admin-Key) for zones and cards; every change is written to staff_actions. A restricted/dangerous zone hides every card inside it and blocks new ones;
a play_area does the opposite: once one exists, cards live only inside play areas (the beta: the KBTU campus).
cards.location is computed by Postgres, so even cards inserted by hand with SQL are covered by the checks.'''
