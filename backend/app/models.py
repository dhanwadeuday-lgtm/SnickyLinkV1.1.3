"""SNICKYLINK domain models — normalized schema (rule 19/20).

Core entities: User, Session, Couple, CoupleInvite, SnickDefinition,
SnickInstance, SnickSubmission, VerificationJob, PartnerConfirmation,
XpTransaction, Streak, Milestone/Diamond, PersonalizationProfile/Signal,
Memory, TimelineEvent, ChatMessage, CalendarEvent, Notification,
CommunityPost/Comment/Reaction, AnalyticsEvent, AppEvent (event bus).
"""
import uuid
from datetime import datetime, timezone
from sqlalchemy import (Column, String, Integer, Float, Boolean, DateTime,
                        Text, ForeignKey, UniqueConstraint, Index)
from .database import Base


def uid() -> str:
    return uuid.uuid4().hex


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ───────────────────────── AUTH & IDENTITY ─────────────────────────
class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=uid)
    email = Column(String, unique=True, nullable=False, index=True)
    password_hash = Column(String, nullable=False)
    display_name = Column(String, nullable=False)
    avatar_emoji = Column(String, default="🙂")
    timezone = Column(String, default="UTC")
    leaderboard_opt_in = Column(Boolean, default=True)
    leaderboard_anonymous = Column(Boolean, default=False)
    community_opt_in = Column(Boolean, default=True)
    is_admin = Column(Boolean, default=False)
    suspended = Column(Boolean, default=False)          # moderation
    created_at = Column(DateTime, default=now)


class UserSession(Base):
    __tablename__ = "user_sessions"
    id = Column(String, primary_key=True, default=uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    refresh_token = Column(String, unique=True, nullable=False)
    created_at = Column(DateTime, default=now)
    expires_at = Column(DateTime, nullable=False)
    revoked = Column(Boolean, default=False)


# ───────────────────────── COUPLE ENGINE ─────────────────────────
class Couple(Base):
    __tablename__ = "couples"
    id = Column(String, primary_key=True, default=uid)
    nickname = Column(String, default="")
    anniversary = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=now)


class CoupleMember(Base):
    __tablename__ = "couple_members"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    joined_at = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("user_id", name="uq_one_couple_per_user"),)


class CoupleInvite(Base):
    __tablename__ = "couple_invites"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False)
    code = Column(String, unique=True, nullable=False, index=True)
    created_by = Column(String, ForeignKey("users.id"), nullable=False)
    used = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now)


# ───────────────────────── SNICK ENGINE ─────────────────────────
class SnickDefinition(Base):
    """Snick task library — imported from SNICKS_UPDATED_V.2.1.xlsx (495 tasks)."""
    __tablename__ = "snick_definitions"
    id = Column(String, primary_key=True, default=uid)
    task_code = Column(String, unique=True, nullable=True, index=True)  # D001, W007, MG023...
    title = Column(String, nullable=False)
    description = Column(Text, default="")
    category = Column(String, nullable=False, index=True)   # Communication / Playful & Fun / Wellness Together / ...
    pillar = Column(String, default="Emotional", index=True)  # Communication | Emotional | Efforts | Trust
    frequency = Column(String, default="Daily", index=True)   # Daily | Weekly | Monthly | Challenge
    life_stage = Column(String, default="Universal / All Stages")
    effort_level = Column(String, default="Low (under 2 min)")
    difficulty = Column(Integer, default=1)                  # 1..3 derived from effort
    estimated_minutes = Column(Integer, default=5)
    habit_cue = Column(Text, default="")                     # habit-stack trigger
    craving_hook = Column(Text, default="")                  # why Gen Z wants to do this
    identity_statement = Column(Text, default="")            # the "vote" this casts
    vibe_tags = Column(String, default="")
    verification_type = Column(String, default="PARTNER_CONFIRMATION")  # TEXT | PHOTO_AI | PARTNER_CONFIRMATION
    verification_config = Column(Text, default="{}")         # JSON spec for AI
    xp = Column(Integer, default=5)                          # Base XP from workbook
    streak_bonus_logic = Column(String, default="")
    variable_reward = Column(Boolean, default=False)         # 1-in-6 surprise XP bonus
    is_mystery = Column(Boolean, default=False)
    intimacy_level = Column(Integer, default=1)
    active = Column(Boolean, default=True)
    emoji = Column(String, default="💫")


