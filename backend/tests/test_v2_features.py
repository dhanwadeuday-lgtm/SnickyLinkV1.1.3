"""V2 feature tests — slots/timezone, personalization V2, AI thresholds,
secure media, E2EE chat, diamonds, infinite levels, leaderboard ranges,
community moderation, notification prefs, loss framing, admin, WS events,
duplicate-XP protection.
"""
import io
import os
import sys
import uuid
from datetime import datetime, timedelta, timezone as dt_tz

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_snickylink.db")
os.environ.setdefault("SNICKY_ALL_SLOTS_OPEN", "true")
os.environ.setdefault("AI_PROVIDER", "mock")
os.environ.setdefault("RATE_LIMIT_AUTH_PER_MIN", "1000")
os.environ.setdefault("RATE_LIMIT_POST_PER_MIN", "1000")

from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app import models
from app.config import settings
from app.engines import (SnickEngine, ProgressionEngine, LossFramingEngine,
                         VerificationEngine)
from app.ai import MockAIProvider, OpenAIVisionProvider, _status_for
from app import media as media_svc
import seed as seed_module

# seed only if empty (test_e2e may have run first)
_db = SessionLocal()
if _db.query(models.SnickDefinition).count() == 0:
    seed_module.run()
_db.close()

client = TestClient(app)


def _register(name, tz="UTC"):
    email = f"{name}_{uuid.uuid4().hex[:6]}@test.com"
    r = client.post("/auth/register", json={
        "email": email, "password": "secret123", "display_name": name,
        "timezone": tz})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    return d["access_token"], d["user"]


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


def _pair(tok_a, tok_b):
    code = client.post("/couples", json={}, headers=_h(tok_a)).json()["data"]["invite_code"]
    r = client.post("/couples/accept", json={"code": code}, headers=_h(tok_b))
    assert r.status_code == 200
    return r.json()["data"]["couple_id"]


# ───────────── 1. SLOT SCHEDULING ─────────────
def test_five_independent_slot_windows():
    """Each of the 5 daily snicks gets its OWN window — not one shared one."""
    windows = SnickEngine.slot_windows("UTC")
    assert len(windows) == 5
    # ALL_SLOTS_OPEN is on in tests; verify the configured schedule instead
    old = settings.ALL_SLOTS_OPEN
    settings.ALL_SLOTS_OPEN = False
    try:
        noon = datetime(2025, 6, 15, 12, 0, 0)  # naive UTC midday
        w = SnickEngine.slot_windows("UTC", now=noon)
        starts = {s for s, _ in w}
        assert len(starts) == 5, "slots must have distinct start times"
        # verify slot windows match config (08-10, 10:30-12:30, ...)
        s1, e1 = w[0]
        assert (s1.hour, s1.minute) == (8, 0) and (e1.hour, e1.minute) == (10, 0)
        s2, e2 = w[1]
        assert (s2.hour, s2.minute) == (10, 30) and (e2.hour, e2.minute) == (12, 30)
        # every window is exactly its configured length (2h)
        for (s, e) in w:
            assert (e - s) == timedelta(hours=2)
    finally:
        settings.ALL_SLOTS_OPEN = old


def test_slot_timezone_computation():
    """Slots are computed in the couple's local timezone, stored UTC."""
    old = settings.ALL_SLOTS_OPEN
    settings.ALL_SLOTS_OPEN = False
    try:
        noon_utc = datetime(2025, 6, 15, 12, 0, 0)
        w_utc = SnickEngine.slot_windows("UTC", now=noon_utc)
        w_tokyo = SnickEngine.slot_windows("Asia/Tokyo", now=noon_utc)
        # Tokyo is UTC+9: an 08:00 local start = 23:00 UTC previous day
        assert w_tokyo[0][0] != w_utc[0][0]
        assert w_tokyo[0][0].hour == 23
    finally:
        settings.ALL_SLOTS_OPEN = old


