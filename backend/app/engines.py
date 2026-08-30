"""SNICKYLINK domain engines.

- PersonalizationEngine V2: pillar EMA + deficit weights, plus the full
  candidate pipeline: Eligibility → Cooldown → History → Difficulty →
  Pillar Weight → Preference → Novelty → Context → Variety → Rank → 5.
- SnickEngine: 5 independent daily slots, each with its OWN 2-hour window
  (configurable in settings.DAILY_SLOTS, stored UTC, computed in the
  couple's timezone). Full state machine: LOCKED, UPCOMING, AVAILABLE,
  STARTED, SUBMITTED, VERIFYING, VERIFIED, FAILED, EXPIRED, SKIPPED.
- VerificationEngine: TEXT / PHOTO_AI (real provider) / PARTNER_CONFIRMATION.
  AI is advisory; this engine is the business authority and is idempotent.
- ProgressionEngine: idempotent XP, streaks, infinite levels, Diamond Vault.
- LossFramingEngine: warm, never-shaming copy for missed/failed Snicks.
- EventBus: semantic events persisted + pushed over WebSocket.
"""
import json
import random
import hashlib
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from . import models
from .config import settings
from .ai import ai_provider

PILLARS = ["Communication", "Emotional", "Efforts", "Trust"]

CATEGORY_TO_PILLAR = {
    "Communication": "Communication",
    "Gratitude & Appreciation": "Emotional",
    "Playful & Fun": "Emotional",
    "Wellness Together": "Efforts",
    "Creative Expression": "Efforts",
    "Digital Mindfulness": "Trust",
    "Trust & Vulnerability": "Trust",
}

