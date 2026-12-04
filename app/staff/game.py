from fastapi import APIRouter, Depends, Request

from ..models import Staff
from ..spawning import COINS
from ..zones import ZONE_KINDS
from .auth import require_role
from .routes import templates

router = APIRouter(prefix="/staff", tags=["staff pages"], include_in_schema=False)


@router.get("/game")
async def game_page(request: Request, staff: Staff = Depends(require_role("admin"))):
    return templates.TemplateResponse(request, "staff/game.html", {
        "staff": staff, "section": "game", "tab": "map", "zone_kinds": ZONE_KINDS, "rarities": list(COINS), "coins": COINS,
    })

'''The admin "Game" section: one map page. The page itself only renders the layout; all data is loaded and
changed by app/static/game.js through the admin API (/admin/zones, /admin/spots, /admin/cards), which checks
the admin login and the CSRF token. Volunteers get 403 here and do not see the link in the header.'''