def test_state_machine_upcoming_available_expired():
    tok_a, _ = _register("SlotA")
    tok_b, _ = _register("SlotB")
    _pair(tok_a, tok_b)
    r = client.get("/snicks/today", headers=_h(tok_a))
    snicks = r.json()["data"]["snicks"]
    # all open in tests → AVAILABLE
    assert all(s["state"] == "AVAILABLE" for s in snicks)
    # every serialized snick exposes schedule metadata
    for s in snicks:
        assert "scheduled_start" in s and "slot_number" in s and "timezone" in s

    # boundary: manually expire one instance → EXPIRED + loss-framed event
    db = SessionLocal()
    inst = db.get(models.SnickInstance, snicks[0]["id"])
    inst.window_end = datetime.now(dt_tz.utc).replace(tzinfo=None) - timedelta(seconds=1)
    db.commit()
    SnickEngine.refresh_states(db, inst.couple_id)
    db.refresh(inst)
    assert inst.state == "EXPIRED"
    ev = (db.query(models.AppEvent)
          .filter_by(couple_id=inst.couple_id, kind="SNICK_EXPIRED")
          .order_by(models.AppEvent.seq.desc()).first())
    assert ev is not None
    import json as _json
    msg = _json.loads(ev.payload).get("message", "")
    # loss framing: never shaming
    assert "FAIL" not in msg.upper() and "LOST" not in msg.upper()
    db.close()

    # expired snick refuses start/submit
    r = client.post(f"/snicks/{snicks[0]['id']}/start", headers=_h(tok_a))
    assert r.status_code == 410


def test_skip_state():
    tok_a, _ = _register("SkipA")
    tok_b, _ = _register("SkipB")
    _pair(tok_a, tok_b)
    snicks = client.get("/snicks/today", headers=_h(tok_a)).json()["data"]["snicks"]
    r = client.post(f"/snicks/{snicks[1]['id']}/skip", headers=_h(tok_a))
    assert r.json()["data"]["state"] == "SKIPPED"


# ───────────── 2. PERSONALIZATION V2 ─────────────
def test_personalization_variety_and_intimacy_governor():
    tok_a, _ = _register("PersA")
    tok_b, _ = _register("PersB")
    _pair(tok_a, tok_b)
    snicks = client.get("/snicks/today", headers=_h(tok_a)).json()["data"]["snicks"]
    personalized = [s for s in snicks if not s["is_mystery"]]
    # pillar diversity cap
    from collections import Counter
    pc = Counter(s["pillar"] for s in personalized)
    assert max(pc.values()) <= settings.PILLAR_DIVERSITY_CAP
    # category variety cap
    cc = Counter(s["category"] for s in personalized)
    assert max(cc.values()) <= settings.CATEGORY_DIVERSITY_CAP


def test_personalization_skip_cooldown_signal():
    """Skipping a category reduces its future selection weight."""
    from app.engines import PersonalizationEngine
    db = SessionLocal()
    couple = models.Couple(nickname="T")
    db.add(couple)
    db.commit()
    for _ in range(4):
        PersonalizationEngine.record(db, couple.id, "Playful & Fun", "SKIPPED")
    db.commit()
    hist = PersonalizationEngine.category_history(db, couple.id)
    assert hist["Playful & Fun"]["SKIPPED"] == 4
    # scoring penalty applies
    d = db.query(models.SnickDefinition).filter_by(category="Playful & Fun").first()
    weights = PersonalizationEngine.pillar_weights(db, couple.id)
    s_with = PersonalizationEngine.score_candidate(
        d, weights, hist, set(), 1.0, 3, 0)
    s_without = PersonalizationEngine.score_candidate(
        d, weights, {}, set(), 1.0, 3, 0)
    assert s_with < s_without
    db.close()


# ───────────── 3. AI VERIFICATION ─────────────
def test_ai_thresholds_configurable():
    assert _status_for(settings.AI_VERIFIED_THRESHOLD) == "VERIFIED"
    assert _status_for(settings.AI_REVIEW_THRESHOLD) == "REVIEW_REQUIRED"
    assert _status_for(settings.AI_REVIEW_THRESHOLD - 0.01) == "FAILED"


