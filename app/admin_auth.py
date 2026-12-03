import secrets

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .database import get_db
from .models import Staff


async def require_admin(
    request: Request, x_admin_key: str | None = Header(None), db: AsyncSession = Depends(get_db),
) -> None:
    """Admin API access: a logged-in admin on the staff site, or the X-Admin-Key header (for curl on the server)."""
    if x_admin_key is not None and secrets.compare_digest(x_admin_key, settings.admin_api_key):
        return
    staff_id = request.session.get("staff_id")
    staff = await db.get(Staff, staff_id) if staff_id else None
    if staff is not None and staff.is_active and staff.role == "admin":
        return
    raise HTTPException(status_code=403, detail="Admins only")
