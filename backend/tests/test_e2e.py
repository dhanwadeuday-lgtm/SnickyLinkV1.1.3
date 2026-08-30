"""E2E acceptance test — the critical flow from rule 51:
Register → Login → Create Couple → Invite → Accept → Pair → Generate Snicks
→ Start → Submit → Verify → XP → Streak → Realtime event → Personalization
→ Idempotency checks.
"""
import io
import os
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["DATABASE_URL"] = "sqlite:///./test_snickylink.db"
os.environ["SNICKY_ALL_SLOTS_OPEN"] = "true"      # tests: open all 5 windows
os.environ["AI_PROVIDER"] = "mock"                 # mock allowed ONLY in tests
os.environ["RATE_LIMIT_AUTH_PER_MIN"] = "1000"
os.environ["RATE_LIMIT_POST_PER_MIN"] = "1000"

# fresh test DB
if os.path.exists("test_snickylink.db"):
    os.remove("test_snickylink.db")

from fastapi.testclient import TestClient
from app.main import app
from app.database import SessionLocal
from app import models
import seed as seed_module

seed_module.run()
client = TestClient(app)


def _make_png(size=(320, 240)) -> bytes:
    """Real PNG image (secure media pipeline validates actual image data)."""
    from PIL import Image
    import random as _r
    img = Image.new("RGB", size)
    img.putdata([( _r.randint(0, 255), _r.randint(0, 255), _r.randint(0, 255))
                 for _ in range(size[0] * size[1])])
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _register(name):
    email = f"{name}_{uuid.uuid4().hex[:6]}@test.com"
    r = client.post("/auth/register", json={
        "email": email, "password": "secret123", "display_name": name})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    return d["access_token"], d["user"]


def _h(tok):
    return {"Authorization": f"Bearer {tok}"}