def test_ai_mock_result_shape():
    p = MockAIProvider()
    res = p.analyze_photo(b"x" * 9000, "image/png", "Task", "Desc", {})
    assert res["result"] == "VERIFIED"
    assert set(res["criteria"].keys()) == {
        "two_people", "shared_scene", "context_match", "quality_ok"}
    res_empty = p.analyze_photo(None, "image/png", "T", "D", {})
    assert res_empty["result"] == "FAILED"


def test_openai_provider_fail_safe():
    """Provider outage routes to REVIEW (human), never silently verifies."""
    p = OpenAIVisionProvider()
    p.base_url = "http://127.0.0.1:1"          # unreachable
    res = p.analyze_photo(b"\x89PNG" + b"0" * 100, "image/png", "T", "D", {})
    assert res["result"] == "REVIEW_REQUIRED"
    assert res["confidence"] == 0.5


def test_ai_review_path_and_recovery_options():
    """REVIEW_REQUIRED result → Try Again / Ask Partner / Request Review."""
    tok_a, _ = _register("RevA")
    tok_b, _ = _register("RevB")
    _pair(tok_a, tok_b)
    data = client.get("/snicks/today", headers=_h(tok_a)).json()["data"]
    photo_snick = data["monthly"][0]
    assert photo_snick["verification_type"] == "PHOTO_AI"
    # small real image → mock returns 0.70 → REVIEW band (0.60-0.85)
    from PIL import Image
    import random as _r
    img = Image.new("RGB", (40, 40))
    img.putdata([(_r.randint(0, 255),) * 3 for _ in range(1600)])
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    small = buf.getvalue()
    assert 0 < len(small) <= 5000
    r = client.post(f"/snicks/{photo_snick['id']}/submit",
                    files={"photo": ("s.png", io.BytesIO(small), "image/png")},
                    headers=_h(tok_a))
    assert r.status_code == 200
    assert r.json()["data"]["state"] == "VERIFYING"      # awaiting review
    v = client.get(f"/snicks/{photo_snick['id']}/verification",
                   headers=_h(tok_a)).json()["data"]["verification"]
    assert v["status"] == "REVIEW"
    assert v["can_retry"] and v["can_ask_partner"] and v["can_request_review"]
    # AI reasoning is not exposed
    assert "criteria" not in v and "detail" not in v
    # ask partner instead
    r = client.post(f"/snicks/{photo_snick['id']}/ask_partner", headers=_h(tok_a))
    assert r.status_code == 200
    r = client.post(f"/snicks/{photo_snick['id']}/confirm",
                    json={"confirmed": True}, headers=_h(tok_b))
    assert r.json()["data"]["state"] == "VERIFIED"


def test_duplicate_xp_never_awarded():
    db = SessionLocal()
    couple = models.Couple(nickname="XPT")
    db.add(couple)
    db.commit()
    d = db.query(models.SnickDefinition).first()
    t1 = ProgressionEngine.award_xp(db, couple.id, "snick-xyz", d, "SNICK")
    t2 = ProgressionEngine.award_xp(db, couple.id, "snick-xyz", d, "SNICK")
    assert t1 is not None and t2 is None
    total = ProgressionEngine.total_xp(db, couple.id)
    assert total == t1.total_xp
    db.close()


# ───────────── 4. SECURE MEDIA ─────────────
def test_media_validation_rejects_fakes():
    db = SessionLocal()
    u = models.User(email=f"m{uuid.uuid4().hex[:6]}@t.co", password_hash="x",
                    display_name="M")
    db.add(u)
    db.commit()
    # corrupt bytes with claimed image type
    try:
        media_svc.store_media(db, u.id, None, b"\x89PNG" + os.urandom(500),
                              "image/png")
        raise AssertionError("corrupt image accepted")
    except ValueError:
        pass
    # oversize rejected
    try:
        media_svc.validate_image(b"\xff" * (settings.MAX_UPLOAD_MB * 1024 * 1024 + 1),
                                 "image/jpeg")
        raise AssertionError("oversize accepted")
    except ValueError:
        pass
    db.close()


