import base64
import hashlib
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, Request, status
from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def _get_fernet() -> Fernet:
    """Return a Fernet instance using ENCRYPTION_KEY or a deterministic fallback derived from SECRET_KEY in dev."""
    settings = get_settings()
    key = settings.ENCRYPTION_KEY.strip()
    if key:
        return Fernet(key.encode("utf-8"))
    if settings.ENVIRONMENT == "production":
        raise RuntimeError("ENCRYPTION_KEY must be explicitly configured in production.")
    # Dev-only deterministic derivation so local dev works out of the box
    digest = hashlib.sha256(settings.SECRET_KEY.encode("utf-8")).digest()
    derived_key = base64.urlsafe_b64encode(digest)
    return Fernet(derived_key)


def encrypt_secret(plaintext: str) -> str:
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str) -> str:
    if not ciphertext:
        return ""
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Unable to decrypt stored secret. Check ENCRYPTION_KEY.") from exc


def mask_secret(secret: Optional[str]) -> str:
    if not secret:
        return ""
    if len(secret) <= 8:
        return "****"
    return f"{secret[:4]}...{secret[-4:]}"


def create_access_token(subject: str, expires_delta: Optional[timedelta] = None, extra: Optional[Dict[str, Any]] = None) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode: Dict[str, Any] = {"sub": subject, "exp": expire}
    if extra:
        to_encode.update(extra)
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


class InMemoryRateLimiter:
    """Simple sliding-window rate limiter per client IP."""

    def __init__(self) -> None:
        self._hits: Dict[str, list[float]] = defaultdict(list)

    def check(self, request: Request, limit_per_minute: Optional[int] = None) -> None:
        settings = get_settings()
        limit = limit_per_minute or settings.RATE_LIMIT_PER_MINUTE
        client_ip = request.client.host if request.client else "unknown"
        now = time.time()
        window_start = now - 60.0
        timestamps = [t for t in self._hits[client_ip] if t >= window_start]
        if len(timestamps) >= limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please slow down.",
            )
        timestamps.append(now)
        self._hits[client_ip] = timestamps


rate_limiter = InMemoryRateLimiter()
