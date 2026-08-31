"""SNICKYLINK FastAPI backend — modular monolith.

REST API with consistent envelope: {"success": true, "data": {...}}.
Realtime: authenticated WebSocket at /ws (primary) with the persisted
event bus (GET /events/since/{seq}) as reconnect gap-fill/fallback.
Security: rate limiting, secure headers, production config guards.
"""
import asyncio
import contextlib
import json
import secrets
import string
import uuid
from datetime import timedelta
from fastapi import (FastAPI, Depends, HTTPException, UploadFile, File, Form,
                     Request, Response, WebSocket)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, field_validator
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db, engine, Base, SessionLocal
from . import models
from .migrations import run_migrations
from .security import (hash_password, verify_password, create_access_token,
                       create_refresh_token, decode_token, get_current_user,
                       get_couple_for, require_couple, get_partner)
from .engines import (SnickEngine, VerificationEngine, ProgressionEngine,
                      PersonalizationEngine, LossFramingEngine, emit, notify,
                      track, utcnow, today_str, PILLARS, CATEGORY_EMOJI)
from . import media as media_svc
from .realtime import websocket_endpoint, manager as ws_manager
from .ratelimit import check_rate_limit
from . import workers

Base.metadata.create_all(bind=engine)
run_migrations()


@contextlib.asynccontextmanager
async def lifespan(app_: FastAPI):
    ws_manager.register_loop()
    task = asyncio.create_task(workers.worker_loop())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


app = FastAPI(title=settings.APP_NAME, version=settings.VERSION,
              lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.CORS_ORIGINS,
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    # rate limiting (429 with envelope)
    try:
        check_rate_limit(request)
    except HTTPException as exc:
        return JSONResponse(status_code=exc.status_code, content={
            "success": False,
            "error": {"code": "429", "message": exc.detail},
            "request_id": uuid.uuid4().hex[:12]})
    response: Response = await call_next(request)
    # secure headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "camera=(), microphone=()"
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = \
            "max-age=63072000; includeSubDomains"
    return response


def ok(data):
    return {"success": True, "data": data, "request_id": uuid.uuid4().hex[:12]}


@app.exception_handler(HTTPException)
async def http_exc(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={
        "success": False,
        "error": {"code": str(exc.status_code), "message": exc.detail},
        "request_id": uuid.uuid4().hex[:12]})


def audit(db: Session, admin: models.User, action: str, target: str = "",
          detail: str = ""):
    db.add(models.AdminAudit(admin_id=admin.id, action=action,
                             target=target, detail=detail))


def require_admin(user: models.User):
    if not user.is_admin:
        raise HTTPException(403, "Admin only")


# ═══════════════════════ REALTIME (WebSocket) ═══════════════════════
@app.websocket("/ws")
async def ws_route(websocket: WebSocket):
    await websocket_endpoint(websocket)


# ═══════════════════════ AUTH ═══════════════════════
class RegisterIn(BaseModel):
    email: EmailStr
    password: str
    display_name: str
    timezone: str = "UTC"

    @field_validator("password")
    @classmethod
    def pw_len(cls, v):
        if len(v) < 6:
            raise ValueError("Password must be at least 6 characters")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str


def _user_payload(u: models.User, db: Session) -> dict:
    couple = get_couple_for(u, db)
    partner = get_partner(u, couple, db) if couple else None
    return {"id": u.id, "email": u.email, "display_name": u.display_name,
            "avatar_emoji": u.avatar_emoji, "is_admin": u.is_admin,
            "timezone": u.timezone,
            "leaderboard_opt_in": u.leaderboard_opt_in,
            "leaderboard_anonymous": u.leaderboard_anonymous,
            "community_opt_in": u.community_opt_in,
            "couple_id": couple.id if couple else None,
            "couple_nickname": couple.nickname if couple else None,
            "partner_name": partner.display_name if partner else None,
            "partner_emoji": partner.avatar_emoji if partner else None,
            "partner_id": partner.id if partner else None}


def _issue_tokens(u: models.User, db: Session) -> dict:
    refresh = create_refresh_token(u.id)
    db.add(models.UserSession(
        user_id=u.id, refresh_token=refresh,
        expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_DAYS)))
    db.commit()
    return {"access_token": create_access_token(u.id),
            "refresh_token": refresh, "user": _user_payload(u, db)}


@app.post("/auth/register")
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.query(models.User).filter_by(email=body.email.lower()).first():
        raise HTTPException(409, "An account with this email already exists")
    u = models.User(email=body.email.lower(),
                    password_hash=hash_password(body.password),
                    display_name=body.display_name.strip() or "User",
                    timezone=body.timezone or "UTC")
    db.add(u)
    db.commit()
    track(db, u.id, "USER_REGISTERED")
    db.commit()
    return ok(_issue_tokens(u, db))


@app.post("/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.query(models.User).filter_by(email=body.email.lower()).first()
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Invalid email or password")
    if u.suspended:
        raise HTTPException(403, "This account is suspended")
    track(db, u.id, "USER_LOGGED_IN")
    db.commit()
    return ok(_issue_tokens(u, db))


class RefreshIn(BaseModel):
    refresh_token: str


@app.post("/auth/refresh")
def refresh(body: RefreshIn, db: Session = Depends(get_db)):
    payload = decode_token(body.refresh_token)
    if payload.get("typ") != "refresh":
        raise HTTPException(401, "Wrong token type")
    sess = (db.query(models.UserSession)
            .filter_by(refresh_token=body.refresh_token, revoked=False).first())
    if not sess or sess.expires_at < utcnow():
        raise HTTPException(401, "Session revoked or expired")
    u = db.get(models.User, payload["sub"])
    if not u or u.suspended:
        raise HTTPException(401, "Account unavailable")
    # Rotate refresh tokens on every use: a replayed refresh token becomes invalid.
    sess.revoked = True
    new_refresh = create_refresh_token(u.id)
    db.add(models.UserSession(
        user_id=u.id, refresh_token=new_refresh,
        expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_DAYS)))
    db.commit()
    return ok({"access_token": create_access_token(u.id),
               "refresh_token": new_refresh})


@app.post("/auth/logout")
def logout(body: RefreshIn, db: Session = Depends(get_db)):
    sess = (db.query(models.UserSession)
            .filter_by(refresh_token=body.refresh_token).first())
    if sess:
        sess.revoked = True
        db.commit()
    return ok({"logged_out": True})