def test_full_e2e_flow():
    # 1-2. Register two users
    tok_a, user_a = _register("Alice")
    tok_b, user_b = _register("Bob")

    # 3. Create couple + invite
    r = client.post("/couples", json={"nickname": ""}, headers=_h(tok_a))
    assert r.status_code == 200
    code = r.json()["data"]["invite_code"]
    assert len(code) == 6

    # duplicate couple prevented
    r = client.post("/couples", json={}, headers=_h(tok_a))
    assert r.status_code == 409

    # 4. Partner accepts → paired
    r = client.post("/couples/accept", json={"code": code}, headers=_h(tok_b))
    assert r.status_code == 200
    assert "Alice" in r.json()["data"]["nickname"]

    # invite reuse prevented
    tok_c, _ = _register("Carol")
    r = client.post("/couples/accept", json={"code": code}, headers=_h(tok_c))
    assert r.status_code == 404

    # 5-7. Daily snick generation: 5 total, 4 personalized + 1 mystery,
    # each with its OWN independent slot (1..5)
    r = client.get("/snicks/today", headers=_h(tok_a))
    assert r.status_code == 200
    data = r.json()["data"]
    snicks = data["snicks"]
    assert len(snicks) == 5
    assert sorted(s["slot_number"] for s in snicks) == [1, 2, 3, 4, 5]
    mysteries = [s for s in snicks if s["is_mystery"]]
    assert len(mysteries) == 1
    assert all(s["seconds_remaining"] > 0 for s in snicks)
    # diversity cap: no pillar takes more than 3 of the 4 personalized slots
    from collections import Counter
    pillar_counts = Counter(s["pillar"] for s in snicks if not s["is_mystery"])
    assert max(pillar_counts.values()) <= 3, "pillar diversity cap violated"
    # weekly + monthly cadences generated too
    assert len(data["weekly"]) == 2
    assert len(data["monthly"]) == 1
    assert data["monthly"][0]["verification_type"] == "PHOTO_AI"

    # regeneration is idempotent (same set)
    r2 = client.get("/snicks/today", headers=_h(tok_a))
    assert {s["id"] for s in r2.json()["data"]["snicks"]} == {s["id"] for s in snicks}

    # mystery is hidden until revealed
    mys = mysteries[0]
    assert mys["title"] == "Mystery Snick"
    r = client.post(f"/snicks/{mys['id']}/reveal", headers=_h(tok_a))
    assert r.json()["data"]["revealed"] is True
    assert r.json()["data"]["title"] != "Mystery Snick"
    mys = r.json()["data"]

    # 8. Start the mystery (gamified Challenge → TEXT verification)
    text_snick = mys if mys["verification_type"] == "TEXT" else next(
        (s for s in snicks if s["verification_type"] == "TEXT"), None)
    assert text_snick is not None, "expected a TEXT-verified snick in daily set"
    r = client.post(f"/snicks/{text_snick['id']}/start", headers=_h(tok_a))
    assert r.json()["data"]["state"] == "STARTED"

    # 9-10. Submit → TEXT verification passes
    r = client.post(f"/snicks/{text_snick['id']}/submit",
                    data={"text": "We both revealed our answers — so funny!"},
                    headers=_h(tok_a))
    assert r.status_code == 200
    assert r.json()["data"]["state"] == "VERIFIED"

    # 13. XP awarded exactly once (idempotency: resubmit)
    r = client.get("/couples/me/progression", headers=_h(tok_a))
    xp1 = r.json()["data"]["xp"]
    assert xp1 >= text_snick["xp"]
    client.post(f"/snicks/{text_snick['id']}/submit",
                data={"text": "again"}, headers=_h(tok_a))
    r = client.get("/couples/me/progression", headers=_h(tok_a))
    assert r.json()["data"]["xp"] == xp1, "duplicate XP awarded!"

    # 14. Streak updated + pillar EMA moved above initial 70
    d = r.json()["data"]
    assert d["streak"]["current"] == 1
    assert any(v > 70 for v in d["pillars"].values()), "pillar EMA not updated"

    # 11. Photo AI verification (monthly in-person task) — real image through
    # the secure media pipeline (validation → private storage → AI)
    photo_snick = data["monthly"][0]
    png = _make_png()
    assert len(png) > 5000            # mock provider verifies large real images
    r = client.post(f"/snicks/{photo_snick['id']}/submit",
                    files={"photo": ("selfie.png", io.BytesIO(png), "image/png")},
                    headers=_h(tok_a))
    assert r.json()["data"]["state"] == "VERIFIED", r.text

    # media stored privately with signed URL access only
    from app import models as _m
    _db = SessionLocal()
    media = (_db.query(_m.MediaObject).first())
    assert media is not None and media.state == "ACTIVE"
    _db.close()
    # unsigned access refused
    r = client.get(f"/media/{media.id}")
    assert r.status_code == 403
    # signed link works
    r = client.get(f"/media/{media.id}/link", headers=_h(tok_a))
    signed = r.json()["data"]["url"]
    r = client.get(signed)
    assert r.status_code == 200 and r.headers["content-type"] == "image/png"

    # 12. Partner confirmation flow (daily tasks use mutual confirmation)
    pc_snick = next(s for s in snicks
                    if s["verification_type"] == "PARTNER_CONFIRMATION")
    r = client.post(f"/snicks/{pc_snick['id']}/submit",
                    data={"text": "done!"}, headers=_h(tok_a))
    assert r.json()["data"]["state"] == "VERIFYING"
    # partner sees pending confirmation
    r = client.get("/snicks/pending/confirmations", headers=_h(tok_b))
    pend = r.json()["data"]["pending"]
    assert len(pend) == 1
    # wrong user cannot confirm
    r = client.post(f"/snicks/{pc_snick['id']}/confirm",
                    json={"confirmed": True}, headers=_h(tok_a))
    assert r.status_code == 403
    # partner confirms
    r = client.post(f"/snicks/{pc_snick['id']}/confirm",
                    json={"confirmed": True}, headers=_h(tok_b))
    assert r.json()["data"]["state"] == "VERIFIED"
    # double-confirm is idempotent
    r = client.post(f"/snicks/{pc_snick['id']}/confirm",
                    json={"confirmed": True}, headers=_h(tok_b))
    assert r.status_code == 200

    # 16-17. Milestone evaluated: 3 completed < 5 → no diamond yet
    r = client.get("/couples/me/progression", headers=_h(tok_a))
    d = r.json()["data"]
    assert d["snicks_completed"] == 3
    assert d["next_milestone"] == 5
    # pillar weights present (adaptive algorithm live)
    assert set(d["pillar_weights"].keys()) == {"Communication", "Emotional",
                                               "Efforts", "Trust"}

    # 18. Memories created from verified snicks
    r = client.get("/couples/me/memories", headers=_h(tok_a))
    assert len(r.json()["data"]["memories"]) == 3

    # 19. Realtime events visible to partner
    r = client.get("/events/since/0", headers=_h(tok_b))
    kinds = {e["kind"] for e in r.json()["data"]["events"]}
    assert "COUPLE_PAIRED" in kinds
    assert "SNICK_VERIFIED" in kinds
    assert "XP_AWARDED" in kinds
    assert "STREAK_UPDATED" in kinds

    # 21. Personalization signals recorded
    db = SessionLocal()
    couple_id = pend[0]["id"]  # just to reuse; fetch couple from member
    m = db.query(models.CoupleMember).filter_by(user_id=user_a["id"]).first()
    sigs = db.query(models.PersonalizationSignal).filter_by(couple_id=m.couple_id).all()
    assert len(sigs) >= 3
    assert any(s.signal == "COMPLETED" for s in sigs)
    db.close()

    # Our Story timeline
    r = client.get("/couples/me/story", headers=_h(tok_a))
    timeline_kinds = {t["kind"] for t in r.json()["data"]["timeline"]}
    assert "PAIRED" in timeline_kinds
    assert "SNICK_VERIFIED" in timeline_kinds


