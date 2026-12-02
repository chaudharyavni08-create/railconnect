import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlmodel import Session, select

from app.config import settings
from app.database import engine, init_db
from app.models import User
from app.routers import admin, auth, bookings, trains, users
from app.security import hash_password

logging.basicConfig(
    level=logging.INFO if settings.DEBUG else logging.WARNING,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


def _bootstrap_initial_admin() -> None:
    """Optionally create an initial admin account if configured via environment variables."""
    if not settings.INITIAL_ADMIN_EMAIL or not settings.INITIAL_ADMIN_PASSWORD:
        return
    email = settings.INITIAL_ADMIN_EMAIL.strip().lower()
    with Session(engine) as session:
        existing = session.exec(select(User).where(User.email == email)).first()
        if existing is None:
            admin_user = User(
                full_name=settings.INITIAL_ADMIN_NAME,
                email=email,
                hashed_password=hash_password(settings.INITIAL_ADMIN_PASSWORD),
                role="admin",
                is_active=True,
            )
            session.add(admin_user)
            session.commit()
            logger.info("Bootstrapped initial admin account for %s", email)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    _bootstrap_initial_admin()
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Mini railway booking platform backend with JWT authentication, "
        "admin route/schedule control, train search, and transactional ticket booking."
    ),
    lifespan=lifespan,
)

app.include_router(auth.router)
app.include_router(users.router)
app.include_router(admin.router)
app.include_router(trains.router)
app.include_router(bookings.router)


@app.get("/", tags=["Health"])
def health_check() -> dict[str, str]:
    """Basic health check endpoint."""
    return {"status": "ok", "service": settings.APP_NAME, "version": settings.APP_VERSION}