@app.post("/auth/logout_all")
def logout_all(user: models.User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    """Session revocation across all devices (spec section 18)."""
    (db.query(models.UserSession).filter_by(user_id=user.id)
     .update({"revoked": True}))
    db.commit()
    return ok({"revoked_all": True})


@app.get("/users/me")
def me(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return ok(_user_payload(user, db))


class SettingsIn(BaseModel):
    leaderboard_opt_in: bool | None = None
    leaderboard_anonymous: bool | None = None
    community_opt_in: bool | None = None
    display_name: str | None = None
    avatar_emoji: str | None = None
    timezone: str | None = None


@app.patch("/users/me/settings")
def update_settings(body: SettingsIn, user: models.User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if body.leaderboard_opt_in is not None:
        user.leaderboard_opt_in = body.leaderboard_opt_in
    if body.leaderboard_anonymous is not None:
        user.leaderboard_anonymous = body.leaderboard_anonymous
    if body.community_opt_in is not None:
        user.community_opt_in = body.community_opt_in
    if body.display_name:
        user.display_name = body.display_name.strip()[:40]
    if body.avatar_emoji:
        user.avatar_emoji = body.avatar_emoji[:8]
    if body.timezone:
        user.timezone = body.timezone[:64]
    db.commit()
    payload = _user_payload(user, db)
    return ok(payload)


@app.get("/users/me/export")
def export_my_data(user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """GDPR-style data export (spec section 18). E2EE ciphertext is included
    as-is — the server cannot decrypt it."""
    couple = get_couple_for(user, db)
    data = {"user": _user_payload(user, db),
            "notifications": [], "memories": [], "timeline": [], "xp": []}
    rows = db.query(models.Notification).filter_by(user_id=user.id).all()
    data["notifications"] = [{"kind": n.kind, "title": n.title,
                              "created_at": n.created_at.isoformat()} for n in rows]
    if couple:
        for m in db.query(models.Memory).filter_by(couple_id=couple.id).all():
            data["memories"].append({"title": m.title, "note": m.note,
                                     "created_at": m.created_at.isoformat()})
        for t in db.query(models.TimelineEvent).filter_by(couple_id=couple.id).all():
            data["timeline"].append({"kind": t.kind, "title": t.title,
                                     "created_at": t.created_at.isoformat()})
        for x in db.query(models.XpTransaction).filter_by(couple_id=couple.id).all():
            data["xp"].append({"source": x.source, "total_xp": x.total_xp,
                               "created_at": x.created_at.isoformat()})
    return ok(data)


class DeleteAccountIn(BaseModel):
    password: str


@app.post("/users/me/delete")
def delete_account(body: DeleteAccountIn,
                   user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Account deletion (spec section 18): revokes sessions, removes personal
    data, media and couple membership."""
    if not verify_password(body.password, user.password_hash):
        raise HTTPException(403, "Password incorrect")
    uid_ = user.id
    couple = get_couple_for(user, db)
    (db.query(models.UserSession).filter_by(user_id=uid_)
     .update({"revoked": True}))
    for mo in db.query(models.MediaObject).filter_by(owner_id=uid_).all():
        mo.expires_at = utcnow()          # retention worker removes bytes
    db.query(models.Notification).filter_by(user_id=uid_).delete()
    db.query(models.DeviceKey).filter_by(user_id=uid_).delete()
    db.query(models.PushToken).filter_by(user_id=uid_).delete()
    db.query(models.CoupleMember).filter_by(user_id=uid_).delete()
    if couple:
        db.query(models.ChatMessage).filter_by(
            couple_id=couple.id, sender_id=uid_).delete()
        partner = get_partner(user, couple, db)
        if partner:
            notify(db, partner.id, "PARTNER_ACTIVITY",
                   "Your partner left SnickyLink",
                   "Their account was deleted. Your memories remain yours.")
    user.email = f"deleted-{uid_}@deleted.local"
    user.display_name = "Deleted user"
    user.password_hash = hash_password(secrets.token_hex(24))
    user.suspended = True
    track(db, uid_, "ACCOUNT_DELETED")
    db.commit()
    return ok({"deleted": True})


# ═══════════════════════ COUPLE ═══════════════════════
class CreateCoupleIn(BaseModel):
    nickname: str = ""


@app.post("/couples")
def create_couple(body: CreateCoupleIn, user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    if get_couple_for(user, db):
        raise HTTPException(409, "You are already in a couple")
    couple = models.Couple(nickname=body.nickname or f"{user.display_name} & You")
    db.add(couple)
    db.flush()
    db.add(models.CoupleMember(couple_id=couple.id, user_id=user.id))
    code = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
    db.add(models.CoupleInvite(couple_id=couple.id, code=code, created_by=user.id))
    db.commit()
    track(db, user.id, "COUPLE_CREATED")
    db.commit()
    return ok({"couple_id": couple.id, "invite_code": code})


@app.get("/couples/invite")
def my_invite(user: models.User = Depends(get_current_user), db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    inv = (db.query(models.CoupleInvite)
           .filter_by(couple_id=couple.id, used=False).first())
    if not inv:
        code = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
        inv = models.CoupleInvite(couple_id=couple.id, code=code, created_by=user.id)
        db.add(inv)
        db.commit()
    members = db.query(models.CoupleMember).filter_by(couple_id=couple.id).count()
    return ok({"invite_code": inv.code, "paired": members >= 2})


class AcceptIn(BaseModel):
    code: str


@app.post("/couples/accept")
def accept_invite(body: AcceptIn, user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    if get_couple_for(user, db):
        raise HTTPException(409, "You are already in a couple")
    inv = (db.query(models.CoupleInvite)
           .filter_by(code=body.code.strip().upper(), used=False).first())
    if not inv:
        raise HTTPException(404, "Invalid or used invite code")
    if inv.created_by == user.id:
        raise HTTPException(400, "You cannot accept your own invite")
    db.add(models.CoupleMember(couple_id=inv.couple_id, user_id=user.id))
    inv.used = True
    couple = db.get(models.Couple, inv.couple_id)
    creator = db.get(models.User, inv.created_by)
    couple.nickname = f"{creator.display_name} & {user.display_name}"
    db.add(models.TimelineEvent(couple_id=couple.id, kind="PAIRED",
                                title="You got paired! 💚",
                                detail="Your journey together begins."))
    emit(db, couple.id, "COUPLE_PAIRED", {"nickname": couple.nickname})
    notify(db, inv.created_by, "COUPLE_PAIRED", "You're paired! 💚",
           f"{user.display_name} accepted your invite. Let the Snicks begin!")
    track(db, user.id, "COUPLE_PAIRED")
    db.commit()
    return ok({"couple_id": couple.id, "nickname": couple.nickname,
               "partner_name": creator.display_name})


# ═══════════════════════ SNICKS ═══════════════════════
@app.get("/snicks/today")
def snicks_today(user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    daily = SnickEngine.generate_daily(db, couple.id)
    SnickEngine.refresh_states(db, couple.id)
    weekly = SnickEngine.generate_weekly(db, couple.id)
    monthly = SnickEngine.generate_monthly(db, couple.id)
    # re-read daily after state refresh
    daily = sorted(
        db.query(models.SnickInstance)
        .filter(models.SnickInstance.couple_id == couple.id,
                models.SnickInstance.day == today_str(),
                models.SnickInstance.slot_number > 0).all(),
        key=lambda i: i.slot_number)
    return ok({"day": today_str(),
               "snicks": [SnickEngine.serialize(db, i) for i in daily],
               "weekly": [SnickEngine.serialize(db, i) for i in weekly],
               "monthly": [SnickEngine.serialize(db, i) for i in monthly]})


@app.get("/snicks/categories")
def snick_categories():
    return ok({"categories": [{"name": c, "emoji": e}
                              for c, e in CATEGORY_EMOJI.items()]})


def _get_instance(db: Session, couple_id: str, snick_id: str) -> models.SnickInstance:
    inst = db.get(models.SnickInstance, snick_id)
    if not inst or inst.couple_id != couple_id:
        raise HTTPException(404, "Snick not found")
    return inst


@app.get("/snicks/{snick_id}")
def snick_detail(snick_id: str, user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    SnickEngine.refresh_states(db, couple.id)
    inst = _get_instance(db, couple.id, snick_id)
    return ok(SnickEngine.serialize(db, inst))


@app.post("/snicks/{snick_id}/reveal")
def reveal_mystery(snick_id: str, user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    inst = _get_instance(db, couple.id, snick_id)
    if inst.is_mystery and not inst.revealed:
        inst.revealed = True
        emit(db, couple.id, "MYSTERY_REVEALED", {"snick_id": inst.id})
        track(db, user.id, "MYSTERY_REVEALED")
        db.commit()
    return ok(SnickEngine.serialize(db, inst))


@app.post("/snicks/{snick_id}/start")
def start_snick(snick_id: str, user: models.User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    SnickEngine.refresh_states(db, couple.id)
    inst = _get_instance(db, couple.id, snick_id)
    if inst.state == "EXPIRED":
        raise HTTPException(410, LossFramingEngine.expired_message(
            db, couple.id, inst.id))
    if inst.state == "UPCOMING":
        raise HTTPException(409, "This Snick's window hasn't opened yet")
    if inst.state == "AVAILABLE":
        inst.state = "STARTED"
        inst.started_at = utcnow()
        emit(db, couple.id, "SNICK_STARTED", {"snick_id": inst.id})
        track(db, user.id, "SNICK_STARTED")
        db.commit()
    return ok(SnickEngine.serialize(db, inst))


@app.post("/snicks/{snick_id}/skip")
def skip_snick(snick_id: str, user: models.User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    inst = _get_instance(db, couple.id, snick_id)
    if inst.state in ("UPCOMING", "AVAILABLE", "STARTED"):
        inst.state = "SKIPPED"
        d = db.get(models.SnickDefinition, inst.definition_id)
        PersonalizationEngine.record(db, couple.id, d.category, "SKIPPED")
        db.commit()
    return ok(SnickEngine.serialize(db, inst))


@app.post("/snicks/{snick_id}/submit")
async def submit_snick(snick_id: str, text: str = Form(default=""),
                       photo: UploadFile | None = File(default=None),
                       user: models.User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    SnickEngine.refresh_states(db, couple.id)
    inst = _get_instance(db, couple.id, snick_id)
    if inst.state == "VERIFIED":
        return ok(SnickEngine.serialize(db, inst))    # idempotent — no dup XP
    if inst.state == "EXPIRED":
        raise HTTPException(410, LossFramingEngine.expired_message(
            db, couple.id, inst.id))
    if inst.state == "UPCOMING":
        raise HTTPException(409, "This Snick's window hasn't opened yet")
    if inst.state not in ("AVAILABLE", "STARTED", "FAILED"):
        raise HTTPException(409, f"Snick is {inst.state}")

    image_bytes = None
    image_mime = ""
    media_obj = None
    if photo is not None:
        image_bytes = await photo.read()
        image_mime = photo.content_type or ""
        try:
            # secure media pipeline: validate → private storage
            media_obj = media_svc.store_media(
                db, user.id, couple.id, image_bytes, image_mime,
                purpose="SNICK_EVIDENCE")
            image_mime = media_obj.mime
        except ValueError as e:
            raise HTTPException(415, str(e))

    sub = db.query(models.SnickSubmission).filter_by(instance_id=inst.id).first()
    if sub:
        sub.text_evidence = text
        sub.created_at = utcnow()
        if media_obj:
            sub.media_id = media_obj.id
    else:
        db.add(models.SnickSubmission(instance_id=inst.id, user_id=user.id,
                                      text_evidence=text,
                                      media_id=media_obj.id if media_obj else None))
    inst.state = "SUBMITTED"
    db.commit()
    emit(db, couple.id, "SNICK_SUBMITTED", {"snick_id": inst.id})
    track(db, user.id, "SNICK_SUBMITTED")
    db.commit()

    partner = get_partner(user, couple, db)
    old_job = db.query(models.VerificationJob).filter_by(instance_id=inst.id).first()
    if old_job and old_job.status == "FAIL":
        db.delete(old_job)
        db.commit()
        old_job = None
    if not old_job:
        VerificationEngine.process_submission(
            db, inst, user, text, image_bytes, image_mime,
            partner.id if partner else None,
            media_obj.id if media_obj else None)
    return ok(SnickEngine.serialize(db, inst))


@app.get("/snicks/{snick_id}/verification")
def verification_status(snick_id: str, user: models.User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    inst = _get_instance(db, couple.id, snick_id)
    job = db.query(models.VerificationJob).filter_by(instance_id=inst.id).first()
    v = None
    if job:
        # AI reasoning/criteria stay internal — user sees status only
        v = {"status": job.status, "confidence": job.confidence,
             "method": job.method,
             "can_retry": job.status in ("FAIL", "REVIEW"),
             "can_ask_partner": job.status == "REVIEW",
             "can_request_review": job.status == "REVIEW"}
    return ok({"snick": SnickEngine.serialize(db, inst), "verification": v})


@app.post("/snicks/{snick_id}/ask_partner")
def ask_partner_instead(snick_id: str,
                        user: models.User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    """Uncertain AI result → fall back to partner confirmation (spec §3)."""
    couple = require_couple(user, db)
    inst = _get_instance(db, couple.id, snick_id)
    job = db.query(models.VerificationJob).filter_by(instance_id=inst.id).first()
    if not job or job.status != "REVIEW":
        raise HTTPException(409, "This Snick is not awaiting review")
    partner = get_partner(user, couple, db)
    if not partner:
        raise HTTPException(409, "No partner available")
    existing = (db.query(models.PartnerConfirmation)
                .filter_by(instance_id=inst.id).first())
    if not existing:
        db.add(models.PartnerConfirmation(instance_id=inst.id,
                                          requested_of=partner.id))
    job.method = "PARTNER_CONFIRMATION"
    job.status = "PENDING"
    d = db.get(models.SnickDefinition, inst.definition_id)
    notify(db, partner.id, "PARTNER_CONFIRMATION", "Confirm your Snick 💚",
           f"Your partner asks you to confirm “{d.title}”")
    emit(db, couple.id, "PARTNER_CONFIRMATION_REQUIRED", {"snick_id": inst.id})
    db.commit()
    return ok(SnickEngine.serialize(db, inst))


@app.post("/snicks/{snick_id}/request_review")
def request_human_review(snick_id: str,
                         user: models.User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    inst = _get_instance(db, couple.id, snick_id)
    job = db.query(models.VerificationJob).filter_by(instance_id=inst.id).first()
    if not job or job.status != "REVIEW":
        raise HTTPException(409, "This Snick is not awaiting review")
    emit(db, couple.id, "REVIEW_REQUESTED", {"snick_id": inst.id})
    db.commit()
    return ok({"requested": True})


class ConfirmIn(BaseModel):
    confirmed: bool


@app.post("/snicks/{snick_id}/confirm")
def confirm_snick(snick_id: str, body: ConfirmIn,
                  user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    inst = _get_instance(db, couple.id, snick_id)
    conf = db.query(models.PartnerConfirmation).filter_by(instance_id=inst.id).first()
    if not conf:
        raise HTTPException(404, "No confirmation pending")
    if conf.requested_of != user.id:
        raise HTTPException(403, "This confirmation is for your partner")
    VerificationEngine.resolve_partner_confirmation(db, inst, body.confirmed)
    track(db, user.id, "PARTNER_CONFIRMED" if body.confirmed else "PARTNER_REJECTED")
    db.commit()
    return ok(SnickEngine.serialize(db, inst))


@app.get("/snicks/pending/confirmations")
def pending_confirmations(user: models.User = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    rows = (db.query(models.PartnerConfirmation)
            .filter_by(requested_of=user.id, confirmed=None).all())
    out = []
    for c in rows:
        inst = db.get(models.SnickInstance, c.instance_id)
        if inst and inst.couple_id == couple.id:
            out.append(SnickEngine.serialize(db, inst))
    return ok({"pending": out})


# ═══════════════════════ SECURE MEDIA ═══════════════════════
@app.get("/media/{media_id}")
def get_media(media_id: str, exp: str = "", sig: str = ""):
    """Private media access — ONLY through signed expiring URLs."""
    if not media_svc.verify_media_sig(media_id, exp, sig):
        raise HTTPException(403, "Invalid or expired media link")
    db = SessionLocal()
    try:
        m = db.get(models.MediaObject, media_id)
        if not m or m.state != "ACTIVE":
            raise HTTPException(404, "Media not found")
        data = media_svc.read_media(m)
        if data is None:
            raise HTTPException(404, "Media not found")
        return Response(content=data, media_type=m.mime,
                        headers={"Cache-Control": "private, max-age=60"})
    finally:
        db.close()


@app.get("/media/{media_id}/link")
def get_media_link(media_id: str, user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    m = db.get(models.MediaObject, media_id)
    if not m or m.state != "ACTIVE":
        raise HTTPException(404, "Media not found")
    couple = get_couple_for(user, db)
    if m.owner_id != user.id and (not couple or m.couple_id != couple.id):
        raise HTTPException(403, "Not your media")
    return ok({"url": media_svc.sign_media_url(m.id),
               "expires_in": settings.MEDIA_URL_TTL_SECONDS})


# ═══════════════════════ PROGRESSION ═══════════════════════
@app.get("/couples/me/progression")
def progression(user: models.User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    xp = ProgressionEngine.total_xp(db, couple.id)
    level = ProgressionEngine.level_for(xp)
    streak = db.get(models.Streak, couple.id)
    completed = (db.query(models.SnickInstance)
                 .filter_by(couple_id=couple.id, state="VERIFIED").count())
    failed = (db.query(models.SnickInstance)
              .filter(models.SnickInstance.couple_id == couple.id,
                      models.SnickInstance.state.in_(["FAILED", "EXPIRED"])).count())
    diamonds = db.query(models.Diamond).filter_by(couple_id=couple.id).count()
    total = completed + failed
    scores = PersonalizationEngine.get_scores(db, couple.id)
    pillars_pct = {p: round(scores[p].score) for p in PILLARS}
    pillar_streaks = {p: scores[p].streak_days for p in PILLARS}
    days_together = 0
    if couple.created_at:
        days_together = max(1, (utcnow() - couple.created_at).days + 1)
    next_m = next((m for m in settings.MILESTONES if completed < m), None)
    return ok({"xp": xp, "level": level,
               "streak": {"current": streak.current if streak else 0,
                          "longest": streak.longest if streak else 0},
               "snicks_completed": completed, "snicks_failed": failed,
               "completion_rate": round(completed / total * 100) if total else 0,
               "diamonds": diamonds, "next_milestone": next_m,
               "pillars": pillars_pct, "pillar_streaks": pillar_streaks,
               "days_together": days_together,
               "couple_nickname": couple.nickname,
               "pillar_weights": {k: round(v, 1) for k, v in
                                  PersonalizationEngine.pillar_weights(db, couple.id).items()}})


@app.get("/couples/me/diamonds")
def diamond_vault(user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """Diamond Vault (spec section 9) + upcoming milestones."""
    couple = require_couple(user, db)
    rows = (db.query(models.Diamond).filter_by(couple_id=couple.id)
            .order_by(models.Diamond.milestone.asc()).all())
    completed = (db.query(models.SnickInstance)
                 .filter_by(couple_id=couple.id, state="VERIFIED").count())
    unlocked = [{"id": d.id, "milestone": d.milestone, "title": d.title,
                 "description": d.description, "rarity": d.rarity,
                 "visual_asset": d.visual_asset, "memory_id": d.memory_id,
                 "unlocked_at": d.unlocked_at.isoformat() + "Z"} for d in rows]
    have = {d.milestone for d in rows}
    upcoming = []
    for m in settings.MILESTONES:
        if m not in have:
            title, desc, rarity = settings.MILESTONE_META.get(
                m, (f"{m} Snicks", "", "RARE"))
            upcoming.append({"milestone": m, "title": title, "rarity": rarity,
                             "remaining": max(0, m - completed)})
    return ok({"unlocked": unlocked, "upcoming": upcoming,
               "snicks_completed": completed})


@app.get("/couples/me/memories")
def memories(user: models.User = Depends(get_current_user),
             db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    rows = (db.query(models.Memory).filter_by(couple_id=couple.id)
            .order_by(models.Memory.created_at.desc()).limit(100).all())
    return ok({"memories": [{"id": m.id, "title": m.title, "note": m.note,
                             "emoji": m.emoji, "source": m.source,
                             "created_at": m.created_at.isoformat() + "Z"}
                            for m in rows]})


class MemoryIn(BaseModel):
    title: str
    note: str = ""
    emoji: str = "📸"


@app.post("/couples/me/memories")
def add_memory(body: MemoryIn, user: models.User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    m = models.Memory(couple_id=couple.id, title=body.title, note=body.note,
                      emoji=body.emoji, source="MANUAL")
    db.add(m)
    emit(db, couple.id, "MEMORY_CREATED", {"title": body.title})
    db.commit()
    return ok({"id": m.id})


@app.get("/couples/me/story")
def our_story(user: models.User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    rows = (db.query(models.TimelineEvent).filter_by(couple_id=couple.id)
            .order_by(models.TimelineEvent.created_at.desc()).limit(100).all())
    return ok({"timeline": [{"id": t.id, "kind": t.kind, "title": t.title,
                             "detail": t.detail,
                             "created_at": t.created_at.isoformat() + "Z"}
                            for t in rows]})


@app.get("/couples/me/story_card")
def story_card(user: models.User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    """Shareable Story Card data (spec section 12): couple name, Snicks, XP,
    streak, diamonds, milestones, latest memories — rendered by the client
    into premium templates for export/share."""
    couple = require_couple(user, db)
    xp = ProgressionEngine.total_xp(db, couple.id)
    level = ProgressionEngine.level_for(xp)
    streak = db.get(models.Streak, couple.id)
    completed = (db.query(models.SnickInstance)
                 .filter_by(couple_id=couple.id, state="VERIFIED").count())
    diamonds = (db.query(models.Diamond).filter_by(couple_id=couple.id)
                .order_by(models.Diamond.milestone.desc()).all())
    mems = (db.query(models.Memory).filter_by(couple_id=couple.id)
            .order_by(models.Memory.created_at.desc()).limit(3).all())
    days_together = max(1, (utcnow() - couple.created_at).days + 1) \
        if couple.created_at else 1
    return ok({
        "couple_name": couple.nickname,
        "level": level["name"],
        "xp": xp,
        "snicks_completed": completed,
        "streak": streak.current if streak else 0,
        "longest_streak": streak.longest if streak else 0,
        "days_together": days_together,
        "diamonds": [{"title": d.title, "milestone": d.milestone,
                      "rarity": d.rarity} for d in diamonds[:3]],
        "recent_memories": [{"title": m.title, "emoji": m.emoji} for m in mems],
        "templates": ["classic", "botanical", "midnight"],
    })


# ═══════════════════════ E2EE CHAT ═══════════════════════
class DeviceKeyIn(BaseModel):
    device_id: str
    public_key: str
    algorithm: str = "x25519-hkdf-aes256gcm"


@app.post("/chat/keys")
def register_device_key(body: DeviceKeyIn,
                        user: models.User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    """Register/rotate this device's X25519 public key. Private keys never
    leave the device (spec section 6)."""
    existing = (db.query(models.DeviceKey)
                .filter_by(user_id=user.id, device_id=body.device_id).first())
    if existing:
        existing.public_key = body.public_key
        existing.algorithm = body.algorithm
        existing.revoked = False
    else:
        db.add(models.DeviceKey(user_id=user.id, device_id=body.device_id,
                                public_key=body.public_key,
                                algorithm=body.algorithm))
    db.commit()
    return ok({"registered": True})


@app.get("/chat/keys/partner")
def partner_keys(user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    partner = get_partner(user, couple, db)
    if not partner:
        return ok({"keys": []})
    rows = (db.query(models.DeviceKey)
            .filter_by(user_id=partner.id, revoked=False).all())
    return ok({"keys": [{"device_id": k.device_id, "public_key": k.public_key,
                         "algorithm": k.algorithm} for k in rows]})


class MessageIn(BaseModel):
    body: str
    is_encrypted: bool = False
    sender_public_key: str = ""
    disappearing_minutes: int | None = None


@app.post("/chat/messages")
def send_message(body: MessageIn, user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    if not body.body.strip():
        raise HTTPException(400, "Message cannot be empty")
    expires = (utcnow() + timedelta(minutes=body.disappearing_minutes)
               if body.disappearing_minutes else None)
    msg = models.ChatMessage(couple_id=couple.id, sender_id=user.id,
                             body=body.body.strip(),
                             is_encrypted=body.is_encrypted,
                             sender_public_key=body.sender_public_key,
                             expires_at=expires)
    db.add(msg)
    emit(db, couple.id, "MESSAGE_RECEIVED", {"sender_id": user.id})
    emit(db, couple.id, "CHAT_MESSAGE", {"sender_id": user.id})
    partner = get_partner(user, couple, db)
    if partner:
        # notification NEVER contains message content (E2EE + expired-content rule)
        notify(db, partner.id, "MESSAGE", f"{user.display_name} 💬",
               "You have a new private message")
    db.commit()
    return ok({"id": msg.id, "created_at": msg.created_at.isoformat() + "Z"})


@app.get("/chat/messages")
def get_messages(user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    # server-side disappearing message purge (media handled by worker too)
    expired = (db.query(models.ChatMessage)
               .filter(models.ChatMessage.couple_id == couple.id,
                       models.ChatMessage.expires_at.isnot(None),
                       models.ChatMessage.expires_at < utcnow()).all())
    for m in expired:
        if m.media_id:
            mo = db.get(models.MediaObject, m.media_id)
            if mo:
                mo.expires_at = utcnow()
        db.delete(m)
    db.commit()
    rows = (db.query(models.ChatMessage).filter_by(couple_id=couple.id)
            .order_by(models.ChatMessage.created_at.asc()).limit(200).all())
    for m in rows:
        if m.sender_id != user.id and not m.read:
            m.read = True
    db.commit()
    return ok({"messages": [{"id": m.id, "sender_id": m.sender_id,
                             "mine": m.sender_id == user.id, "body": m.body,
                             "is_encrypted": m.is_encrypted,
                             "sender_public_key": m.sender_public_key,
                             "read": m.read,
                             "expires_at": m.expires_at.isoformat() + "Z" if m.expires_at else None,
                             "created_at": m.created_at.isoformat() + "Z"}
                            for m in rows]})


# ═══════════════════════ CALENDAR ═══════════════════════
class CalendarIn(BaseModel):
    title: str
    day: str


@app.get("/calendar")
def get_calendar(user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    rows = (db.query(models.CalendarEvent).filter_by(couple_id=couple.id)
            .order_by(models.CalendarEvent.day.asc()).all())
    return ok({"events": [{"id": e.id, "title": e.title, "day": e.day}
                          for e in rows]})


@app.post("/calendar")
def add_calendar(body: CalendarIn, user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    e = models.CalendarEvent(couple_id=couple.id, title=body.title, day=body.day)
    db.add(e)
    db.commit()
    return ok({"id": e.id})


# ═══════════════════════ NOTIFICATIONS ═══════════════════════
@app.get("/notifications")
def get_notifications(user: models.User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    rows = (db.query(models.Notification).filter_by(user_id=user.id)
            .order_by(models.Notification.created_at.desc()).limit(50).all())
    unread = sum(1 for n in rows if not n.read)
    return ok({"unread": unread,
               "notifications": [{"id": n.id, "kind": n.kind, "title": n.title,
                                  "body": n.body, "read": n.read,
                                  "created_at": n.created_at.isoformat() + "Z"}
                                 for n in rows]})


@app.post("/notifications/read")
def read_notifications(user: models.User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    (db.query(models.Notification)
     .filter_by(user_id=user.id, read=False)
     .update({"read": True}))
    db.commit()
    return ok({"read": True})


class NotifPrefsIn(BaseModel):
    snick_available: bool | None = None
    snick_ending_soon: bool | None = None
    partner_activity: bool | None = None
    confirmations: bool | None = None
    milestones: bool | None = None
    messages: bool | None = None
    quiet_start_hour: int | None = None
    quiet_end_hour: int | None = None


@app.get("/notifications/preferences")
def get_notif_prefs(user: models.User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    p = db.get(models.NotificationPreference, user.id)
    if not p:
        p = models.NotificationPreference(user_id=user.id)
        db.add(p)
        db.commit()
    return ok({"snick_available": p.snick_available,
               "snick_ending_soon": p.snick_ending_soon,
               "partner_activity": p.partner_activity,
               "confirmations": p.confirmations,
               "milestones": p.milestones, "messages": p.messages,
               "quiet_start_hour": p.quiet_start_hour,
               "quiet_end_hour": p.quiet_end_hour})


@app.patch("/notifications/preferences")
def set_notif_prefs(body: NotifPrefsIn,
                    user: models.User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    p = db.get(models.NotificationPreference, user.id)
    if not p:
        p = models.NotificationPreference(user_id=user.id)
        db.add(p)
    for field in ("snick_available", "snick_ending_soon", "partner_activity",
                  "confirmations", "milestones", "messages",
                  "quiet_start_hour", "quiet_end_hour"):
        v = getattr(body, field)
        if v is not None:
            setattr(p, field, v)
    db.commit()
    return ok({"saved": True})


class PushTokenIn(BaseModel):
    platform: str = "android"
    token: str


@app.post("/notifications/push_token")
def register_push_token(body: PushTokenIn,
                        user: models.User = Depends(get_current_user),
                        db: Session = Depends(get_db)):
    existing = (db.query(models.PushToken)
                .filter_by(user_id=user.id, token=body.token).first())
    if not existing:
        db.add(models.PushToken(user_id=user.id, platform=body.platform,
                                token=body.token))
        db.commit()
    return ok({"registered": True})


# ═══════════ EVENTS (polling fallback for WS gap-fill) ═══════════
@app.get("/events/since/{seq}")
def events_since(seq: int, user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    couple = get_couple_for(user, db)
    if not couple:
        return ok({"events": [], "last_seq": seq})
    rows = (db.query(models.AppEvent)
            .filter(models.AppEvent.couple_id == couple.id,
                    models.AppEvent.seq > seq)
            .order_by(models.AppEvent.seq.asc()).limit(50).all())
    return ok({"events": [{"seq": e.seq, "kind": e.kind,
                           "payload": json.loads(e.payload),
                           "created_at": e.created_at.isoformat() + "Z"}
                          for e in rows],
               "last_seq": rows[-1].seq if rows else seq})


# ═══════════════════════ COMMUNITY ═══════════════════════
class PostIn(BaseModel):
    body: str


def _blocked_ids(db: Session, user_id: str) -> set:
    rows = db.query(models.UserBlock).filter_by(blocker_id=user_id).all()
    return {r.blocked_id for r in rows}


@app.get("/community/posts")
def community_posts(user: models.User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    blocked = _blocked_ids(db, user.id)
    rows = (db.query(models.CommunityPost)
            .filter(models.CommunityPost.hidden.is_(False))
            .order_by(models.CommunityPost.created_at.desc()).limit(50).all())
    out = []
    for p in rows:
        if p.author_id in blocked:
            continue
        couple = db.get(models.Couple, p.couple_id)
        liked = (db.query(models.PostReaction)
                 .filter_by(post_id=p.id, user_id=user.id).first()) is not None
        comments = db.query(models.PostComment).filter_by(post_id=p.id).count()
        out.append({"id": p.id, "body": p.body, "likes": p.likes,
                    "liked": liked, "comments": comments,
                    "author_id": p.author_id,
                    "couple_nickname": couple.nickname if couple else "A couple",
                    "created_at": p.created_at.isoformat() + "Z"})
    return ok({"posts": out})


_recent_posts: dict[str, list] = {}


@app.post("/community/posts")
def create_post(body: PostIn, user: models.User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    couple = require_couple(user, db)
    if not user.community_opt_in:
        raise HTTPException(403, "Community sharing is disabled in your privacy settings")
    if user.suspended:
        raise HTTPException(403, "Your account is currently restricted")
    text = body.body.strip()
    if not text or len(text) > 2000:
        raise HTTPException(400, "Post must be 1-2000 characters")
    # spam protection: max 5 posts / 10 min per user + duplicate suppression
    import time as _t
    hist = _recent_posts.setdefault(user.id, [])
    now_ts = _t.time()
    hist[:] = [(t, b) for t, b in hist if t > now_ts - 600]
    if len(hist) >= 5:
        raise HTTPException(429, "You're posting a lot — take a breather 🌿")
    if any(b == text for _, b in hist):
        raise HTTPException(409, "You already posted this")
    hist.append((now_ts, text))
    p = models.CommunityPost(couple_id=couple.id, author_id=user.id, body=text)
    db.add(p)
    db.commit()
    return ok({"id": p.id})


@app.post("/community/posts/{post_id}/like")
def like_post(post_id: str, user: models.User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    p = db.get(models.CommunityPost, post_id)
    if not p or p.hidden:
        raise HTTPException(404, "Post not found")
    existing = (db.query(models.PostReaction)
                .filter_by(post_id=post_id, user_id=user.id).first())
    if existing:
        db.delete(existing)
        p.likes = max(0, p.likes - 1)
        liked = False
    else:
        db.add(models.PostReaction(post_id=post_id, user_id=user.id))
        p.likes += 1
        liked = True
    db.commit()
    return ok({"likes": p.likes, "liked": liked})


class CommentIn(BaseModel):
    body: str


@app.get("/community/posts/{post_id}/comments")
def get_comments(post_id: str, user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    p = db.get(models.CommunityPost, post_id)
    if not p or p.hidden:
        raise HTTPException(404, "Post not found")
    blocked = _blocked_ids(db, user.id)
    rows = (db.query(models.PostComment).filter_by(post_id=post_id)
            .order_by(models.PostComment.created_at.asc()).limit(100).all())
    out = []
    for c in rows:
        if c.author_id in blocked:
            continue
        author = db.get(models.User, c.author_id)
        out.append({"id": c.id, "body": c.body,
                    "author_name": author.display_name if author else "Someone",
                    "author_emoji": author.avatar_emoji if author else "🙂",
                    "mine": c.author_id == user.id,
                    "created_at": c.created_at.isoformat() + "Z"})
    return ok({"comments": out})


@app.post("/community/posts/{post_id}/comments")
def add_comment(post_id: str, body: CommentIn,
                user: models.User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    p = db.get(models.CommunityPost, post_id)
    if not p or p.hidden:
        raise HTTPException(404, "Post not found")
    if user.suspended:
        raise HTTPException(403, "Your account is currently restricted")
    text = body.body.strip()
    if not text or len(text) > 500:
        raise HTTPException(400, "Comment must be 1-500 characters")
    c = models.PostComment(post_id=post_id, author_id=user.id, body=text)
    db.add(c)
    db.commit()
    return ok({"id": c.id})


class ReportIn(BaseModel):
    reason: str = ""


@app.post("/community/posts/{post_id}/report")
def report_post(post_id: str, body: ReportIn,
                user: models.User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    p = db.get(models.CommunityPost, post_id)
    if not p:
        raise HTTPException(404, "Post not found")
    existing = (db.query(models.ContentReport)
                .filter_by(target_type="POST", target_id=post_id,
                           reporter_id=user.id).first())
    if existing:
        return ok({"reported": True})           # idempotent
    db.add(models.ContentReport(target_type="POST", target_id=post_id,
                                reporter_id=user.id,
                                reason=body.reason[:300]))
    p.report_count += 1
    # auto-hide after threshold pending admin review
    if p.report_count >= settings.COMMUNITY_REPORT_AUTOHIDE:
        p.hidden = True
    db.commit()
    return ok({"reported": True})


class BlockIn(BaseModel):
    user_id: str


@app.post("/community/block")
def block_user(body: BlockIn, user: models.User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    if body.user_id == user.id:
        raise HTTPException(400, "You cannot block yourself")
    existing = (db.query(models.UserBlock)
                .filter_by(blocker_id=user.id, blocked_id=body.user_id).first())
    if not existing:
        db.add(models.UserBlock(blocker_id=user.id, blocked_id=body.user_id))
        db.commit()
    return ok({"blocked": True})


# ═══════════════════════ LEADERBOARD ═══════════════════════
@app.get("/leaderboard")
def leaderboard(range_: str = "week",
                user: models.User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    """Ranges: daily / week / month / all (spec section 11). Served from the
    worker-refreshed cache; falls back to live computation on cold start."""
    range_key = range_ if range_ in ("daily", "week", "month", "all") else "week"
    rows = workers.leaderboard_cache.get(range_key)
    if rows is None:
        rows = workers.compute_leaderboard(db, range_key)
        workers.leaderboard_cache[range_key] = rows
    my_couple = get_couple_for(user, db)
    board = []
    for i, r in enumerate(rows[:20]):
        is_me = bool(my_couple and r["couple_id"] == my_couple.id)
        board.append({"couple_id": r["couple_id"],
                      "name": "You & Your Partner" if is_me else r["name"],
                      "xp": r["xp"], "is_me": is_me, "rank": i + 1})
    my_rank = next((r["rank"] for r in board if r["is_me"]), None)
    return ok({"range": range_key, "board": board, "my_rank": my_rank})


# ═══════════════════════ ANALYTICS ═══════════════════════
class TrackIn(BaseModel):
    kind: str


@app.post("/analytics/track")
def track_event(body: TrackIn, user: models.User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    """Client-side funnel events (onboarding steps, story share, etc.).
    Only event kinds are stored — never content (privacy rule)."""
    allowed = {"ONBOARDING_STARTED", "ONBOARDING_COMPLETED", "REVEAL_VIEWED",
               "STORY_SHARED", "STORY_CARD_VIEWED", "APP_OPENED",
               "MEMORY_VIEWED", "LEADERBOARD_VIEWED"}
    if body.kind not in allowed:
        raise HTTPException(400, "Unknown analytics event")
    track(db, user.id, body.kind)
    db.commit()
    return ok({"tracked": True})


# ═══════════════════════ ADMIN + MODERATION ═══════════════════════
@app.get("/admin/overview")
def admin_overview(user: models.User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    require_admin(user)
    users_n = db.query(models.User).count()
    couples_n = db.query(models.Couple).count()
    verified_n = (db.query(models.SnickInstance)
                  .filter_by(state="VERIFIED").count())
    reviews_n = (db.query(models.VerificationJob)
                 .filter_by(status="REVIEW").count())
    reports_n = (db.query(models.ContentReport)
                 .filter_by(status="OPEN").count())
    # activation/retention style aggregates (no private content)
    kinds = {}
    for e in db.query(models.AnalyticsEvent).all():
        kinds[e.kind] = kinds.get(e.kind, 0) + 1
    return ok({"users": users_n, "couples": couples_n,
               "snicks_verified": verified_n, "reviews_pending": reviews_n,
               "reports_open": reports_n, "analytics": kinds})


@app.get("/admin/snicks")
def admin_snicks(user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    require_admin(user)
    rows = db.query(models.SnickDefinition).all()
    return ok({"snicks": [{"id": d.id, "title": d.title, "category": d.category,
                           "active": d.active, "is_mystery": d.is_mystery}
                          for d in rows]})


class ToggleIn(BaseModel):
    active: bool


@app.post("/admin/snicks/{def_id}/toggle")
def admin_toggle(def_id: str, body: ToggleIn,
                 user: models.User = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    require_admin(user)
    d = db.get(models.SnickDefinition, def_id)
    if not d:
        raise HTTPException(404, "Definition not found")
    d.active = body.active
    audit(db, user, "SNICK_TOGGLE", def_id, f"active={body.active}")
    db.commit()
    return ok({"id": d.id, "active": d.active})


@app.get("/admin/reviews")
def admin_reviews(user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    """AI verification review queue (REVIEW_REQUIRED cases)."""
    require_admin(user)
    jobs = (db.query(models.VerificationJob)
            .filter_by(status="REVIEW").limit(50).all())
    out = []
    for j in jobs:
        inst = db.get(models.SnickInstance, j.instance_id)
        d = db.get(models.SnickDefinition, inst.definition_id) if inst else None
        sub = (db.query(models.SnickSubmission)
               .filter_by(instance_id=j.instance_id).first())
        media_url = None
        if sub and sub.media_id:
            media_url = media_svc.sign_media_url(sub.media_id, ttl=3600)
        out.append({"instance_id": j.instance_id,
                    "title": d.title if d else "?",
                    "confidence": j.confidence,
                    "criteria": json.loads(j.detail or "{}"),
                    "media_url": media_url,
                    "created_at": j.created_at.isoformat() + "Z"})
    return ok({"reviews": out})


class ReviewResolveIn(BaseModel):
    approved: bool


@app.post("/admin/reviews/{instance_id}/resolve")
def admin_resolve_review(instance_id: str, body: ReviewResolveIn,
                         user: models.User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    require_admin(user)
    inst = db.get(models.SnickInstance, instance_id)
    if not inst:
        raise HTTPException(404, "Instance not found")
    VerificationEngine.resolve_admin_review(db, inst, body.approved)
    audit(db, user, "REVIEW_RESOLVED", instance_id, f"approved={body.approved}")
    db.commit()
    return ok({"resolved": True})


@app.get("/admin/reports")
def admin_reports(user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    require_admin(user)
    rows = (db.query(models.ContentReport).filter_by(status="OPEN")
            .limit(50).all())
    out = []
    for r in rows:
        body_preview = ""
        if r.target_type == "POST":
            p = db.get(models.CommunityPost, r.target_id)
            body_preview = (p.body[:140] if p else "(deleted)")
        out.append({"id": r.id, "target_type": r.target_type,
                    "target_id": r.target_id, "reason": r.reason,
                    "preview": body_preview,
                    "created_at": r.created_at.isoformat() + "Z"})
    return ok({"reports": out})


class ReportResolveIn(BaseModel):
    action: str          # DISMISS | HIDE | SUSPEND_AUTHOR


@app.post("/admin/reports/{report_id}/resolve")
def admin_resolve_report(report_id: str, body: ReportResolveIn,
                         user: models.User = Depends(get_current_user),
                         db: Session = Depends(get_db)):
    require_admin(user)
    r = db.get(models.ContentReport, report_id)
    if not r:
        raise HTTPException(404, "Report not found")
    if body.action == "DISMISS":
        r.status = "DISMISSED"
        if r.target_type == "POST":
            p = db.get(models.CommunityPost, r.target_id)
            if p:
                p.hidden = False
                p.report_count = 0
    elif body.action == "HIDE":
        r.status = "REVIEWED"
        if r.target_type == "POST":
            p = db.get(models.CommunityPost, r.target_id)
            if p:
                p.hidden = True
    elif body.action == "SUSPEND_AUTHOR":
        r.status = "REVIEWED"
        if r.target_type == "POST":
            p = db.get(models.CommunityPost, r.target_id)
            if p:
                p.hidden = True
                author = db.get(models.User, p.author_id)
                if author:
                    author.suspended = True
    else:
        raise HTTPException(400, "Unknown action")
    audit(db, user, "REPORT_RESOLVED", report_id, body.action)
    db.commit()
    return ok({"resolved": True})


@app.get("/admin/users")
def admin_users(user: models.User = Depends(get_current_user),
                db: Session = Depends(get_db)):
    require_admin(user)
    rows = (db.query(models.User)
            .order_by(models.User.created_at.desc())
            .limit(500).all())
    return ok({"count": len(rows),
               "users": [{"id": u.id, "email": u.email,
                          "display_name": u.display_name,
                          "suspended": u.suspended, "is_admin": u.is_admin,
                          "created_at": u.created_at.isoformat() + "Z"}
                         for u in rows]})


class SuspendIn(BaseModel):
    suspended: bool


@app.post("/admin/users/{user_id}/suspend")
def admin_suspend(user_id: str, body: SuspendIn,
                  user: models.User = Depends(get_current_user),
                  db: Session = Depends(get_db)):
    require_admin(user)
    target = db.get(models.User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    if target.is_admin:
        raise HTTPException(400, "Cannot suspend an admin")
    target.suspended = body.suspended
    if body.suspended:
        (db.query(models.UserSession).filter_by(user_id=user_id)
         .update({"revoked": True}))
    audit(db, user, "USER_SUSPEND", user_id, f"suspended={body.suspended}")
    db.commit()
    return ok({"suspended": target.suspended})


@app.get("/admin/audit")
def admin_audit_log(user: models.User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    require_admin(user)
    rows = (db.query(models.AdminAudit)
            .order_by(models.AdminAudit.created_at.desc()).limit(100).all())
    return ok({"audit": [{"admin_id": a.admin_id, "action": a.action,
                          "target": a.target, "detail": a.detail,
                          "created_at": a.created_at.isoformat() + "Z"}
                         for a in rows]})


@app.get("/health")
def health():
    return ok({"status": "healthy", "app": settings.APP_NAME,
               "version": settings.VERSION, "env": settings.ENV})
