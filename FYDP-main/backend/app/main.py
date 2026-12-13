"""FastAPI entrypoint with versioned routes and the optional database job worker."""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api
from app.core.config import settings
from app.ai.job_worker import run_generation_worker


@asynccontextmanager
async def lifespan(_app: FastAPI):
    worker = asyncio.create_task(run_generation_worker()) if settings.generation_worker_enabled else None
    try:
        yield
    finally:
        if worker:
            worker.cancel()
            try:
                await worker
            except asyncio.CancelledError:
                pass

app = FastAPI(title=settings.app_name, version="1.0.0", description="Mathematics-only adaptive learning API", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type", "Idempotency-Key"])
app.include_router(api, prefix="/api/v1")


@app.get("/health", tags=["health"])
def health():
    return {"status": "ok"}