class PillarScore(Base):
    """EMA pillar scores per couple (workbook 'Pillar Algorithm' section 2)."""
    __tablename__ = "pillar_scores"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False, index=True)
    pillar = Column(String, nullable=False)                  # Communication | Emotional | Efforts | Trust
    score = Column(Float, default=70.0)                      # 0-100 EMA
    streak_days = Column(Integer, default=0)                 # per-pillar consecutive-day streak
    last_day = Column(String, nullable=True)
    __table_args__ = (UniqueConstraint("couple_id", "pillar", name="uq_pillar_per_couple"),)


class SnickInstance(Base):
    """A snick assigned to a couple for a specific day (server authoritative).

    Lifecycle states (spec section 1): LOCKED, UPCOMING, AVAILABLE, STARTED,
    SUBMITTED, VERIFYING, VERIFIED, FAILED, EXPIRED, SKIPPED.
    Each of the 5 daily slots has its own independent 2-hour window
    (slot_number 1..5, scheduled_start/scheduled_end stored in UTC).
    Weekly/monthly cadences use slot_number 0.
    """
    __tablename__ = "snick_instances"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False, index=True)
    definition_id = Column(String, ForeignKey("snick_definitions.id"), nullable=False)
    day = Column(String, nullable=False, index=True)         # YYYY-MM-DD
    state = Column(String, default="UPCOMING")
    slot_number = Column(Integer, default=0)                 # 1..5 daily, 0 = weekly/monthly
    timezone = Column(String, default="UTC")                 # display tz of the couple
    is_mystery = Column(Boolean, default=False)
    revealed = Column(Boolean, default=False)
    window_start = Column(DateTime, nullable=False)          # scheduled_start (UTC)
    window_end = Column(DateTime, nullable=False)            # scheduled_end (UTC)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    __table_args__ = (
        UniqueConstraint("couple_id", "definition_id", "day", name="uq_snick_per_day"),
        Index("ix_snick_couple_day", "couple_id", "day"),
    )


class SnickSubmission(Base):
    __tablename__ = "snick_submissions"
    id = Column(String, primary_key=True, default=uid)
    instance_id = Column(String, ForeignKey("snick_instances.id"), nullable=False)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    text_evidence = Column(Text, default="")
    media_id = Column(String, ForeignKey("media_objects.id"), nullable=True)
    created_at = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("instance_id", name="uq_one_submission"),)


class MediaObject(Base):
    """Secure media (spec section 4): private storage on disk/object-store,
    accessed ONLY via signed temporary URLs. States: UPLOADING, PROCESSING,
    ACTIVE, EXPIRED, DELETED."""
    __tablename__ = "media_objects"
    id = Column(String, primary_key=True, default=uid)
    owner_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=True, index=True)
    purpose = Column(String, default="SNICK_EVIDENCE")   # SNICK_EVIDENCE | CHAT_ATTACHMENT
    mime = Column(String, nullable=False)
    size_bytes = Column(Integer, default=0)
    width = Column(Integer, nullable=True)
    height = Column(Integer, nullable=True)
    storage_key = Column(String, nullable=False)         # relative private path
    state = Column(String, default="ACTIVE")             # UPLOADING/PROCESSING/ACTIVE/EXPIRED/DELETED
    encrypted = Column(Boolean, default=False)           # E2EE chat attachments
    expires_at = Column(DateTime, nullable=True)         # retention / disappearing media
    created_at = Column(DateTime, default=now)


class VerificationJob(Base):
    __tablename__ = "verification_jobs"
    id = Column(String, primary_key=True, default=uid)
    instance_id = Column(String, ForeignKey("snick_instances.id"), nullable=False, unique=True)
    method = Column(String, nullable=False)
    status = Column(String, default="PENDING")     # PENDING/PASS/FAIL/REVIEW
    confidence = Column(Float, nullable=True)
    detail = Column(Text, default="")
    model_version = Column(String, default="")
    created_at = Column(DateTime, default=now)
    resolved_at = Column(DateTime, nullable=True)


class PartnerConfirmation(Base):
    __tablename__ = "partner_confirmations"
    id = Column(String, primary_key=True, default=uid)
    instance_id = Column(String, ForeignKey("snick_instances.id"), nullable=False, unique=True)
    requested_of = Column(String, ForeignKey("users.id"), nullable=False)
    confirmed = Column(Boolean, nullable=True)
    created_at = Column(DateTime, default=now)
    resolved_at = Column(DateTime, nullable=True)


# ───────────── XP / STREAK / LEVEL / MILESTONE / DIAMOND ─────────────
class XpTransaction(Base):
    __tablename__ = "xp_transactions"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False, index=True)
    snick_id = Column(String, nullable=True)
    source = Column(String, default="SNICK")       # SNICK | BONUS | MILESTONE
    base_xp = Column(Integer, default=0)
    bonus_xp = Column(Integer, default=0)
    total_xp = Column(Integer, default=0)
    idempotency_key = Column(String, unique=True, nullable=False)
    created_at = Column(DateTime, default=now)


