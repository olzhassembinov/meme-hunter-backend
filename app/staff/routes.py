from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import Staff
from ..security import client_ip, csrf_protect, csrf_token, log_action, login_limiter
from .auth import ROLE_LABELS, verify_password

router = APIRouter(prefix="/staff", tags=["staff pages"], include_in_schema=False)
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")
templates.env.globals["csrf_token"] = csrf_token
templates.env.globals["role_label"] = lambda role: ROLE_LABELS.get(role, role)


@router.get("/login")
async def login_page(request: Request):
    return templates.TemplateResponse(request, "staff/login.html", {"error": None})


@router.post("/login", dependencies=[Depends(csrf_protect)])
async def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: AsyncSession = Depends(get_db),
):
    ip, username = client_ip(request), username.strip()
    wait = login_limiter.seconds_locked(ip, username)
    if wait:
        log_action(db, request, "login_blocked", username=username)
        await db.commit()
        minutes = -(-wait // 60)
        return templates.TemplateResponse(
            request, "staff/login.html",
            {"error": f"Too many failed attempts. Try again in {minutes} min.", "username": username},
            status_code=429,
        )
    result = await db.execute(select(Staff).where(Staff.username == username))
    staff = result.scalar_one_or_none()
    if staff is None or not staff.is_active or not verify_password(password, staff.password_hash):
        login_limiter.failed(ip, username)
        log_action(db, request, "login_failed", username=username)
        await db.commit()
        return templates.TemplateResponse(
            request, "staff/login.html",
            {"error": "Wrong username or password", "username": username}, status_code=401,
        )
    login_limiter.succeeded(ip, username)
    request.session.clear()  # fresh session (and a fresh CSRF token) on every login
    request.session["staff_id"] = str(staff.id)
    log_action(db, request, "login", staff=staff)
    await db.commit()
    return RedirectResponse("/staff", status_code=303)


@router.post("/logout", dependencies=[Depends(csrf_protect)])
async def logout(request: Request, db: AsyncSession = Depends(get_db)):
    staff_id = request.session.get("staff_id")
    staff = await db.get(Staff, staff_id) if staff_id else None
    if staff:
        log_action(db, request, "logout", staff=staff)
        await db.commit()
    request.session.clear()
    return RedirectResponse("/staff/login", status_code=303)


'''One error message for "no such user" and "wrong password", so the page never reveals which usernames exist.
Failed logins are counted per IP and per username (app/security.py): after 5 failures in 15 minutes that IP or
username is locked for 15 minutes, and the password is not even checked while locked.
Every form carries a CSRF token, so another website cannot submit staff forms in a logged-in browser.
Redirects use 303 so the browser follows them with a GET after a form POST.'''
