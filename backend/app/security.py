"""Auth security — JWT access/refresh tokens, password hashing."""
import hashlib
import hmac
import os
import jwt
from datetime import datetime, timedelta, timezone
from fastapi import Depends, HTTPException, Header
from sqlalchemy.orm import Session
from .config import settings
from .database import get_db
from . import models


# Password hashing: PBKDF2-HMAC-SHA256 (stdlib, no native deps)
def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 120_000)
    return salt.hex() + "$" + dk.hex()


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, dk_hex = stored.split("$")
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 120_000)
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


def create_access_token(user_id: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_MINUTES)
    return jwt.encode({"sub": user_id, "exp": exp, "typ": "access"},
                      settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(user_id: str) -> str:
    exp = datetime.now(timezone.utc) + timedelta(days=settings.REFRESH_TOKEN_DAYS)
    return jwt.encode({"sub": user_id, "exp": exp, "typ": "refresh", "jti": os.urandom(8).hex()},
                      settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")


def get_current_user(authorization: str = Header(default=""),
                     db: Session = Depends(get_db)) -> models.User:
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Missing bearer token")
    payload = decode_token(authorization[7:])
    if payload.get("typ") != "access":
        raise HTTPException(401, "Wrong token type")
    user = db.get(models.User, payload["sub"])
    if not user:
        raise HTTPException(401, "User not found")
    return user


def get_couple_for(user: models.User, db: Session) -> models.Couple | None:
    m = db.query(models.CoupleMember).filter_by(user_id=user.id).first()
    return db.get(models.Couple, m.couple_id) if m else None


def require_couple(user: models.User, db: Session) -> models.Couple:
    couple = get_couple_for(user, db)
    if not couple:
        raise HTTPException(403, "Not in a couple yet")
    return couple


def get_partner(user: models.User, couple: models.Couple, db: Session) -> models.User | None:
    m = (db.query(models.CoupleMember)
         .filter(models.CoupleMember.couple_id == couple.id,
                 models.CoupleMember.user_id != user.id).first())
    return db.get(models.User, m.user_id) if m else None