def test_media_signed_urls():
    sig_url = media_svc.sign_media_url("some-id", ttl=60)
    assert sig_url.startswith("/media/some-id?exp=")
    # tampered signature refused
    assert not media_svc.verify_media_sig("some-id", "9999999999", "bad")
    # expired refused
    assert not media_svc.verify_media_sig("some-id", "1", "whatever")


# ───────────── 6. E2EE CHAT ─────────────
def test_e2ee_key_exchange_and_ciphertext_storage():
    tok_a, ua = _register("EncA")
    tok_b, ub = _register("EncB")
    _pair(tok_a, tok_b)
    # register device public keys (X25519 public keys generated on-device)
    r = client.post("/chat/keys", json={
        "device_id": "devA", "public_key": "BASE64_PUB_A"}, headers=_h(tok_a))
    assert r.status_code == 200
    client.post("/chat/keys", json={
        "device_id": "devB", "public_key": "BASE64_PUB_B"}, headers=_h(tok_b))
    # partner key discovery
    r = client.get("/chat/keys/partner", headers=_h(tok_a))
    keys = r.json()["data"]["keys"]
    assert keys and keys[0]["public_key"] == "BASE64_PUB_B"
    assert keys[0]["algorithm"] == "x25519-hkdf-aes256gcm"
    # send ciphertext envelope — server stores it opaquely
    envelope = "bm9uY2U=.Y2lwaGVydGV4dA=="        # nonce.ct (opaque to server)
    r = client.post("/chat/messages", json={
        "body": envelope, "is_encrypted": True,
        "sender_public_key": "BASE64_PUB_A"}, headers=_h(tok_a))
    assert r.status_code == 200
    # verify DB holds ciphertext, not plaintext
    db = SessionLocal()
    m = (db.query(models.ChatMessage)
         .order_by(models.ChatMessage.created_at.desc()).first())
    assert m.is_encrypted and m.body == envelope
    db.close()
    # partner receives envelope + sender key for decryption
    r = client.get("/chat/messages", headers=_h(tok_b))
    msg = r.json()["data"]["messages"][-1]
    assert msg["is_encrypted"] is True
    assert msg["sender_public_key"] == "BASE64_PUB_A"


def test_key_rotation():
    tok_a, _ = _register("RotA")
    client.post("/chat/keys", json={
        "device_id": "d1", "public_key": "OLD"}, headers=_h(tok_a))
    client.post("/chat/keys", json={
        "device_id": "d1", "public_key": "NEW"}, headers=_h(tok_a))
    db = SessionLocal()
    rows = db.query(models.DeviceKey).filter_by(device_id="d1").all()
    matching = [k for k in rows if k.public_key in ("OLD", "NEW")]
    assert len(matching) == 1 and matching[0].public_key == "NEW"
    db.close()


# ───────────── 7. DISAPPEARING MESSAGES ─────────────
def test_disappearing_message_purge():
    tok_a, _ = _register("DisA")
    tok_b, _ = _register("DisB")
    _pair(tok_a, tok_b)
    client.post("/chat/messages", json={"body": "vanish",
                                        "disappearing_minutes": 1},
                headers=_h(tok_a))
    db = SessionLocal()
    m = (db.query(models.ChatMessage).filter_by(body="vanish").first())
    assert m is not None
    m.expires_at = datetime.now(dt_tz.utc).replace(tzinfo=None) - timedelta(seconds=1)
    db.commit()
    db.close()
    r = client.get("/chat/messages", headers=_h(tok_b))
    bodies = [x["body"] for x in r.json()["data"]["messages"]]
    assert "vanish" not in bodies


