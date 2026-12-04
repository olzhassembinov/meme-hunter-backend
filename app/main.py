import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware
from .config import settings
from .routers import players, doskaz, cards, submissions, admin, admin_zones, leaderboard
from .staff import routes as staff_routes, review as staff_review, game as staff_game, memes_admin as staff_memes
from .staff.auth import LoginRequired
from .spawning import jobs_loop
from .routers import admin_spots, memes, privacy
from .security import SecurityHeadersMiddleware
from .retention import retention_loop



@asynccontextmanager
async def lifespan(app: FastAPI):
    # Background jobs: release expired claims and respawn caught cards, once a minute.
    task = asyncio.create_task(jobs_loop())
    # Photo retention: deletes hunt photos that are no longer needed, once an hour.
    retention_task = asyncio.create_task(retention_loop())
    yield
    task.cancel()
    retention_task.cancel()


app = FastAPI(
    title="Meme Hunter Backend", lifespan=lifespan,
    # The API docs are handy locally but should not be public: DOCS_ENABLED=false on the server.
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)

# Staff pages (reviewers, admins): login cookie, CSS/JS, routes under /staff
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.session_secret,
    session_cookie="mh_staff",
    max_age=12 * 60 * 60,  # 12 hours
    same_site="lax",
    https_only=settings.session_https_only,
)
app.add_middleware(SecurityHeadersMiddleware)  # added last = runs first, wraps every response
app.mount("/staff/static", StaticFiles(directory=Path(__file__).parent / "static"), name="staff_static")
app.include_router(privacy.router)
app.include_router(staff_routes.router)
app.include_router(staff_review.router)
app.include_router(staff_game.router)
app.include_router(staff_memes.router)


@app.exception_handler(LoginRequired)
async def staff_login_required(request: Request, exc: LoginRequired):
    return RedirectResponse("/staff/login", status_code=303)

app.include_router(players.router) #including the players router in the main application
app.include_router(leaderboard.router)
app.include_router(memes.router)
app.include_router(doskaz.router) #including the doskaz router in the main application
app.include_router(cards.router) #including the cards router in the main application
app.include_router(admin.router) #including the admin router in the main application
app.include_router(admin_zones.router)  # safety zones and card creation (admin)
app.include_router(admin_spots.router)  # spots for card respawn (admin)
app.include_router(submissions.router) #including the submissions router in the main application

@app.get("/health")
async def health():
    return {"status": "ok"}

