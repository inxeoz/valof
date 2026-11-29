import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware

from app.api.deps import request_context
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.database import database_ready, ensure_storage_directories
from app.core.errors import install_error_handlers
from app.workers.runner import enqueue_expiry_job, run_pending_jobs


@asynccontextmanager
async def lifespan(_app: FastAPI):
    ensure_storage_directories()
    await asyncio.to_thread(enqueue_expiry_job)
    await asyncio.to_thread(run_pending_jobs)
    async def scheduler():
        interval = 15 if settings.verification_request_ttl_seconds is not None else 900
        while True:
            await asyncio.sleep(interval)
            await asyncio.to_thread(enqueue_expiry_job)
            await asyncio.to_thread(run_pending_jobs)
    task = asyncio.create_task(scheduler())
    yield
    task.cancel()


app = FastAPI(
    title="OfferTrust API",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs" if settings.docs_enabled else None,
    redoc_url="/redoc" if settings.docs_enabled else None,
    openapi_url="/openapi.json" if settings.docs_enabled else None,
)
install_error_handlers(app)
app.add_middleware(BaseHTTPMiddleware, dispatch=request_context)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True, allow_methods=["GET", "POST", "PATCH", "OPTIONS"], allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID"], expose_headers=["X-Request-ID", "X-CSRF-Token"])


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    return response


app.include_router(api_router, prefix="/api/v1")


@app.get("/healthz")
def healthz():
    return {"status": "ok"}


@app.get("/readyz")
def readyz():
    ready = database_ready()
    store = Path(settings.document_store_dir)
    store_ready = store.is_dir() and os.access(store, os.R_OK | os.W_OK | os.X_OK)
    return {"status": "ready" if ready else "not_ready", "database": "ok" if ready else "unavailable", "document_store": "ok" if store_ready else "unavailable"}