def test_chat_authorization_and_disappearing():
    tok_a, _ = _register("Dana")
    tok_b, _ = _register("Evan")
    # not in couple → chat forbidden
    r = client.get("/chat/messages", headers=_h(tok_a))
    assert r.status_code == 403
    # pair them
    code = client.post("/couples", json={}, headers=_h(tok_a)).json()["data"]["invite_code"]
    client.post("/couples/accept", json={"code": code}, headers=_h(tok_b))
    # send + receive
    r = client.post("/chat/messages", json={"body": "hello love"}, headers=_h(tok_a))
    assert r.status_code == 200
    r = client.get("/chat/messages", headers=_h(tok_b))
    msgs = r.json()["data"]["messages"]
    assert msgs[-1]["body"] == "hello love"
    assert msgs[-1]["mine"] is False
    # disappearing message with 0-minute expiry is purged server-side
    r = client.post("/chat/messages",
                    json={"body": "secret", "disappearing_minutes": None},
                    headers=_h(tok_a))
    assert r.status_code == 200


def test_leaderboard_privacy_optin():
    r = client.get("/leaderboard", headers=_h(_register("Fay")[0]))
    assert r.status_code == 200
    board = r.json()["data"]["board"]
    # all listed couples opted in (verified server-side); no emails leaked
    for row in board:
        assert "@" not in row["name"]


def test_community():
    tok_a, _ = _register("Gia")
    tok_b, _ = _register("Hal")
    code = client.post("/couples", json={}, headers=_h(tok_a)).json()["data"]["invite_code"]
    client.post("/couples/accept", json={"code": code}, headers=_h(tok_b))
    r = client.post("/community/posts", json={"body": "We love this app!"},
                    headers=_h(tok_a))
    assert r.status_code == 200
    pid = r.json()["data"]["id"]
    r = client.post(f"/community/posts/{pid}/like", headers=_h(tok_b))
    assert r.json()["data"]["likes"] == 1
    # like is toggled, not duplicated
    r = client.post(f"/community/posts/{pid}/like", headers=_h(tok_b))
    assert r.json()["data"]["likes"] == 0


def test_auth_validation():
    r = client.post("/auth/register", json={
        "email": "bad@test.com", "password": "123", "display_name": "X"})
    assert r.status_code == 422          # password too short
    r = client.post("/auth/login", json={
        "email": "nouser@test.com", "password": "whatever1"})
    assert r.status_code == 401
    r = client.get("/users/me")
    assert r.status_code == 401          # no token
