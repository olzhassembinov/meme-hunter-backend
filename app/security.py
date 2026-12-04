"""Web security for the staff site: response headers (CSP etc.), CSRF tokens, login rate limiting, audit log."""
import secrets
import time
from collections import defaultdict

from fastapi import HTTPException, Request
from starlette.middleware.base import BaseHTTPMiddleware

from .config import settings
from .models import StaffAction

# ---------- Security headers ----------

TILE_HOSTS = "https://tile.openstreetmap.org https://*.tile.openstreetmap.org"
CDN = "https://unpkg.com"


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Adds security headers to every response. HTML pages also get a Content-Security-Policy:
    scripts only from this site, Leaflet's CDN, or inline blocks that carry this request's nonce."""

    async def dispatch(self, request: Request, call_next):
        nonce = secrets.token_urlsafe(16)
        request.state.csp_nonce = nonce
        response = await call_next(request)
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if settings.session_https_only:  # the server, which is HTTPS only
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if response.headers.get("content-type", "").startswith("text/html"):
            h.setdefault("Content-Security-Policy", "; ".join([
                "default-src 'self'",
                f"script-src 'self' {CDN} 'nonce-{nonce}'",
                f"style-src 'self' {CDN} 'unsafe-inline'",  # Leaflet sets inline styles on map tiles
                f"img-src 'self' data: {CDN} {TILE_HOSTS}",
                "connect-src 'self'",
                "font-src 'self'",
                "object-src 'none'",
                "base-uri 'self'",
                "form-action 'self'",
                "frame-ancestors 'none'",
            ]))
        return response


# ---------- CSRF ----------

CSRF_FIELD = "csrf_token"


def csrf_token(request: Request) -> str:
    """The form token for this session (created on first use). Templates call {{ csrf_token(request) }}."""
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


async def csrf_protect(request: Request) -> None:
    """Dependency for every staff form POST: the hidden csrf_token field must match the session's token."""
    form = await request.form()
    sent = form.get(CSRF_FIELD) or ""
    expected = request.session.get("csrf") or ""
    if not expected or not secrets.compare_digest(str(sent), expected):
        raise HTTPException(status_code=403, detail="Form expired or invalid. Reload the page and try again.")


# ---------- Login rate limiting ----------

MAX_FAILED_LOGINS = 5
FAILED_WINDOW_S = 15 * 60
LOCKOUT_S = 15 * 60


class LoginLimiter:
    """Counts failed logins per IP and per username in memory (resets when the app restarts).
    After MAX_FAILED_LOGINS failures within FAILED_WINDOW_S, that IP or username is locked for LOCKOUT_S."""

    def __init__(self):
        self.failures: dict[str, list[float]] = defaultdict(list)
        self.locked_until: dict[str, float] = {}

    @staticmethod
    def keys(ip: str, username: str) -> list[str]:
        return [f"ip:{ip}", f"user:{username.strip().lower()}"]

    def seconds_locked(self, ip: str, username: str, now: float | None = None) -> int:
        now = now or time.monotonic()
        left = [self.locked_until.get(k, 0) - now for k in self.keys(ip, username)]
        return max(0, int(max(left)) + 1) if max(left) > 0 else 0

    def failed(self, ip: str, username: str, now: float | None = None) -> None:
        now = now or time.monotonic()
        for k in self.keys(ip, username):
            recent = [t for t in self.failures[k] if now - t < FAILED_WINDOW_S] + [now]
            if len(recent) >= MAX_FAILED_LOGINS:
                self.locked_until[k] = now + LOCKOUT_S
                recent = []
            self.failures[k] = recent

    def succeeded(self, ip: str, username: str) -> None:
        for k in self.keys(ip, username):
            self.failures.pop(k, None)
            self.locked_until.pop(k, None)


login_limiter = LoginLimiter()


def client_ip(request: Request) -> str:
    """Real client IP: uvicorn takes it from nginx's X-Forwarded-For (proxy headers, trusted from 127.0.0.1)."""
    return request.client.host if request.client else "unknown"


# ---------- Audit log ----------

def log_action(db, request: Request, action: str, *, staff=None, username: str | None = None,
               submission_id=None, details: dict | None = None) -> None:
    """Adds one audit row to the session; the caller commits it together with its own changes."""
    db.add(StaffAction(
        staff_id=staff.id if staff else None,
        username=(staff.username if staff else username),
        action=action,
        submission_id=submission_id,
        details=details,
        ip=client_ip(request),
    ))