class Streak(Base):
    __tablename__ = "streaks"
    couple_id = Column(String, ForeignKey("couples.id"), primary_key=True)
    current = Column(Integer, default=0)
    longest = Column(Integer, default=0)
    last_day = Column(String, nullable=True)       # YYYY-MM-DD of last qualifying day


class Diamond(Base):
    """Diamond Vault entry (spec section 9)."""
    __tablename__ = "diamonds"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False, index=True)
    milestone = Column(Integer, nullable=False)
    title = Column(String, default="")
    description = Column(Text, default="")
    rarity = Column(String, default="COMMON")   # COMMON/UNCOMMON/RARE/EPIC/LEGENDARY/MYTHIC
    visual_asset = Column(String, default="💎")
    memory_id = Column(String, nullable=True)
    unlocked_at = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("couple_id", "milestone", name="uq_diamond_once"),)


# ───────────── PERSONALIZATION ─────────────
class PersonalizationSignal(Base):
    __tablename__ = "personalization_signals"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False, index=True)
    category = Column(String, nullable=False)
    signal = Column(String, nullable=False)        # COMPLETED / FAILED / SKIPPED / EXPIRED
    created_at = Column(DateTime, default=now)


# ───────────── MEMORY / TIMELINE ─────────────
class Memory(Base):
    __tablename__ = "memories"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False, index=True)
    title = Column(String, nullable=False)
    note = Column(Text, default="")
    emoji = Column(String, default="📸")
    source = Column(String, default="SNICK")       # SNICK | MILESTONE | MANUAL
    created_at = Column(DateTime, default=now)


class TimelineEvent(Base):
    __tablename__ = "timeline_events"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)          # SNICK_VERIFIED / MILESTONE / DIAMOND / MEMORY / PAIRED / LEVEL_UP
    title = Column(String, nullable=False)
    detail = Column(Text, default="")
    created_at = Column(DateTime, default=now)


# ───────────── CHAT (E2EE) ─────────────
class DeviceKey(Base):
    """Public E2EE key per user device (X25519 public key, base64).
    Private keys never leave the device. Server stores public keys only."""
    __tablename__ = "device_keys"
    id = Column(String, primary_key=True, default=uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    device_id = Column(String, nullable=False)
    public_key = Column(Text, nullable=False)          # base64 X25519 public key
    algorithm = Column(String, default="x25519-hkdf-aes256gcm")
    created_at = Column(DateTime, default=now)
    revoked = Column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("user_id", "device_id", name="uq_device_key"),)


class ChatMessage(Base):
    """E2EE-capable chat. When is_encrypted=True, `body` holds the ciphertext
    envelope (base64 nonce+ct produced on-device); the server cannot decrypt.
    Plaintext mode remains only for legacy messages created before key setup."""
    __tablename__ = "chat_messages"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False, index=True)
    sender_id = Column(String, ForeignKey("users.id"), nullable=False)
    body = Column(Text, nullable=False)                # plaintext OR ciphertext envelope
    is_encrypted = Column(Boolean, default=False)
    sender_public_key = Column(Text, default="")       # sender ephemeral/static pub key
    media_id = Column(String, nullable=True)           # encrypted attachment
    read = Column(Boolean, default=False)
    expires_at = Column(DateTime, nullable=True)       # disappearing messages
    created_at = Column(DateTime, default=now, index=True)




class BackgroundJob(Base):
    """Durable async job queue. Redis may accelerate dispatch in production;
    this table remains the source of truth so jobs survive process restarts."""
    __tablename__ = "background_jobs"
    id = Column(String, primary_key=True, default=uid)
    kind = Column(String, nullable=False, index=True)
    payload = Column(Text, default="{}")
    status = Column(String, default="PENDING", index=True)  # PENDING/RUNNING/DONE/FAILED
    attempts = Column(Integer, default=0)
    max_attempts = Column(Integer, default=5)
    available_at = Column(DateTime, default=now, index=True)
    locked_at = Column(DateTime, nullable=True)
    last_error = Column(Text, default="")
    created_at = Column(DateTime, default=now)
    completed_at = Column(DateTime, nullable=True)

# ───────────── CALENDAR ─────────────
class CalendarEvent(Base):
    __tablename__ = "calendar_events"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False, index=True)
    title = Column(String, nullable=False)
    day = Column(String, nullable=False)           # YYYY-MM-DD
    created_at = Column(DateTime, default=now)


