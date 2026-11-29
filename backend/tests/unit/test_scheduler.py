import asyncio
import threading
from contextlib import contextmanager
from datetime import timedelta

import app.main as main
import app.workers.runner as runner
from app.core.audit import dump
from app.core.security import iso, utcnow
from app.models import Offer, User, VerificationRequest


def test_scheduler_enqueues_expiry_job_on_every_interval(db_session, monkeypatch):
    candidate = User(email="scheduler@example.com", supabase_auth_user_id="scheduler", full_name="Scheduler", role="CANDIDATE")
    db_session.add(candidate)
    db_session.flush()
    offer = Offer(
        offer_trust_id="OT-2026-900030",
        candidate_user_id=candidate.id,
        company_legal_name_submitted="Acme",
        candidate_full_name_submitted=candidate.full_name,
        job_title="Engineer",
        currency="INR",
        issue_date="2026-11-29",
        submission_source="STRUCTURED",
    )
    db_session.add(offer)
    db_session.flush()
    request = VerificationRequest(
        request_display_id="VR-2026-900030",
        offer_id=offer.id,
        created_by_user_id=candidate.id,
        recipient_email="hr@example.com",
        channel_source="CANDIDATE_PROVIDED",
        requested_fields_json=dump(["job_title"]),
        purpose="Confirmation",
        state="AWAITING_RESPONSE",
        expires_at=iso(utcnow() - timedelta(seconds=1)),
    )
    db_session.add(request)
    db_session.commit()

    @contextmanager
    def scope():
        yield db_session
        db_session.commit()

    monkeypatch.setattr(runner, "session_scope", scope)
    monkeypatch.setattr(main, "ensure_storage_directories", lambda: None)
    enqueue_calls = []
    run_calls = []
    second_run_done = threading.Event()

    def enqueue():
        enqueue_calls.append(1)
        runner.enqueue_expiry_job()

    def run():
        run_calls.append(1)
        runner.run_pending_jobs(limit=10)
        if len(run_calls) == 2:
            second_run_done.set()

    monkeypatch.setattr(main, "enqueue_expiry_job", enqueue)
    monkeypatch.setattr(main, "run_pending_jobs", run)

    original_sleep = asyncio.sleep
    sleep_calls = []
    stop_sleep = asyncio.Event()

    async def controlled_sleep(seconds):
        sleep_calls.append(seconds)
        if len(run_calls) >= 2:
            await stop_sleep.wait()
            return
        await original_sleep(0)

    monkeypatch.setattr(main.asyncio, "sleep", controlled_sleep)

    async def scenario():
        async with main.lifespan(main.app):
            awaited = await asyncio.to_thread(second_run_done.wait, 5)
            assert awaited

    asyncio.run(scenario())
    db_session.expire_all()
    assert db_session.get(VerificationRequest, request.id).state == "EXPIRED"
    assert len(enqueue_calls) == 2
    assert len(run_calls) == 2
