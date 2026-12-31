import hashlib
import hmac
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional
from jose import JWTError, jwt
import bcrypt
from pydantic import BaseModel
from app.core.config import settings


BLACKLIST_PREFIX = "token_blacklist:"
RESET_LINK_MINUTES = 60


class TokenPayload(BaseModel):
    jti: str
    sub: str
    exp: datetime
    type: str
    pwd: Optional[str] = None


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def _password_mark(password_hash: str) -> str:
    """Changes whenever the password does, without revealing anything about it."""
    return hmac.new(settings.SECRET_KEY.encode(), password_hash.encode(), hashlib.sha256).hexdigest()[:32]


def _create_token(user, kind: str, lasts: timedelta) -> str:
    payload = {"jti": str(uuid.uuid4()), "sub": user.id, "exp": datetime.now(timezone.utc) + lasts, "type": kind, "pwd": _password_mark(user.password_hash)}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_access_token(user) -> str:
    return _create_token(user, "access", timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))


def create_refresh_token(user) -> str:
    return _create_token(user, "refresh", timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))


def create_reset_token(user) -> str:
    """For a password reset link. Using it changes the password, so it works only once."""
    return _create_token(user, "reset", timedelta(minutes=RESET_LINK_MINUTES))


def made_for_current_password(payload: TokenPayload, user) -> bool:
    """False once the password has changed, which ends every sign-in made before.

    Sign-ins from before tokens carried this have nothing to compare. They are
    accepted, and get it the next time they are renewed.
    """
    if payload.pwd is None:
        return payload.type != "reset"
    return hmac.compare_digest(payload.pwd, _password_mark(user.password_hash))


def decode_token(token: str) -> Optional[TokenPayload]:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        return TokenPayload(**payload)
    except (JWTError, ValueError):
        return None


async def is_token_blacklisted(jti: str) -> bool:
    from app.core.redis import get_redis
    r = await get_redis()
    return await r.exists(f"{BLACKLIST_PREFIX}{jti}") > 0


async def blacklist_token(jti: str, ttl: int):
    from app.core.redis import get_redis
    r = await get_redis()
    await r.setex(f"{BLACKLIST_PREFIX}{jti}", ttl, "1")
