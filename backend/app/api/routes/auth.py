import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, record_audit_log
from app.core.security import create_access_token, hash_password, verify_password
from app.db.init_db import provision_user_defaults
from app.db.models import User
from app.db.session import get_db
from app.schemas.trading import (
    ForgotPasswordRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserCreate,
    UserLogin,
    UserResponse,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserCreate, request: Request, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == payload.email.lower()).first():
        raise HTTPException(status_code=400, detail="Email is already registered.")
    if db.query(User).filter(User.username == payload.username).first():
        raise HTTPException(status_code=400, detail="Username is already taken.")

    is_first_user = db.query(User).count() == 0
    user = User(
        email=payload.email.lower(),
        username=payload.username,
        full_name=payload.full_name,
        hashed_password=hash_password(payload.password),
        role="SUPER_ADMIN" if is_first_user else "TRADER",
        is_admin=is_first_user,
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    provision_user_defaults(db, user)
    record_audit_log(db, user.id, "USER_REGISTER", "user", str(user.id), request=request)

    token = create_access_token(str(user.id), extra={"username": user.username})
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: UserLogin, request: Request, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is disabled.")
    if getattr(user, "is_suspended", False):
        raise HTTPException(status_code=403, detail="Account is suspended.")

    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    provision_user_defaults(db, user)
    record_audit_log(db, user.id, "USER_LOGIN", "user", str(user.id), request=request)

    token = create_access_token(str(user.id), extra={"username": user.username})
    return TokenResponse(access_token=token, user=UserResponse.model_validate(user))


@router.get("/me", response_model=UserResponse)
def me(current_user: User = Depends(get_current_user)):
    return current_user


@router.post("/forgot-password")
def forgot_password(payload: ForgotPasswordRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user:
        return {"ok": True, "message": "If the email exists, a reset token has been generated."}
    raw_token = secrets.token_urlsafe(16)
    user.reset_token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    user.reset_token_expires = datetime.now(timezone.utc) + timedelta(minutes=30)
    db.commit()
    # In production, dispatch via SMTP; never expose in production logs
    return {"ok": True, "message": "Password reset requested. Check your email.", "dev_reset_token": raw_token}


@router.post("/reset-password")
def reset_password(payload: ResetPasswordRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == payload.email.lower()).first()
    if not user or not user.reset_token_hash or not user.reset_token_expires:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token.")
    exp = user.reset_token_expires.replace(tzinfo=timezone.utc) if user.reset_token_expires.tzinfo is None else user.reset_token_expires
    if datetime.now(timezone.utc) > exp:
        raise HTTPException(status_code=400, detail="Reset token expired.")
    expected_hash = hashlib.sha256(payload.token.encode("utf-8")).hexdigest()
    if not secrets.compare_digest(expected_hash, user.reset_token_hash):
        raise HTTPException(status_code=400, detail="Invalid reset token.")
    user.hashed_password = hash_password(payload.new_password)
    user.reset_token_hash = None
    user.reset_token_expires = None
    db.commit()
    return {"ok": True, "message": "Password updated successfully."}


@router.post("/verify-email")
def verify_email(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    current_user.email_verified = True
    db.commit()
    return {"ok": True, "email_verified": True}
