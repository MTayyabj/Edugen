"""Small PostgreSQL-backed job poller; atomic claims keep multiple API workers safe."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update

from app.ai.content_generation import process_generation_job
from app.core.config import settings
from app.db.session import SessionLocal
from app.models import GenerationJob

logger = logging.getLogger(__name__)


def _recover_stale_jobs(db) -> None:
    # A generous lease allows for bounded inference retries; crashed work is made retryable.
    lease_seconds = max(
        1800,
        settings.llm_timeout * ((settings.llm_max_retries + 1) ** 2) + 300,
    )
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=lease_seconds)
    db.execute(update(GenerationJob).where(
        GenerationJob.status == "processing", GenerationJob.started_at < cutoff,
    ).values(status="queued", started_at=None))
    db.commit()


async def run_generation_worker() -> None:
    """Poll persisted jobs so queued work resumes after an API process restart."""
    while True:
        try:
            with SessionLocal() as db:
                _recover_stale_jobs(db)
                job_ids = db.scalars(select(GenerationJob.id).where(
                    GenerationJob.status == "queued",
                ).order_by(GenerationJob.created_at).limit(4)).all()
            for job_id in job_ids:
                await asyncio.to_thread(process_generation_job, str(job_id))
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Generation worker poll failed")
        await asyncio.sleep(settings.generation_worker_poll_seconds)
