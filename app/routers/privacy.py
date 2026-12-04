from fastapi import APIRouter

from ..privacy import notice

router = APIRouter(tags=["privacy"])


@router.get("/privacy-notice")
async def privacy_notice():
    """The consent text for the game: show short_text (Markdown) with a link to full_text, then send `version`
    with POST /players (registration) or POST /players/{id}/consent."""
    return notice()