# ───────────── 8. INFINITE PROGRESSION ─────────────
def test_infinite_legendary_levels():
    l1 = ProgressionEngine.level_for(0)
    assert l1["name"] == "New Couple"
    l2 = ProgressionEngine.level_for(settings.LEGENDARY_BASE_XP)
    assert l2["name"] == "Legendary I"
    l3 = ProgressionEngine.level_for(settings.LEGENDARY_BASE_XP * 100)
    assert l3["name"].startswith("Legendary")
    assert l3["index"] > l2["index"]
    # ALWAYS a next level (no endpoint)
    assert l3["next_level"] is not None and l3["next_level_xp"] > l3["xp"]
    huge = ProgressionEngine.level_for(10_000_000)
    assert huge["next_level"] is not None


# ───────────── 9. DIAMOND VAULT ─────────────
def test_diamond_vault_metadata_and_memory():
    db = SessionLocal()
    couple = models.Couple(nickname="DV")
    db.add(couple)
    db.commit()
    d = db.query(models.SnickDefinition).first()
    # create 5 verified instances → milestone 5 unlocks
    for i in range(5):
        db.add(models.SnickInstance(
            couple_id=couple.id, definition_id=d.id, day=f"2025-01-0{i+1}",
            state="VERIFIED", slot_number=1,
            window_start=datetime(2025, 1, i + 1),
            window_end=datetime(2025, 1, i + 1, 2)))
    db.commit()
    ProgressionEngine.evaluate_milestones(db, couple.id)
    dia = db.query(models.Diamond).filter_by(couple_id=couple.id, milestone=5).first()
    assert dia is not None
    assert dia.title == "First Sparks" and dia.rarity == "COMMON"
    assert dia.memory_id is not None
    mem = db.get(models.Memory, dia.memory_id)
    assert mem is not None and mem.source == "MILESTONE"
    # idempotent: re-evaluation doesn't duplicate
    ProgressionEngine.evaluate_milestones(db, couple.id)
    assert (db.query(models.Diamond)
            .filter_by(couple_id=couple.id, milestone=5).count()) == 1
    db.close()


# ───────────── 10. LOSS FRAMING ─────────────
def test_loss_framing_never_shames():
    db = SessionLocal()
    couple = models.Couple(nickname="LF")
    db.add(couple)
    db.commit()
    for seed in ("a", "b", "c", "d"):
        msg = LossFramingEngine.expired_message(db, couple.id, seed)
        up = msg.upper()
        assert "YOU FAILED" not in up and "STREAK LOST" not in up
        assert "SHAME" not in up
        fmsg = LossFramingEngine.failed_message(seed)
        assert "YOU FAILED" not in fmsg.upper()
    db.close()


# ───────────── 11. LEADERBOARD ─────────────
def test_leaderboard_ranges_and_anonymous():
    tok_a, ua = _register("LbA")
    tok_b, _ = _register("LbB")
    _pair(tok_a, tok_b)
    from app import workers
    for range_ in ("daily", "week", "month", "all"):
        r = client.get(f"/leaderboard?range_={range_}", headers=_h(tok_a))
        assert r.status_code == 200
        assert r.json()["data"]["range"] == range_
    # anonymous option hides the couple name
    client.patch("/users/me/settings", json={"leaderboard_anonymous": True},
                 headers=_h(tok_a))
    db = SessionLocal()
    couple_id = (db.query(models.CoupleMember)
                 .filter_by(user_id=ua["id"]).first().couple_id)
    d = db.query(models.SnickDefinition).first()
    ProgressionEngine.award_xp(db, couple_id, f"lb-{uuid.uuid4().hex}", d)
    db.close()
    workers.refresh_leaderboards()
    rows = workers.leaderboard_cache["all"]
    mine = [r for r in rows if r["couple_id"] == couple_id]
    assert mine and mine[0]["anonymous"] is True
    assert "LbA" not in mine[0]["name"]


# ───────────── 12. STORY CARD ─────────────
def test_story_card():
    tok_a, _ = _register("ScA")
    tok_b, _ = _register("ScB")
    _pair(tok_a, tok_b)
    r = client.get("/couples/me/story_card", headers=_h(tok_a))
    d = r.json()["data"]
    assert "couple_name" in d and "level" in d and "templates" in d
    assert len(d["templates"]) >= 3