CATEGORY_EMOJI = {
    "Communication": "💬",
    "Playful & Fun": "😄",
    "Wellness Together": "🌿",
    "Gratitude & Appreciation": "💝",
    "Trust & Vulnerability": "🔐",
    "Creative Expression": "🎨",
    "Digital Mindfulness": "📵",
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def today_str() -> str:
    return utcnow().strftime("%Y-%m-%d")


def week_str() -> str:
    d = utcnow()
    return f"{d.isocalendar().year}-W{d.isocalendar().week:02d}"


def month_str() -> str:
    return utcnow().strftime("%Y-%m")


# ───────────────────────── EVENT BUS ─────────────────────────
_ws_broadcast = None            # injected by realtime.py to avoid circular import


def set_ws_broadcaster(fn):
    global _ws_broadcast
    _ws_broadcast = fn


def emit(db: Session, couple_id: str, kind: str, payload: dict | None = None):
    ev = models.AppEvent(couple_id=couple_id, kind=kind,
                         payload=json.dumps(payload or {}))
    db.add(ev)
    db.flush()
    if _ws_broadcast is not None:
        try:
            _ws_broadcast(couple_id, {"seq": ev.seq, "kind": kind,
                                      "payload": payload or {},
                                      "created_at": utcnow().isoformat() + "Z"})
        except Exception:
            pass                      # WS is best-effort; polling covers gaps


def notify(db: Session, user_id: str, kind: str, title: str, body: str = ""):
    """Notification engine: respects per-user preferences and quiet hours."""
    pref = db.get(models.NotificationPreference, user_id)
    if pref is not None:
        gate = {
            "SNICK_AVAILABLE": pref.snick_available,
            "SNICK_ENDING_SOON": pref.snick_ending_soon,
            "PARTNER_ACTIVITY": pref.partner_activity,
            "PARTNER_CONFIRMATION": pref.confirmations,
            "COUPLE_PAIRED": pref.partner_activity,
            "MILESTONE": pref.milestones,
            "MESSAGE": pref.messages,
        }.get(kind, True)
        if not gate:
            return
        if pref.quiet_start_hour is not None and pref.quiet_end_hour is not None:
            user = db.get(models.User, user_id)
            try:
                local_h = datetime.now(ZoneInfo(user.timezone or "UTC")).hour
            except Exception:
                local_h = utcnow().hour
            qs, qe = pref.quiet_start_hour, pref.quiet_end_hour
            in_quiet = (qs <= local_h < qe) if qs <= qe \
                else (local_h >= qs or local_h < qe)
            if in_quiet and kind not in ("PARTNER_CONFIRMATION",):
                return
    n = models.Notification(user_id=user_id, kind=kind, title=title, body=body)
    db.add(n)
    db.flush()
    try:
        from .job_queue import enqueue
        enqueue(db, "NOTIFICATION_PUSH", {"notification_id": n.id})
    except Exception:
        pass


def track(db: Session, user_id: str | None, kind: str):
    db.add(models.AnalyticsEvent(user_id=user_id, kind=kind))


# ───────────────────────── LOSS FRAMING ─────────────────────────
class LossFramingEngine:
    """Contextual, warm copy for missed/failed Snicks. Never shames."""

    EXPIRED = [
        "That one got away ❤️",
        "The moment slipped by — there's always the next window.",
        "Life happens. Your next Snick is waiting for you two.",
    ]
    FAILED = [
        "That didn't go through — no stress, you can try again 💛",
        "Almost! Give it another go when you're ready.",
        "Not quite this time. You've got this together.",
    ]
    NEAR_MILESTONE = "You were close to your next milestone — it's still right there waiting."
    NEXT_UP = "Ready for the next one?"

    @classmethod
    def expired_message(cls, db: Session, couple_id: str, seed: str = "") -> str:
        base = cls.EXPIRED[abs(hash(seed or couple_id)) % len(cls.EXPIRED)]
        completed = (db.query(models.SnickInstance)
                     .filter_by(couple_id=couple_id, state="VERIFIED").count())
        next_m = next((m for m in settings.MILESTONES if completed < m), None)
        if next_m and next_m - completed <= 3:
            return f"{base} {cls.NEAR_MILESTONE}"
        return f"{base} {cls.NEXT_UP}"

    @classmethod
    def failed_message(cls, seed: str = "") -> str:
        return cls.FAILED[abs(hash(seed)) % len(cls.FAILED)]


# ───────────────────────── PERSONALIZATION V2 ─────────────────────────
class PersonalizationEngine:
    """Pillar EMA (workbook) + V2 candidate pipeline (spec section 2)."""

    @staticmethod
    def record(db: Session, couple_id: str, category: str, signal: str):
        db.add(models.PersonalizationSignal(couple_id=couple_id,
                                            category=category, signal=signal))

    @staticmethod
    def get_scores(db: Session, couple_id: str) -> dict[str, models.PillarScore]:
        rows = {p.pillar: p for p in
                db.query(models.PillarScore).filter_by(couple_id=couple_id).all()}
        created = False
        for pillar in PILLARS:
            if pillar not in rows:
                ps = models.PillarScore(couple_id=couple_id, pillar=pillar,
                                        score=settings.PILLAR_INITIAL_SCORE)
                db.add(ps)
                rows[pillar] = ps
                created = True
        if created:
            db.commit()
        return rows

    @classmethod
    def update_pillar(cls, db: Session, couple_id: str, pillar: str,
                      completed_value: float):
        """EMA update: Score = alpha*completed*100 + (1-alpha)*Score."""
        scores = cls.get_scores(db, couple_id)
        ps = scores[pillar]
        a = settings.PILLAR_ALPHA
        ps.score = round(a * (completed_value * 100.0) + (1 - a) * ps.score, 2)
        day = today_str()
        if completed_value >= 1.0:
            if ps.last_day != day:
                if ps.last_day:
                    gap = (datetime.strptime(day, "%Y-%m-%d")
                           - datetime.strptime(ps.last_day, "%Y-%m-%d")).days
                    ps.streak_days = ps.streak_days + 1 if gap == 1 else 1
                else:
                    ps.streak_days = 1
                ps.last_day = day
        else:
            ps.streak_days = 0
        db.commit()
        return ps

    @classmethod
    def pillar_weights(cls, db: Session, couple_id: str) -> dict[str, float]:
        """Weight_p = BASE_FLOOR + Deficit_p ^ EXPONENT."""
        scores = cls.get_scores(db, couple_id)
        weights = {}
        for pillar, ps in scores.items():
            deficit = max(0.0, 100.0 - ps.score)
            weights[pillar] = settings.PILLAR_BASE_FLOOR + deficit ** settings.PILLAR_EXPONENT
        return weights

    # ── V2 pipeline signals ──
    @classmethod
    def category_history(cls, db: Session, couple_id: str,
                         days: int = 30) -> dict[str, dict[str, int]]:
        cutoff = utcnow() - timedelta(days=days)
        rows = (db.query(models.PersonalizationSignal)
                .filter(models.PersonalizationSignal.couple_id == couple_id,
                        models.PersonalizationSignal.created_at >= cutoff).all())
        hist: dict[str, dict[str, int]] = {}
        for r in rows:
            hist.setdefault(r.category, {"COMPLETED": 0, "FAILED": 0,
                                         "SKIPPED": 0, "EXPIRED": 0})
            hist[r.category][r.signal] = hist[r.category].get(r.signal, 0) + 1
        return hist

    @classmethod
    def target_difficulty(cls, db: Session, couple_id: str) -> float:
        """Difficulty ramps with couple streak + relationship duration."""
        streak = db.get(models.Streak, couple_id)
        s = streak.current if streak else 0
        couple = db.get(models.Couple, couple_id)
        days_together = 0
        if couple and couple.created_at:
            days_together = (utcnow() - couple.created_at).days
        return min(3.0, 1.0 + s / 10.0 + days_together / 60.0)

    @classmethod
    def score_candidate(cls, d: models.SnickDefinition,
                        pillar_w: dict[str, float],
                        history: dict[str, dict[str, int]],
                        seen_def_ids: set,
                        target_diff: float,
                        slot_number: int,
                        completed_count: int) -> float:
        """Rank score combining all V2 signals."""
        score = pillar_w.get(d.pillar, settings.PILLAR_BASE_FLOOR)
        # History: skips/failures in this category gently reduce exposure;
        # completions mildly reinforce (they like the category).
        h = history.get(d.category, {})
        done, skipped = h.get("COMPLETED", 0), h.get("SKIPPED", 0)
        failed, expired = h.get("FAILED", 0), h.get("EXPIRED", 0)
        score *= (1.0 + 0.05 * min(done, 6))
        score *= max(0.4, 1.0 - 0.12 * min(skipped + failed, 5))
        score *= max(0.6, 1.0 - 0.06 * min(expired, 5))
        # Difficulty match: closer to target = better
        score *= max(0.35, 1.0 - 0.35 * abs(d.difficulty - target_diff))
        # Novelty: never-seen tasks get a boost
        if d.id not in seen_def_ids:
            score *= settings.NOVELTY_BOOST
        # Milestone proximity: prefer quick wins when a diamond is close
        next_m = next((m for m in settings.MILESTONES if completed_count < m), None)
        if next_m and next_m - completed_count <= 2 and d.difficulty == 1:
            score *= 1.25
        # Context / time-of-day: morning slots favor light tasks, evening
        # slots can carry deeper ones
        if slot_number in (1, 2) and d.intimacy_level >= 3:
            score *= 0.5
        if slot_number == 5 and d.intimacy_level >= 2:
            score *= 1.2
        return score


# ───────────────────────── SNICK ENGINE ─────────────────────────
class SnickEngine:
    ACTIVE_STATES = ("AVAILABLE", "STARTED")
    OPEN_STATES = ("UPCOMING", "AVAILABLE", "STARTED")

    @staticmethod
    def _couple_timezone(db: Session, couple_id: str) -> str:
        member = (db.query(models.CoupleMember)
                  .filter_by(couple_id=couple_id).first())
        if member:
            u = db.get(models.User, member.user_id)
            if u and u.timezone:
                return u.timezone
        return "UTC"

    @classmethod
    def slot_windows(cls, tz_name: str, now: datetime | None = None
                     ) -> list[tuple[datetime, datetime]]:
        """Compute today's 5 slot windows in the couple's local timezone,
        returned as naive-UTC datetimes. Each slot is fully independent."""
        try:
            tz = ZoneInfo(tz_name)
        except Exception:
            tz = ZoneInfo("UTC")
        now_utc = now or utcnow()
        local_now = now_utc.replace(tzinfo=timezone.utc).astimezone(tz)
        windows = []
        for (sh, sm, eh, em) in settings.DAILY_SLOTS:
            start_local = local_now.replace(hour=sh, minute=sm, second=0,
                                            microsecond=0)
            end_local = local_now.replace(hour=eh, minute=em, second=0,
                                          microsecond=0)
            windows.append((
                start_local.astimezone(timezone.utc).replace(tzinfo=None),
                end_local.astimezone(timezone.utc).replace(tzinfo=None)))

        if settings.ALL_SLOTS_OPEN and not settings.is_production:
            # TEST ONLY: every slot opens now
            return [(now_utc, now_utc + timedelta(hours=settings.SNICK_WINDOW_HOURS))
                    for _ in windows]

        if settings.DEMO_OPEN_FIRST_SLOT and not settings.is_production:
            in_any = any(s <= now_utc < e for s, e in windows)
            if not in_any:
                # shift the whole schedule so slot 1 opens now,
                # preserving each slot's independent relative spacing
                delta = now_utc - windows[0][0]
                windows = [(s + delta, e + delta) for s, e in windows]
        return windows

    @classmethod
    def refresh_states(cls, db: Session, couple_id: str):
        """Server-authoritative window transitions:
        UPCOMING→AVAILABLE when a window opens;
        UPCOMING/AVAILABLE/STARTED→EXPIRED when it closes."""
        now = utcnow()
        rows = (db.query(models.SnickInstance)
                .filter(models.SnickInstance.couple_id == couple_id,
                        models.SnickInstance.state.in_(
                            ["UPCOMING", "AVAILABLE", "STARTED"])).all())
        changed = False
        for inst in rows:
            if inst.state == "UPCOMING" and inst.window_start <= now < inst.window_end:
                inst.state = "AVAILABLE"
                emit(db, couple_id, "SNICK_UNLOCKED",
                     {"snick_id": inst.id, "slot": inst.slot_number})
                changed = True
            elif inst.window_end <= now:
                inst.state = "EXPIRED"
                d = db.get(models.SnickDefinition, inst.definition_id)
                PersonalizationEngine.record(db, couple_id, d.category, "EXPIRED")
                PersonalizationEngine.update_pillar(db, couple_id, d.pillar, 0.0)
                emit(db, couple_id, "SNICK_EXPIRED", {
                    "snick_id": inst.id,
                    "message": LossFramingEngine.expired_message(
                        db, couple_id, inst.id)})
                changed = True
        if changed:
            db.commit()

    # kept for backward compatibility with older callers
    expire_stale = refresh_states

    @classmethod
    def _recent_def_ids(cls, db: Session, couple_id: str) -> set:
        cutoff = utcnow() - timedelta(days=settings.RECENT_EXPOSURE_DAYS)
        rows = (db.query(models.SnickInstance.definition_id)
                .filter(models.SnickInstance.couple_id == couple_id,
                        models.SnickInstance.window_start >= cutoff).all())
        return {r[0] for r in rows}

    @classmethod
    def _all_seen_def_ids(cls, db: Session, couple_id: str) -> set:
        rows = (db.query(models.SnickInstance.definition_id)
                .filter(models.SnickInstance.couple_id == couple_id).all())
        return {r[0] for r in rows}

    @classmethod
    def _select_ranked(cls, db: Session, couple_id: str, pool: list,
                       n_slots: int, seed: str, diversity_cap: int,
                       slot_numbers: list[int] | None = None) -> list:
        """Personalization V2 selection:
        Candidates → Eligibility → Cooldown (done by caller) → History →
        Difficulty → Pillar Weight → Novelty → Context → Variety → Rank."""
        weights = PersonalizationEngine.pillar_weights(db, couple_id)
        history = PersonalizationEngine.category_history(db, couple_id)
        seen = cls._all_seen_def_ids(db, couple_id)
        target_diff = PersonalizationEngine.target_difficulty(db, couple_id)
        completed = (db.query(models.SnickInstance)
                     .filter_by(couple_id=couple_id, state="VERIFIED").count())
        rng = random.Random(seed)
        slot_numbers = slot_numbers or list(range(1, n_slots + 1))

        chosen: list = []
        pillar_counts = {p: 0 for p in PILLARS}
        category_counts: dict[str, int] = {}
        high_intimacy = 0
        remaining = list(pool)
        for slot_no in slot_numbers:
            if not remaining:
                break
            scored = []
            for d in remaining:
                if pillar_counts.get(d.pillar, 0) >= diversity_cap:
                    continue
                if category_counts.get(d.category, 0) >= settings.CATEGORY_DIVERSITY_CAP:
                    continue
                if (d.intimacy_level >= 3
                        and high_intimacy >= settings.MAX_HIGH_INTIMACY_PER_DAY):
                    continue
                s = PersonalizationEngine.score_candidate(
                    d, weights, history, seen, target_diff, slot_no, completed)
                scored.append((s, d))
            if not scored:                       # caps exhausted → relax
                scored = [(PersonalizationEngine.score_candidate(
                    d, weights, history, seen, target_diff, slot_no, completed), d)
                    for d in remaining]
            total = sum(s for s, _ in scored)
            pick = None
            if total > 0:
                acc = rng.random() * total
                for s, d in scored:
                    acc -= s
                    if acc <= 0:
                        pick = d
                        break
            if pick is None:
                pick = max(scored, key=lambda t: t[0])[1]
            chosen.append(pick)
            remaining.remove(pick)
            pillar_counts[pick.pillar] = pillar_counts.get(pick.pillar, 0) + 1
            category_counts[pick.category] = category_counts.get(pick.category, 0) + 1
            if pick.intimacy_level >= 3:
                high_intimacy += 1
        return chosen

    @classmethod
    def generate_daily(cls, db: Session, couple_id: str) -> list:
        """Daily set: 5 Snicks (4 personalized + 1 mystery), each assigned to
        its OWN independent slot window (S1..S5)."""
        day = today_str()
        existing = (db.query(models.SnickInstance)
                    .filter(models.SnickInstance.couple_id == couple_id,
                            models.SnickInstance.day == day,
                            models.SnickInstance.slot_number > 0).all())
        if existing:
            return sorted(existing, key=lambda i: i.slot_number)

        recent = cls._recent_def_ids(db, couple_id)
        daily_pool = [d for d in (db.query(models.SnickDefinition)
                                  .filter_by(active=True, frequency="Daily").all())
                      if d.id not in recent]
        if not daily_pool:
            daily_pool = (db.query(models.SnickDefinition)
                          .filter_by(active=True, frequency="Daily").all())

        chosen = cls._select_ranked(db, couple_id, daily_pool,
                                    settings.PERSONALIZED_COUNT,
                                    seed=f"{couple_id}:{day}",
                                    diversity_cap=settings.PILLAR_DIVERSITY_CAP,
                                    slot_numbers=[1, 2, 3, 4])

        challenge_pool = [d for d in (db.query(models.SnickDefinition)
                                      .filter_by(active=True, frequency="Challenge").all())
                          if d.id not in recent and d not in chosen]
        mystery_pool = challenge_pool or [d for d in daily_pool if d not in chosen]
        mystery = None
        if mystery_pool:
            h = int(hashlib.md5(f"{couple_id}{day}mystery".encode()).hexdigest()[:8], 16)
            mystery = mystery_pool[h % len(mystery_pool)]

        tz_name = cls._couple_timezone(db, couple_id)
        windows = cls.slot_windows(tz_name)
        now = utcnow()
        instances = []
        line_up = list(chosen)
        if mystery is not None:
            line_up.append(mystery)
        for idx, d in enumerate(line_up):
            slot_no = idx + 1
            w_start, w_end = windows[min(idx, len(windows) - 1)]
            state = "AVAILABLE" if w_start <= now < w_end else (
                "EXPIRED" if w_end <= now else "UPCOMING")
            is_mystery = mystery is not None and d is mystery
            instances.append(models.SnickInstance(
                couple_id=couple_id, definition_id=d.id, day=day,
                state=state, slot_number=slot_no, timezone=tz_name,
                is_mystery=is_mystery, revealed=not is_mystery,
                window_start=w_start, window_end=w_end))
        db.add_all(instances)
        emit(db, couple_id, "SNICKS_SCHEDULED",
             {"count": len(instances), "day": day})
        db.commit()
        return instances

    @classmethod
    def generate_weekly(cls, db: Session, couple_id: str) -> list:
        wk = week_str()
        existing = (db.query(models.SnickInstance)
                    .filter_by(couple_id=couple_id, day=wk).all())
        if existing:
            return existing
        recent = cls._recent_def_ids(db, couple_id)
        pool = [d for d in (db.query(models.SnickDefinition)
                            .filter_by(active=True, frequency="Weekly").all())
                if d.id not in recent]
        if not pool:
            return []
        chosen = cls._select_ranked(db, couple_id, pool, 2,
                                    seed=f"{couple_id}:{wk}", diversity_cap=1)
        now = utcnow()
        week_end = now + timedelta(days=(7 - now.isoweekday()) + 1)
        week_end = week_end.replace(hour=23, minute=59, second=59)
        instances = [models.SnickInstance(
            couple_id=couple_id, definition_id=d.id, day=wk, state="AVAILABLE",
            slot_number=0, is_mystery=False, revealed=True,
            window_start=now, window_end=week_end) for d in chosen]
        db.add_all(instances)
        db.commit()
        return instances

    @classmethod
    def generate_monthly(cls, db: Session, couple_id: str) -> list:
        mo = month_str()
        existing = (db.query(models.SnickInstance)
                    .filter_by(couple_id=couple_id, day=mo).all())
        if existing:
            return existing
        recent = cls._recent_def_ids(db, couple_id)
        pool = [d for d in (db.query(models.SnickDefinition)
                            .filter_by(active=True, frequency="Monthly").all())
                if d.id not in recent]
        if not pool:
            return []
        chosen = cls._select_ranked(db, couple_id, pool, 1,
                                    seed=f"{couple_id}:{mo}", diversity_cap=1)
        now = utcnow()
        if now.month == 12:
            month_end = now.replace(year=now.year + 1, month=1, day=1)
        else:
            month_end = now.replace(month=now.month + 1, day=1)
        instances = [models.SnickInstance(
            couple_id=couple_id, definition_id=d.id, day=mo, state="AVAILABLE",
            slot_number=0, is_mystery=False, revealed=True,
            window_start=now, window_end=month_end) for d in chosen]
        db.add_all(instances)
        db.commit()
        return instances

    @staticmethod
    def serialize(db: Session, inst: models.SnickInstance) -> dict:
        d = db.get(models.SnickDefinition, inst.definition_id)
        hidden = inst.is_mystery and not inst.revealed
        now = utcnow()
        remaining = max(0, int((inst.window_end - now).total_seconds()))
        until_open = max(0, int((inst.window_start - now).total_seconds()))
        conf = (db.query(models.PartnerConfirmation)
                .filter_by(instance_id=inst.id).first())
        job = (db.query(models.VerificationJob)
               .filter_by(instance_id=inst.id).first())
        # display state adds LOCKED for far-future slots (spec section 1)
        display_state = inst.state
        if inst.state == "UPCOMING" and until_open > 4 * 3600:
            display_state = "LOCKED"
        return {
            "id": inst.id,
            "slot_number": inst.slot_number,
            "task_code": None if hidden else d.task_code,
            "title": "Mystery Snick" if hidden else d.title,
            "description": "Reveal to discover today's mystery challenge..." if hidden else d.description,
            "category": "Mystery" if hidden else d.category,
            "pillar": "?" if hidden else d.pillar,
            "frequency": d.frequency,
            "emoji": "🎁" if hidden else d.emoji,
            "difficulty": d.difficulty,
            "effort_level": "" if hidden else d.effort_level,
            "habit_cue": "" if hidden else d.habit_cue,
            "craving_hook": "" if hidden else d.craving_hook,
            "identity_statement": "" if hidden else d.identity_statement,
            "xp": d.xp,
            "variable_reward": d.variable_reward,
            "verification_type": d.verification_type,
            "state": inst.state,
            "display_state": display_state,
            "is_mystery": inst.is_mystery,
            "revealed": inst.revealed,
            "timezone": inst.timezone,
            "scheduled_start": inst.window_start.isoformat() + "Z",
            "window_end": inst.window_end.isoformat() + "Z",
            "seconds_remaining": remaining if inst.state in ("AVAILABLE", "STARTED") else 0,
            "seconds_until_open": until_open if inst.state == "UPCOMING" else 0,
            "estimated_minutes": d.estimated_minutes,
            "confirmation_pending": bool(conf and conf.confirmed is None),
            "confirmation_requested_of": conf.requested_of if conf else None,
            "review_pending": bool(job and job.status == "REVIEW"),
        }


# ───────────────────────── PROGRESSION ENGINE ─────────────────────────
class ProgressionEngine:
    @staticmethod
    def total_xp(db: Session, couple_id: str) -> int:
        rows = db.query(models.XpTransaction).filter_by(couple_id=couple_id).all()
        return sum(r.total_xp for r in rows)

    @staticmethod
    def level_for(xp: int) -> dict:
        """Finite named ladder, then INFINITE 'Legendary N' progression —
        no final endpoint (spec section 8)."""
        levels = settings.LEVELS
        # within named ladder?
        if xp < settings.LEGENDARY_BASE_XP:
            idx = 0
            for i, (_, req) in enumerate(levels):
                if xp >= req:
                    idx = i
            name, req = levels[idx]
            next_req = (levels[idx + 1][1] if idx + 1 < len(levels)
                        else settings.LEGENDARY_BASE_XP)
            next_name = (levels[idx + 1][0] if idx + 1 < len(levels)
                         else "Legendary I")
            return {"index": idx, "name": name, "xp": xp,
                    "next_level": next_name, "next_level_xp": next_req,
                    "progress": (xp - req) / (next_req - req) if next_req > req else 1.0,
                    "cosmetic_tier": idx}
        # infinite Legendary tiers: gap grows by LEGENDARY_GROWTH each tier
        base = settings.LEGENDARY_BASE_XP
        gap = base * (settings.LEGENDARY_GROWTH - 1)
        tier = 1
        req = base
        while xp >= req + gap:
            req += gap
            gap *= settings.LEGENDARY_GROWTH
            tier += 1
        def roman(n: int) -> str:
            vals = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"),
                    (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
                    (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
            out = ""
            for v, s in vals:
                while n >= v:
                    out += s
                    n -= v
            return out
        idx = len(levels) + tier - 1
        return {"index": idx, "name": f"Legendary {roman(tier)}", "xp": xp,
                "next_level": f"Legendary {roman(tier + 1)}",
                "next_level_xp": int(req + gap),
                "progress": (xp - req) / gap if gap else 1.0,
                "cosmetic_tier": idx}

    @staticmethod
    def award_xp(db: Session, couple_id: str, snick_id: str,
                 definition: models.SnickDefinition | None,
                 source: str = "SNICK") -> models.XpTransaction | None:
        """Idempotent XP award — duplicate keys are a no-op."""
        key = f"{source}:{snick_id}"
        base = definition.xp if definition else settings.DEFAULT_SNICK_XP
        bonus = 0
        if definition and source == "SNICK":
            scores = PersonalizationEngine.get_scores(db, couple_id)
            ps = scores.get(definition.pillar)
            streak_bonus = min(ps.streak_days if ps else 0, settings.STREAK_XP_CAP)
            bonus += streak_bonus
            if definition.variable_reward:
                rnd = random.Random(key + couple_id)
                if rnd.random() < settings.VARIABLE_BONUS_PROB:
                    bonus += settings.VARIABLE_BONUS_XP
        txn = models.XpTransaction(
            couple_id=couple_id, snick_id=snick_id, source=source,
            base_xp=base, bonus_xp=bonus, total_xp=base + bonus,
            idempotency_key=key)
        db.add(txn)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            return None
        emit(db, couple_id, "XP_AWARDED",
             {"base": base, "bonus": bonus, "total": base + bonus})
        if bonus:
            emit(db, couple_id, "BONUS_AWARDED", {"bonus_xp": bonus})
        db.commit()
        return txn

    @staticmethod
    def update_streak(db: Session, couple_id: str):
        day = today_str()
        streak = db.get(models.Streak, couple_id)
        if not streak:
            streak = models.Streak(couple_id=couple_id, current=0, longest=0)
            db.add(streak)
        if streak.last_day == day:
            return streak
        if streak.last_day:
            last = datetime.strptime(streak.last_day, "%Y-%m-%d")
            gap = (datetime.strptime(day, "%Y-%m-%d") - last).days
            streak.current = streak.current + 1 if gap <= 1 + settings.STREAK_GRACE_DAYS else 1
        else:
            streak.current = 1
        streak.longest = max(streak.longest, streak.current)
        streak.last_day = day
        emit(db, couple_id, "STREAK_UPDATED", {"current": streak.current})
        db.commit()
        return streak

    @classmethod
    def evaluate_milestones(cls, db: Session, couple_id: str):
        """Diamond Vault: unlock → realtime event → Memory Vault entry."""
        completed = (db.query(models.SnickInstance)
                     .filter_by(couple_id=couple_id, state="VERIFIED").count())
        for m in settings.MILESTONES:
            if completed >= m:
                exists = (db.query(models.Diamond)
                          .filter_by(couple_id=couple_id, milestone=m).first())
                if not exists:
                    title, desc, rarity = settings.MILESTONE_META.get(
                        m, (f"{m} Snicks", f"You completed {m} Snicks together.",
                            "RARE"))
                    memory = models.Memory(
                        couple_id=couple_id, title=f"💎 {title}",
                        note=desc, emoji="💎", source="MILESTONE")
                    db.add(memory)
                    db.flush()
                    db.add(models.Diamond(
                        couple_id=couple_id, milestone=m, title=title,
                        description=desc, rarity=rarity, visual_asset="💎",
                        memory_id=memory.id))
                    try:
                        db.commit()
                    except IntegrityError:
                        db.rollback()
                        continue
                    emit(db, couple_id, "DIAMOND_UNLOCKED",
                         {"milestone": m, "title": title, "rarity": rarity})
                    emit(db, couple_id, "MILESTONE_UNLOCKED", {"milestone": m})
                    db.add(models.TimelineEvent(
                        couple_id=couple_id, kind="DIAMOND",
                        title=f"Diamond unlocked — {title}",
                        detail=f"{desc} ({m} Snicks) 💎"))
                    db.commit()

    @classmethod
    def on_snick_verified(cls, db: Session, inst: models.SnickInstance):
        d = db.get(models.SnickDefinition, inst.definition_id)
        prev_level = cls.level_for(cls.total_xp(db, inst.couple_id))
        PersonalizationEngine.update_pillar(db, inst.couple_id, d.pillar, 1.0)
        cls.award_xp(db, inst.couple_id, inst.id, d, "SNICK")
        cls.update_streak(db, inst.couple_id)
        new_level = cls.level_for(cls.total_xp(db, inst.couple_id))
        if new_level["index"] > prev_level["index"]:
            emit(db, inst.couple_id, "LEVEL_UP", {"level": new_level["name"]})
            db.add(models.TimelineEvent(couple_id=inst.couple_id, kind="LEVEL_UP",
                                        title=f"Level up — {new_level['name']}!"))
        cls.evaluate_milestones(db, inst.couple_id)
        PersonalizationEngine.record(db, inst.couple_id, d.category, "COMPLETED")
        db.add(models.TimelineEvent(couple_id=inst.couple_id, kind="SNICK_VERIFIED",
                                    title=f"Completed: {d.title}", detail=d.category))
        db.add(models.Memory(couple_id=inst.couple_id, title=d.title,
                             note=f"Snick completed together — {d.category}",
                             emoji=d.emoji, source="SNICK"))
        emit(db, inst.couple_id, "SNICK_VERIFIED",
             {"snick_id": inst.id, "title": d.title})
        emit(db, inst.couple_id, "MEMORY_CREATED", {"title": d.title})
        db.commit()


# ───────────────────────── VERIFICATION ENGINE ─────────────────────────
class VerificationEngine:
    """Final business authority. AI is advisory; XP flows only through here.
    Idempotent: a VERIFIED instance can never be re-verified or re-awarded."""

    @classmethod
    def process_submission(cls, db: Session, inst: models.SnickInstance,
                           user: models.User, text: str,
                           image_bytes: bytes | None, image_mime: str,
                           partner_id: str | None,
                           media_id: str | None = None):
        d = db.get(models.SnickDefinition, inst.definition_id)
        inst.state = "VERIFYING"
        job = models.VerificationJob(instance_id=inst.id,
                                     method=d.verification_type)
        db.add(job)
        db.commit()
        emit(db, inst.couple_id, "VERIFICATION_STARTED", {"snick_id": inst.id})

        if d.verification_type == "TEXT":
            ok = len((text or "").strip()) >= 3
            job.status = "PASS" if ok else "FAIL"
            job.confidence = 1.0 if ok else 0.0
            job.detail = "Text evidence accepted" if ok else "Text evidence too short"
            job.resolved_at = utcnow()
            cls._finalize(db, inst, job)

        elif d.verification_type == "PHOTO_AI":
            spec = json.loads(d.verification_config or "{}")
            result = ai_provider.analyze_photo(
                image_bytes, image_mime, d.title, d.description or "", spec)
            job.status = {"VERIFIED": "PASS",
                          "REVIEW_REQUIRED": "REVIEW",
                          "FAILED": "FAIL"}[result["result"]]
            job.confidence = result["confidence"]
            job.model_version = result["model_version"]
            # criteria stored internally; AI reasoning is never shown to users
            job.detail = json.dumps({"criteria": result["criteria"]})
            job.resolved_at = utcnow()
            cls._finalize(db, inst, job)

        elif d.verification_type == "PARTNER_CONFIRMATION":
            if partner_id:
                existing = (db.query(models.PartnerConfirmation)
                            .filter_by(instance_id=inst.id).first())
                if not existing:
                    db.add(models.PartnerConfirmation(instance_id=inst.id,
                                                      requested_of=partner_id))
                job.status = "PENDING"
                db.commit()
                notify(db, partner_id, "PARTNER_CONFIRMATION",
                       "Confirm your Snick 💚",
                       f"Your partner says you completed “{d.title}” — confirm it!")
                emit(db, inst.couple_id, "PARTNER_CONFIRMATION_REQUIRED",
                     {"snick_id": inst.id})
                db.commit()
            else:
                job.status = "FAIL"
                job.detail = "No partner available"
                job.resolved_at = utcnow()
                cls._finalize(db, inst, job)

    @classmethod
    def resolve_partner_confirmation(cls, db: Session,
                                     inst: models.SnickInstance,
                                     confirmed: bool):
        conf = (db.query(models.PartnerConfirmation)
                .filter_by(instance_id=inst.id).first())
        if not conf or conf.confirmed is not None:
            return                                     # idempotent
        conf.confirmed = confirmed
        conf.resolved_at = utcnow()
        job = (db.query(models.VerificationJob)
               .filter_by(instance_id=inst.id).first())
        if job:
            job.status = "PASS" if confirmed else "FAIL"
            job.confidence = 1.0 if confirmed else 0.0
            job.resolved_at = utcnow()
        db.commit()
        if confirmed:
            emit(db, inst.couple_id, "PARTNER_CONFIRMED", {"snick_id": inst.id})
            db.commit()
        cls._finalize(db, inst, job)

    @classmethod
    def resolve_admin_review(cls, db: Session, inst: models.SnickInstance,
                             approved: bool):
        """Human review resolution for REVIEW_REQUIRED AI results."""
        job = (db.query(models.VerificationJob)
               .filter_by(instance_id=inst.id).first())
        if not job or job.status != "REVIEW":
            return
        job.status = "PASS" if approved else "FAIL"
        job.resolved_at = utcnow()
        db.commit()
        cls._finalize(db, inst, job)

    @classmethod
    def _finalize(cls, db: Session, inst: models.SnickInstance,
                  job: models.VerificationJob):
        d = db.get(models.SnickDefinition, inst.definition_id)
        if job.status == "PASS":
            if inst.state == "VERIFIED":
                return                                # idempotent guard
            inst.state = "VERIFIED"
            inst.completed_at = utcnow()
            db.commit()
            emit(db, inst.couple_id, "VERIFICATION_COMPLETED",
                 {"snick_id": inst.id, "result": "VERIFIED"})
            emit(db, inst.couple_id, "VERIFICATION_PASSED", {"snick_id": inst.id})
            db.commit()
            ProgressionEngine.on_snick_verified(db, inst)
        elif job.status == "REVIEW":
            db.commit()                               # stays VERIFYING; user can retry/ask partner/request review
            emit(db, inst.couple_id, "VERIFICATION_COMPLETED",
                 {"snick_id": inst.id, "result": "REVIEW_REQUIRED"})
            db.commit()
        elif job.status == "FAIL":
            inst.state = "FAILED"
            PersonalizationEngine.record(db, inst.couple_id, d.category, "FAILED")
            PersonalizationEngine.update_pillar(db, inst.couple_id, d.pillar, 0.3)
            db.commit()
            emit(db, inst.couple_id, "VERIFICATION_COMPLETED",
                 {"snick_id": inst.id, "result": "FAILED",
                  "message": LossFramingEngine.failed_message(inst.id)})
            emit(db, inst.couple_id, "VERIFICATION_FAILED", {"snick_id": inst.id})
            db.commit()
