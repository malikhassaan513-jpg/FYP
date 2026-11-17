"""Create a login account for every seeded provider and link it.

Usage (from Backend/):
    python -m app.scripts.seed_provider_accounts

Default credentials (development only):
    email:    <external_id lowercase>@fyp.com   e.g. plb-1001@fyp.com
    password: Provider123
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models import Provider, User, UserRole, UserStatus

DEFAULT_PASSWORD = "Provider123"


def seed() -> None:
    db: Session = SessionLocal()
    created = 0
    try:
        providers = db.execute(select(Provider)).scalars().all()
        for provider in providers:
            if provider.user_id is not None:
                continue
            email = f"{(provider.external_id or f'provider-{provider.provider_id}').lower()}@fyp.com"
            user = db.execute(select(User).where(User.email == email)).scalars().first()
            if user is None:
                user = User(
                    name=provider.name,
                    email=email,
                    password_hash=hash_password(DEFAULT_PASSWORD),
                    role=UserRole.PROVIDER,
                    status=UserStatus.ACTIVE,
                )
                db.add(user)
                db.flush()
                created += 1
            provider.user_id = user.user_id
        db.commit()
        print(f"Linked {created} new provider account(s); total providers: {len(providers)}")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
