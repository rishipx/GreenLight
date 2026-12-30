"""ASGI app: ``uvicorn greenlight.main:app``."""

from contextlib import asynccontextmanager

from fastapi import FastAPI

from greenlight import __version__
from greenlight.api import incidents, telegram, webhooks
from greenlight.api.middleware import limit_requests
from greenlight.config import settings, setup_logging
from greenlight.db import SessionLocal, init_db
from greenlight.services.approvals import seed_operators


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if settings.is_production and (errors := settings.production_errors()):
        raise RuntimeError("Insecure production configuration: " + "; ".join(errors))
    init_db()
    with SessionLocal() as db:
        seed_operators(db)
    yield


setup_logging()
app = FastAPI(title="GreenLight", version=__version__, lifespan=lifespan)
app.middleware("http")(limit_requests)
for module in (incidents, webhooks, telegram):
    app.include_router(module.router)


@app.get("/health", tags=["health"])
def health() -> dict:
    return {"status": "healthy", "service": "greenlight", "worker_model": "database-backed"}
