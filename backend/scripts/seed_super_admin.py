"""
Secure Super Admin seed script.
Reads credentials from environment variables (never hardcoded production secrets):
  SUPER_ADMIN_EMAIL
  SUPER_ADMIN_USERNAME
  SUPER_ADMIN_PASSWORD
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.security import hash_password
from app.db.init_db import init_db, provision_user_defaults
from app.db.models import User
from app.db.session import SessionLocal


def seed_super_admin() -> None:
    email = os.environ.get("SUPER_ADMIN_EMAIL", "").strip().lower()
    username = os.environ.get("SUPER_ADMIN_USERNAME", "superadmin").strip()
    password = os.environ.get("SUPER_ADMIN_PASSWORD", "").strip()

    if not email or len(password) < 10:
        raise SystemExit(
            "Error: Set SUPER_ADMIN_EMAIL and SUPER_ADMIN_PASSWORD (min 10 chars) in environment before running."
        )

    init_db()
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.email == email).first()
        if user:
            user.role = "SUPER_ADMIN"
            user.is_admin = True
            user.is_active = True
            user.is_suspended = False
            db.commit()
            print(f"Updated existing user {email} to SUPER_ADMIN.")
        else:
            user = User(
                email=email,
                username=username,
                full_name="Platform Super Admin",
                hashed_password=hash_password(password),
                role="SUPER_ADMIN",
                is_admin=True,
                email_verified=True,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
            provision_user_defaults(db, user)
            print(f"Created SUPER_ADMIN account for {email}.")
    finally:
        db.close()


if __name__ == "__main__":
    seed_super_admin()
