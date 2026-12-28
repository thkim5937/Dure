from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import admin, admin_web, ai, businesses, collab_requests, consents, recommendations
from app.api.deps import get_demo_world
from app.api.domain_errors import register_domain_error_handlers
from app.core.config import settings
from app.core.errors import register_exception_handlers


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.ensure_backends_implemented()
    get_demo_world()  # surfaces a malformed MEMORY_DEMO_OWNERS at startup
    yield


app = FastAPI(title="NOOK", lifespan=lifespan)
register_exception_handlers(app)
register_domain_error_handlers(app)
app.include_router(collab_requests.router)
app.include_router(recommendations.router)
app.include_router(ai.router)
app.include_router(consents.router)
app.include_router(businesses.router)
app.include_router(admin.router)
app.include_router(admin_web.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
