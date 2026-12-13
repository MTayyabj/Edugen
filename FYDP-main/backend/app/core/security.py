"""Password hashing and signed access/refresh token helpers."""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

from jose import JWTError, jwt
from pwdlib import PasswordHash

from app.core.config import settings

ALGORITHM = "HS256"
password_hash = PasswordHash.recommended()


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)


def issue_token(user_id: str, token_type: str, expires_delta: timedelta) -> tuple[str, str, datetime]:
    now = datetime.now(timezone.utc)
    expires = now + expires_delta
    token_id = str(uuid4()) if token_type == "refresh" else ""
    claims = {"sub": user_id, "type": token_type, "iat": now, "exp": expires}
    if token_id:
        claims["jti"] = token_id
    token = jwt.encode(claims, settings.jwt_secret_key.get_secret_value(), algorithm=ALGORITHM)
    return token, token_id, expires


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.jwt_secret_key.get_secret_value(), algorithms=[ALGORITHM])
    except JWTError as exc:
        raise ValueError("Invalid or expired token") from exc
