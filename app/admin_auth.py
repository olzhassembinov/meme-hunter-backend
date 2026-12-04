import secrets

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .config import settings
from .database import get_db
from .models import Staff
from .security import log_action

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


async def require_admin(
    request: Request,
    x_admin_key: str | None = Header(None),
    x_csrf_token: str | None = Header(None),
    db: AsyncSession = Depends(get_db),
) -> None:
    """Admin API access: a logged-in admin on the staff site, or the X-Admin-Key header (for curl on the server).
    With a staff login, changing requests (POST...) must also send the session's CSRF token in X-CSRF-Token.
    request.state.admin_staff is the admin (None when the key was used), for the audit log."""
    if x_admin_key is not None and secrets.compare_digest(x_admin_key, settings.admin_api_key):
        request.state.admin_staff = None
        return
    staff_id = request.session.get("staff_id")
    staff = await db.get(Staff, staff_id) if staff_id else None
    if staff is None or not staff.is_active or staff.role != "admin":
        raise HTTPException(status_code=403, detail="Admins only")
    if request.method not in SAFE_METHODS:
        expected = request.session.get("csrf") or ""
        if not expected or not secrets.compare_digest(x_csrf_token or "", expected):
            raise HTTPException(status_code=403, detail="Missing or invalid CSRF token. Reload the page.")
    request.state.admin_staff = staff


def log_admin(db, request: Request, action: str, details: dict) -> None:
    """Audit row for an admin API change; key-based calls are logged as user 'api-key'."""
    staff = getattr(request.state, "admin_staff", None)
    log_action(db, request, action, staff=staff, username=None if staff else "api-key", details=details)
