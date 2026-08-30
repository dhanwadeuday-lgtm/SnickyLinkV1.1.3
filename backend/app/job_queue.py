"""Durable background-job queue with optional Redis wake-up.
The database is authoritative; Redis is only a low-latency dispatcher.
"""
import json
from datetime import timedelta
from sqlalchemy import or_
from . import models
from .config import settings
from .database import SessionLocal
from .engines import utcnow

try:
    import redis
except Exception:
    redis = None

_channel = "snickylink:jobs"

def enqueue(db, kind: str, payload: dict, delay_seconds: int = 0) -> models.BackgroundJob:
    job = models.BackgroundJob(kind=kind, payload=json.dumps(payload),
                               max_attempts=settings.JOB_MAX_ATTEMPTS,
                               available_at=utcnow()+timedelta(seconds=delay_seconds))
    db.add(job); db.flush()
    if settings.REDIS_URL and redis:
        try: redis.Redis.from_url(settings.REDIS_URL).publish(_channel, job.id)
        except Exception: pass
    return job

def claim_one(db):
    now=utcnow()
    job=(db.query(models.BackgroundJob)
         .filter(models.BackgroundJob.status=="PENDING",
                 models.BackgroundJob.available_at<=now)
         .order_by(models.BackgroundJob.created_at.asc()).first())
    if not job: return None
    job.status="RUNNING"; job.attempts += 1; job.locked_at=now
    db.commit(); db.refresh(job); return job

def finish(db, job, error=None):
    if error:
        job.last_error=str(error)[:2000]
        if job.attempts < job.max_attempts:
            job.status="PENDING"; job.available_at=utcnow()+timedelta(seconds=min(300, 2**job.attempts))
        else: job.status="FAILED"
    else:
        job.status="DONE"; job.completed_at=utcnow()
    job.locked_at=None; db.commit()
