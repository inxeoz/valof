import os

os.environ.setdefault("APP_JWT_SECRET", "test-only-signing-secret-with-enough-length")
os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", "test-publishable")
os.environ.setdefault("SUPABASE_SECRET_KEY", "test-secret")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.database import get_db
from app.main import app
from app.models import Base, User


@pytest.fixture
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.sqlite3'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(db_session, monkeypatch):
    import app.main as main
    monkeypatch.setattr(main, "run_pending_jobs", lambda: None)
    monkeypatch.setattr(main, "enqueue_expiry_job", lambda: None)
    import app.api.v1.offers as offers_router
    monkeypatch.setattr(offers_router, "run_job", lambda _job_id: None)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def candidate(db_session):
    user = User(email="candidate@example.com", supabase_auth_user_id="candidate-supabase", full_name="Candidate", role="CANDIDATE", email_verified_at="2026-11-29T00:00:00Z")
    db_session.add(user)
    db_session.commit()
    return user


@pytest.fixture
def hr(db_session):
    user = User(email="hr@example.com", supabase_auth_user_id="hr-supabase", full_name="HR Person", role="HR", email_verified_at="2026-11-29T00:00:00Z")
    db_session.add(user)
    db_session.commit()
    return user