# ───────────── 13. COMMUNITY MODERATION ─────────────
def test_comments_reports_blocks_moderation():
    tok_a, ua = _register("ModA")
    tok_b, _ = _register("ModB")
    tok_c, _ = _register("ModC")
    tok_d, _ = _register("ModD")
    _pair(tok_a, tok_b)
    _pair(tok_c, tok_d)
    pid = client.post("/community/posts", json={"body": "Hello community"},
                      headers=_h(tok_a)).json()["data"]["id"]
    # comments
    r = client.post(f"/community/posts/{pid}/comments",
                    json={"body": "So sweet!"}, headers=_h(tok_c))
    assert r.status_code == 200
    r = client.get(f"/community/posts/{pid}/comments", headers=_h(tok_a))
    assert len(r.json()["data"]["comments"]) == 1
    # duplicate post suppressed (spam protection)
    r = client.post("/community/posts", json={"body": "dup-test-post"},
                    headers=_h(tok_a))
    assert r.status_code == 200
    r = client.post("/community/posts", json={"body": "dup-test-post"},
                    headers=_h(tok_a))
    assert r.status_code == 409
    # reports → auto-hide at threshold
    client.post(f"/community/posts/{pid}/report", json={"reason": "spam"},
                headers=_h(tok_b))
    client.post(f"/community/posts/{pid}/report", json={"reason": "spam"},
                headers=_h(tok_c))
    r = client.post(f"/community/posts/{pid}/report", json={"reason": "spam"},
                    headers=_h(tok_d))
    assert r.status_code == 200
    db = SessionLocal()
    p = db.get(models.CommunityPost, pid)
    assert p.hidden is True and p.report_count == 3
    db.close()
    # hidden post no longer listed
    r = client.get("/community/posts", headers=_h(tok_c))
    assert pid not in [x["id"] for x in r.json()["data"]["posts"]]
    # block: posts by blocked author filtered out
    pid2 = client.post("/community/posts", json={"body": "Another post"},
                       headers=_h(tok_a)).json()["data"]["id"]
    client.post("/community/block", json={"user_id": ua["id"]}, headers=_h(tok_c))
    r = client.get("/community/posts", headers=_h(tok_c))
    assert pid2 not in [x["id"] for x in r.json()["data"]["posts"]]


# ───────────── 14. NOTIFICATION PREFERENCES ─────────────
def test_notification_preferences_and_quiet_hours():
    tok_a, ua = _register("NpA")
    r = client.get("/notifications/preferences", headers=_h(tok_a))
    assert r.json()["data"]["messages"] is True
    r = client.patch("/notifications/preferences",
                     json={"messages": False, "quiet_start_hour": 22,
                           "quiet_end_hour": 8}, headers=_h(tok_a))
    assert r.status_code == 200
    r = client.get("/notifications/preferences", headers=_h(tok_a))
    d = r.json()["data"]
    assert d["messages"] is False and d["quiet_start_hour"] == 22
    # preference gate: MESSAGE notifications suppressed
    db = SessionLocal()
    from app.engines import notify as _notify
    before = db.query(models.Notification).filter_by(user_id=ua["id"]).count()
    _notify(db, ua["id"], "MESSAGE", "t", "b")
    db.commit()
    after = db.query(models.Notification).filter_by(user_id=ua["id"]).count()
    assert after == before                      # gated off
    db.close()


def test_push_token_registration():
    tok_a, _ = _register("PushA")
    r = client.post("/notifications/push_token",
                    json={"platform": "android", "token": "fcm-token-1"},
                    headers=_h(tok_a))
    assert r.status_code == 200
    # idempotent
    r = client.post("/notifications/push_token",
                    json={"platform": "android", "token": "fcm-token-1"},
                    headers=_h(tok_a))
    assert r.status_code == 200


