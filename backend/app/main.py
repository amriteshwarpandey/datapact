from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.api import admin, apps, auth, data, grants, health, oauth
from app.config import settings
from app.core.errors import install_error_handlers
from app.core.logs import RequestContextMiddleware, setup_logging
from app.core.realtime import hub

setup_logging(settings.log_level)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await hub.start()
    yield
    await hub.stop()


app = FastAPI(
    title="DataPact",
    version="1.0.0",
    lifespan=lifespan,
    description="Consent infrastructure: people grant, limit, watch and revoke access to their data.",
)
app.add_middleware(RequestContextMiddleware)
install_error_handlers(app)
app.add_exception_handler(oauth.OAuthError, oauth.oauth_error_handler)

v1 = APIRouter(prefix="/api/v1")
for module in (auth, oauth, grants, data, apps, admin):
    v1.include_router(module.router)
app.include_router(v1)
app.include_router(oauth.public)
app.include_router(health.router)
