from sqlalchemy import select

from app.core.config import settings
from app.core.database import ensure_storage_directories, session_scope
from app.core.errors import DomainError
from app.integrations.supabase_auth import supabase_auth
from app.models import CandidateProfile, Company, CompanyMembership, IdCounter, User

FIXTURES = [
    ("candidate", "asha@example.com", "Asha R.", "CANDIDATE"),
    ("enrolled_hr", "priya@acmetech.example", "Priya Sharma", "HR"),
    ("non_enrolled_hr", "meera@northstar.example", "Meera Iyer", "HR"),
    ("reviewer", "reviewer@example.com", "Ravi Reviewer", "REVIEWER"),
    ("platform_admin", "admin@example.com", "Avery Admin", "ADMIN"),
]


def password_for(key: str) -> str:
    specific = getattr(settings, f"offertrust_{key}_password", None)
    value = specific or settings.seed_password
    if not value:
        raise DomainError(500, "PROCESSING_FAILED", f"Set SEED_PASSWORD or OFFERTRUST_{key.upper()}_PASSWORD before seeding.")
    return value


def run_seed():
    ensure_storage_directories()
    with session_scope() as db:
        for name in ("OFFER", "VERIFICATION_REQUEST", "CONSENT", "FRAUD_REPORT", "FRAUD_CASE", "APPEAL"):
            if not db.get(IdCounter, name):
                db.add(IdCounter(name=name, next_value=1))
        for key, default_email, full_name, role in FIXTURES:
            email = getattr(settings, f"offertrust_{key}_email") or default_email
            password = password_for(key)
            if db.scalar(select(User).where(User.email == email.lower())):
                continue
            remote = supabase_auth.find_user_by_email(email)
            if not remote:
                remote = supabase_auth.create_confirmed_user(email, password, full_name)
            user = User(email=email.lower(), supabase_auth_user_id=remote["id"], full_name=full_name, role=role, email_verified_at=remote.get("email_confirmed_at") or __import__("app.core.security", fromlist=["iso"]).iso())
            db.add(user)
            db.flush()
            if role == "CANDIDATE":
                db.add(CandidateProfile(user_id=user.id, full_name=full_name, phone="+91-9876543210", location="Indore"))
        acme = db.scalar(select(Company).where(Company.legal_name == "Acme Technologies Private Limited"))
        if not acme:
            acme = Company(legal_name="Acme Technologies Private Limited", brand_name="Acme Technologies", cin="U72900MP2020PTC123456", website="acmetech.example", registered_address="Indore, Madhya Pradesh", state="Madhya Pradesh", industry_class="Software", enrollment_status="ENROLLED")
            db.add(acme)
            db.flush()
        northstar = db.scalar(select(Company).where(Company.legal_name == "Northstar Labs"))
        if not northstar:
            northstar = Company(legal_name="Northstar Labs", brand_name="Northstar", cin="U72900KA2021PTC234567", website="northstar.example", enrollment_status="NON_ENROLLED")
            db.add(northstar)
            db.flush()
        for email, company, membership_role in ((settings.offertrust_enrolled_hr_email, acme, "COMPANY_ADMIN"), (settings.offertrust_non_enrolled_hr_email, northstar, "ISSUER")):
            user = db.scalar(select(User).where(User.email == email.lower()))
            if user and not db.scalar(select(CompanyMembership).where(CompanyMembership.user_id == user.id, CompanyMembership.company_id == company.id)):
                db.add(CompanyMembership(user_id=user.id, company_id=company.id, role=membership_role, approved_by_user_id=user.id))
    print("Seed complete. Demo credentials were supplied through environment variables; no passwords were written to disk.")


if __name__ == "__main__":
    run_seed()
