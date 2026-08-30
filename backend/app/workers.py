"""Background workers (spec section 17).

Heavy/periodic work runs off the request path in an asyncio loop inside the
API process for the sandbox (architecture allows lifting each job into a
dedicated queue worker — every job is idempotent and retry-safe):

- expire_windows: server-authoritative slot window transitions
- purge_disappearing: expired chat messages + media cleanup
- media_retention: delete expired media objects
- ending_soon_notifications: "your Snick window closes in 15 min"
- leaderboard_cache: precomputed rankings for all ranges
"""
import asyncio
import logging
from datetime import timedelta
from . import models
from .database import SessionLocal
from .engines import SnickEngine, notify, utcnow
from .media import cleanup_expired_media
from .job_queue import claim_one, finish
import json

log = logging.getLogger("snickylink.workers")

# in-process leaderboard cache: range -> computed rows
leaderboard_cache: dict[str, list] = {}
_ending_soon_notified: set[str] = set()


def compute_leaderboard(db, range_: str) -> list:
    """Aggregate XP per couple for a time range (idempotent, cacheable)."""
    since = None
    now = utcnow()
    if range_ == "daily":
        since = now - timedelta(days=1)
    elif range_ == "week":
        since = now - timedelta(days=7)
    elif range_ == "month":
        since = now - timedelta(days=30)
    q = db.query(models.XpTransaction)
    if since is not None:
        q = q.filter(models.XpTransaction.created_at >= since)
    totals: dict[str, int] = {}
    for t in q.all():
        totals[t.couple_id] = totals.get(t.couple_id, 0) + t.total_xp
    rows = []
    for cid, xp in sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:50]:
        couple = db.get(models.Couple, cid)
        if not couple:
            continue
        members = db.query(models.CoupleMember).filter_by(couple_id=cid).all()
        users = [db.get(models.User, m.user_id) for m in members]
        if not all(u and u.leaderboard_opt_in and not u.suspended for u in users):
            continue                       # privacy: both members opt in
        anonymous = any(u.leaderboard_anonymous for u in users)
        rows.append({"couple_id": cid,
                     "name": "A lovely couple 🌿" if anonymous else couple.nickname,
                     "anonymous": anonymous, "xp": xp})
    return rows


def refresh_leaderboards():
    db = SessionLocal()
    try:
        for r in ("daily", "week", "month", "all"):
            leaderboard_cache[r] = compute_leaderboard(db, r)
    finally:
        db.close()


def run_periodic_maintenance():
    """One idempotent maintenance pass (also callable from tests)."""
    db = SessionLocal()
    try:
        # 1. window transitions for every couple with open snicks
        couple_ids = {r[0] for r in
                      db.query(models.SnickInstance.couple_id)
                      .filter(models.SnickInstance.state.in_(
                          ["UPCOMING", "AVAILABLE", "STARTED"])).all()}
        for cid in couple_ids:
            try:
                SnickEngine.refresh_states(db, cid)
            except Exception:
                db.rollback()

        # 2. disappearing messages purge (media too)
        expired_msgs = (db.query(models.ChatMessage)
                        .filter(models.ChatMessage.expires_at.isnot(None),
                                models.ChatMessage.expires_at < utcnow()).all())
        for m in expired_msgs:
            if m.media_id:
                media = db.get(models.MediaObject, m.media_id)
                if media:
                    media.expires_at = utcnow()      # retention pass deletes bytes
            db.delete(m)
        if expired_msgs:
            db.commit()

        # 3. media retention
        cleanup_expired_media(db)

        # 4. ending-soon notifications (once per instance)
        soon = utcnow() + timedelta(minutes=15)
        rows = (db.query(models.SnickInstance)
                .filter(models.SnickInstance.state.in_(["AVAILABLE", "STARTED"]),
                        models.SnickInstance.slot_number > 0,
                        models.SnickInstance.window_end <= soon,
                        models.SnickInstance.window_end > utcnow()).all())
        for inst in rows:
            if inst.id in _ending_soon_notified:
                continue
            _ending_soon_notified.add(inst.id)
            members = (db.query(models.CoupleMember)
                       .filter_by(couple_id=inst.couple_id).all())
            for mem in members:
                notify(db, mem.user_id, "SNICK_ENDING_SOON",
                       "Your Snick window is closing soon ⏳",
                       "About 15 minutes left — a little moment together?")
        if rows:
            db.commit()
    except Exception:
        db.rollback()
        log.exception("maintenance pass failed")
    finally:
        db.close()


def process_one_job():
    db=SessionLocal()
    try:
        job=claim_one(db)
        if not job: return False
        try:
            payload=json.loads(job.payload or "{}")
            if job.kind == "LEADERBOARD_REFRESH":
                refresh_leaderboards()
            elif job.kind == "MEDIA_CLEANUP":
                cleanup_expired_media(db)
            elif job.kind == "NOTIFICATION_PUSH":
                from .push import deliver_notification
                deliver_notification(db, payload["notification_id"])
            else:
                raise ValueError(f"Unknown job type: {job.kind}")
            finish(db, job)
        except Exception as exc:
            finish(db, job, exc)
        return True
    finally:
        db.close()

async def worker_loop():
    """Async periodic loop started from the FastAPI lifespan."""
    while True:
        try:
            await asyncio.to_thread(run_periodic_maintenance)
            # Drain durable jobs; periodic maintenance remains the safety net.
            for _ in range(10):
                if not await asyncio.to_thread(process_one_job): break
        except Exception:
            log.exception("worker loop iteration failed")
        await asyncio.sleep(30)
