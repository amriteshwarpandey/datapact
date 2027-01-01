"""Load demo people, applications and consents: python -m app.seed"""

from datetime import timedelta

from sqlalchemy import select

from app import consent, vault
from app.audit import lock_chain, record
from app.config import settings
from app.core.db import SessionLocal, utcnow
from app.core.security import hash_password, hash_secret
from app.models import Application, Policy, User

PASSWORD = "demo-password"
DEMO_SECRET = "dps_demo-secret-for-local-use-only"  # used by examples/demo_app.py
DATA = {
    "profile": {"name": "Rahul Sharma", "email": "rahul@example.com", "birth_date": "1998-04-12", "phone": "+91 00000 00000"},
    "location": {"city": "Pune", "region": "Maharashtra", "country": "India", "coordinates": "18.52, 73.86"},
    "documents": {"identity": "ID card, ends in 4821", "education": "B.Tech Computer Science, 2026", "medical": "Blood group O+"},
    "activity": {"logins": "42 this month", "purchases": "3 this month", "searches": "trail shoes, rain jacket"},
    "preferences": {"language": "English", "theme": "light", "interests": "running, photography", "newsletter": "no"},
}  # fmt: skip
POLICIES = [
    dict(name="Documents need a verified application", explanation="Only verified applications may read documents.",
         resources=["documents"], actions=[], when=[{"attribute": "app.verified", "operator": "eq", "value": False}]),
    dict(name="No advertising with activity history", explanation="Activity history may not be used for advertising.",
         resources=["activity"], actions=[], when=[{"attribute": "purpose", "operator": "contains", "value": "advertis"}]),
]  # fmt: skip


def read(*fields: str) -> dict:
    return {"actions": ["read"], "fields": list(fields) or None}


def seed() -> None:
    if settings.is_production:
        raise SystemExit("The demo accounts have a public password, so they are not created in production.")
    with SessionLocal() as db:
        if db.scalar(select(Policy.id).limit(1)):
            print("Demo data is already there.")
            return
        password = hash_password(PASSWORD)
        people = {
            key: User(email=f"{key}@example.com", name=name, role=role, password_hash=password)
            for key, name, role in (
                ("rahul", "Rahul Sharma", "user"), ("developer", "Nila Labs", "user"),
                ("admin", "Platform Admin", "admin"), ("auditor", "Auditor", "auditor"),
            )
        }  # fmt: skip
        db.add_all([*people.values(), *(Policy(**p) for p in POLICIES)])
        db.flush()

        def app(client_id, name, description, verified, redirect="http://localhost:9100/callback"):
            row = Application(
                owner_id=people["developer"].id, client_id=client_id, name=name, description=description,
                website="https://example.com", redirect_uris=[redirect], verified=verified,
                secret_hash=hash_secret(DEMO_SECRET), created_at=utcnow() - timedelta(days=200),
            )  # fmt: skip
            db.add(row)
            return row

        health = app("app_demo_health", "Stride Health", "Training plans that fit your day", True)
        delivery = app("app_demo_delivery", "QuickDrop", "Same-day delivery in your city", True)
        jobs = app("app_demo_jobs", "HireLoop", "Applies to jobs with your documents", False)
        db.commit()

        rahul = people["rahul"]
        head = lock_chain(db, rahul.id)
        for resource, data in DATA.items():
            vault.write(db, rahul.id, resource, data)
        record(db, head, "vault", "you", change="saved", fields=sorted(DATA))
        db.commit()
        grants = [
            consent.give(db, rahul, health, {"profile": read("name", "birth_date"), "activity": read("logins")},
                         "Build a training plan", {"max_reads_per_day": 20}, 90),
            consent.give(db, rahul, delivery, {"location": read("city", "region"), "profile": read("name", "phone")},
                         "Deliver orders", {"hours": [3, 16]}, 30),
            consent.give(db, rahul, jobs, {"documents": read("education"), "profile": read("name", "email")},
                         "Send job applications", {}, None),
        ]  # fmt: skip
        db.commit()
        for grant, resources in zip(
            grants, (["profile", "activity", "profile"], ["location"], ["profile", "documents"]), strict=True
        ):
            for resource in resources:
                consent.check_access(db, grant.id, resource, "read", "203.0.113.24")
                db.commit()
    print(f"Demo data loaded. Password for every account: {PASSWORD}")
    print("  rahul@example.com      has three consents")
    print("  developer@example.com  owns the three applications")
    print("  admin@example.com, auditor@example.com")


if __name__ == "__main__":
    seed()
