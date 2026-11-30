"""Create the initial admin account (admin cannot self-register).

Usage (from Backend/):
    python -m app.scripts.seed_admin

Credentials come from settings / .env:
    ADMIN_EMAIL (default admin@fyp.com)
    ADMIN_PASSWORD (default Admin1234 — change before deployment)
"""
from sqlalchemy import select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import User, UserRole, UserStatus


def seed() -> None:
    db = SessionLocal()
    try:
        existing = db.execute(select(User).where(User.email == settings.admin_email)).scalars().first()
        if existing is not None:
            if existing.role != UserRole.ADMIN:
                existing.role = UserRole.ADMIN
                db.commit()
                print(f"Promoted {existing.email} to admin")
            else:
                print(f"Admin already exists: {existing.email}")
            return

        admin = User(
            name="Administrator",
            email=settings.admin_email,
            password_hash=hash_password(settings.admin_password),
            role=UserRole.ADMIN,
            status=UserStatus.ACTIVE,
        )
        db.add(admin)
        db.commit()
        print(f"Created admin account: {settings.admin_email}")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