# ───────────── NOTIFICATIONS ─────────────
class Notification(Base):
    __tablename__ = "notifications"
    id = Column(String, primary_key=True, default=uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    kind = Column(String, nullable=False)
    title = Column(String, nullable=False)
    body = Column(Text, default="")
    read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=now, index=True)


class NotificationPreference(Base):
    """Per-user notification preferences + quiet hours (spec section 14)."""
    __tablename__ = "notification_preferences"
    user_id = Column(String, ForeignKey("users.id"), primary_key=True)
    snick_available = Column(Boolean, default=True)
    snick_ending_soon = Column(Boolean, default=True)
    partner_activity = Column(Boolean, default=True)
    confirmations = Column(Boolean, default=True)
    milestones = Column(Boolean, default=True)
    messages = Column(Boolean, default=True)
    quiet_start_hour = Column(Integer, nullable=True)   # local hour 0-23
    quiet_end_hour = Column(Integer, nullable=True)


class PushToken(Base):
    """Device push registration (FCM/APNs token). The push worker drains the
    notification queue to the provider; in the sandbox delivery is in-app."""
    __tablename__ = "push_tokens"
    id = Column(String, primary_key=True, default=uid)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    platform = Column(String, default="android")        # android | ios | web
    token = Column(String, nullable=False)
    created_at = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("user_id", "token", name="uq_push_token"),)


# ───────────── COMMUNITY ─────────────
class CommunityPost(Base):
    __tablename__ = "community_posts"
    id = Column(String, primary_key=True, default=uid)
    couple_id = Column(String, ForeignKey("couples.id"), nullable=False)
    author_id = Column(String, ForeignKey("users.id"), nullable=False)
    body = Column(Text, nullable=False)
    likes = Column(Integer, default=0)
    hidden = Column(Boolean, default=False)             # moderation
    report_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=now, index=True)


class ContentReport(Base):
    """User reports for community moderation (spec section 13)."""
    __tablename__ = "content_reports"
    id = Column(String, primary_key=True, default=uid)
    target_type = Column(String, nullable=False)        # POST | COMMENT
    target_id = Column(String, nullable=False, index=True)
    reporter_id = Column(String, ForeignKey("users.id"), nullable=False)
    reason = Column(String, default="")
    status = Column(String, default="OPEN")             # OPEN | REVIEWED | DISMISSED
    created_at = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("target_type", "target_id", "reporter_id",
                                       name="uq_report_once"),)


class UserBlock(Base):
    __tablename__ = "user_blocks"
    id = Column(String, primary_key=True, default=uid)
    blocker_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    blocked_id = Column(String, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, default=now)
    __table_args__ = (UniqueConstraint("blocker_id", "blocked_id", name="uq_block_once"),)


class PostComment(Base):
    __tablename__ = "post_comments"
    id = Column(String, primary_key=True, default=uid)
    post_id = Column(String, ForeignKey("community_posts.id"), nullable=False, index=True)
    author_id = Column(String, ForeignKey("users.id"), nullable=False)
    body = Column(Text, nullable=False)
    created_at = Column(DateTime, default=now)


class PostReaction(Base):
    __tablename__ = "post_reactions"
    id = Column(String, primary_key=True, default=uid)
    post_id = Column(String, ForeignKey("community_posts.id"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False)
    __table_args__ = (UniqueConstraint("post_id", "user_id", name="uq_reaction_once"),)


# ───────────── EVENTS / ANALYTICS ─────────────
class AppEvent(Base):
    """Semantic event bus (rule 6). Clients poll /events/since for realtime."""
    __tablename__ = "app_events"
    seq = Column(Integer, primary_key=True, autoincrement=True)
    couple_id = Column(String, index=True)
    kind = Column(String, nullable=False)          # SNICK_VERIFIED, XP_AWARDED, LEVEL_UP...
    payload = Column(Text, default="{}")
    created_at = Column(DateTime, default=now)


class AnalyticsEvent(Base):
    __tablename__ = "analytics_events"
    id = Column(String, primary_key=True, default=uid)
    user_id = Column(String, nullable=True)
    kind = Column(String, nullable=False, index=True)
    created_at = Column(DateTime, default=now)


class AdminAudit(Base):
    """Audit trail for all admin actions (spec section 16)."""
    __tablename__ = "admin_audits"
    id = Column(String, primary_key=True, default=uid)
    admin_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    action = Column(String, nullable=False)
    target = Column(String, default="")
    detail = Column(Text, default="")
    created_at = Column(DateTime, default=now)


class SchemaMigration(Base):
    """Lightweight migration ledger (see migrations.py)."""
    __tablename__ = "schema_migrations"
    version = Column(String, primary_key=True)
    applied_at = Column(DateTime, default=now)