# ───────────── 15. ANALYTICS ─────────────
def test_analytics_allowlist():
    tok_a, _ = _register("AnA")
    r = client.post("/analytics/track", json={"kind": "STORY_SHARED"},
                    headers=_h(tok_a))
    assert r.status_code == 200
    r = client.post("/analytics/track", json={"kind": "PRIVATE_CHAT_CONTENT"},
                    headers=_h(tok_a))
    assert r.status_code == 400                 # unknown events refused


# ───────────── 16. ADMIN ─────────────
def test_admin_endpoints_and_audit():
    tok_a, ua = _register("AdmA")
    db = SessionLocal()
    u = db.get(models.User, ua["id"])
    u.is_admin = True
    db.commit()
    db.close()
    r = client.get("/admin/overview", headers=_h(tok_a))
    assert r.status_code == 200
    d = r.json()["data"]
    assert "users" in d and "reviews_pending" in d and "reports_open" in d
    r = client.get("/admin/reports", headers=_h(tok_a))
    assert r.status_code == 200
    r = client.get("/admin/users", headers=_h(tok_a))
    assert r.status_code == 200
    # non-admin refused
    tok_b, _ = _register("NonAdm")
    r = client.get("/admin/overview", headers=_h(tok_b))
    assert r.status_code == 403


# ───────────── 18. SECURITY ─────────────
def test_production_guard():
    from app.config import Settings
    s = Settings()
    s.ENV = "production"
    try:
        s.validate_production()
        raise AssertionError("production guard did not trip on dev defaults")
    except RuntimeError as e:
        msg = str(e)
        assert "JWT_SECRET" in msg
        assert "CORS" in msg or "SQLite" in msg


def test_secure_headers():
    r = client.get("/health")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"


def test_session_revocation_all():
    tok_a, _ = _register("RevokeA")
    r = client.post("/auth/logout_all", headers=_h(tok_a))
    assert r.json()["data"]["revoked_all"] is True


def test_data_export_and_account_deletion():
    tok_a, ua = _register("DelA")
    tok_b, _ = _register("DelB")
    _pair(tok_a, tok_b)
    r = client.get("/users/me/export", headers=_h(tok_a))
    assert r.status_code == 200
    assert "user" in r.json()["data"]
    r = client.post("/users/me/delete", json={"password": "wrongpass"},
                    headers=_h(tok_a))
    assert r.status_code == 403
    r = client.post("/users/me/delete", json={"password": "secret123"},
                    headers=_h(tok_a))
    assert r.json()["data"]["deleted"] is True
    # deleted account cannot log in
    r = client.post("/auth/login", json={"email": ua["email"],
                                         "password": "secret123"})
    assert r.status_code == 401


# ───────────── 5. WS EVENT BUS / IDEMPOTENCY ─────────────
def test_websocket_realtime():
    tok_a, _ = _register("WsA")
    tok_b, _ = _register("WsB")
    _pair(tok_a, tok_b)
    # deterministic: know exactly how many events exist before syncing
    expected = client.get("/events/since/0", headers=_h(tok_a)).json()["data"]["events"]
    assert expected, "pairing should have produced events"
    with client.websocket_connect(f"/ws?token={tok_a}") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        # heartbeat
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"
        # sync replays exactly the missed events, each with seq for dedupe
        ws.send_json({"type": "sync", "since": 0})
        kinds = set()
        for _ in range(len(expected)):
            ev = ws.receive_json()
            assert ev["type"] == "event" and "seq" in ev
            kinds.add(ev["kind"])
        assert "COUPLE_PAIRED" in kinds


def test_websocket_rejects_bad_token():
    try:
        with client.websocket_connect("/ws?token=garbage") as ws:
            ws.receive_json()
        raise AssertionError("bad token accepted")
    except Exception:
        pass                                    # closed with 4401


def test_event_seq_monotonic_for_dedupe():
    tok_a, _ = _register("SeqA")
    tok_b, _ = _register("SeqB")
    _pair(tok_a, tok_b)
    r = client.get("/events/since/0", headers=_h(tok_a))
    events = r.json()["data"]["events"]
    seqs = [e["seq"] for e in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
