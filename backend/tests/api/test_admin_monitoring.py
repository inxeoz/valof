from datetime import timedelta

from app.core.audit import dump, load
from app.core.security import create_session_token, iso, utcnow
from app.integrations.supabase_auth import supabase_auth
from app.models import (
    Appeal,
    AuditLog,
    Company,
    CompanyMembership,
    FraudCase,
    FraudRegistryFinding,
    FraudReport,
    Offer,
    ReviewFlag,
    User,
    VerificationEvidence,
)
from app.schemas import FraudDecision
from app.services.review import fraud_decision


def authenticate(client, user):
    token, csrf, _expires = create_session_token(user)
    client.cookies.set("ot_session", token)
    client.cookies.set("ot_csrf", csrf)
    return {"X-CSRF-Token": csrf}


def make_admin(db_session, email="admin-monitor@example.com"):
    admin = User(email=email, supabase_auth_user_id=email, full_name="Monitoring Admin", role="ADMIN", email_verified_at=iso())
    db_session.add(admin)
    db_session.commit()
    return admin


def make_company(db_session, legal_name, cin, **fields):
    company = Company(legal_name=legal_name, cin=cin, **fields)
    db_session.add(company)
    db_session.flush()
    return company


def make_reviewer(db_session, email="reviewer-registry@example.com"):
    reviewer = User(email=email, supabase_auth_user_id=email, full_name="Registry Reviewer", role="REVIEWER", email_verified_at=iso())
    db_session.add(reviewer)
    db_session.commit()
    return reviewer


def make_offer(db_session, candidate, trust_id):
    offer = Offer(
        offer_trust_id=trust_id, candidate_user_id=candidate.id,
        company_legal_name_submitted="Acme Technologies", candidate_full_name_submitted=candidate.full_name,
        job_title="Software Engineer", issue_date="2026-11-29", submission_source="STRUCTURED",
    )
    db_session.add(offer)
    db_session.flush()
    return offer


def make_evidence(db_session, offer, source_ref):
    evidence = VerificationEvidence(
        offer_id=offer.id, source_type="GOVAPI", source_ref=source_ref, field_name="CIN_MATCH",
        summary="Company snapshot", limitation="Snapshot evidence only.",
    )
    db_session.add(evidence)
    db_session.flush()
    return evidence


def make_report(db_session, offer, reporter, evidence, display_id, state="REPORTED"):
    report = FraudReport(
        report_display_id=display_id, offer_id=offer.id, reporter_user_id=reporter.id,
        subject_type="OFFER", subject_id=offer.id, allegation="The offer letter does not match the issuer record.",
        evidence_json=dump([evidence.id] if evidence else []), state=state,
    )
    db_session.add(report)
    db_session.flush()
    return report


def make_case(db_session, report, assignee, display_id, state="UNDER_REVIEW"):
    case = FraudCase(
        case_display_id=display_id, report_id=report.id, subject_type=report.subject_type,
        subject_id=report.subject_id, assigned_reviewer_user_id=assignee.id if assignee else None,
        state=state, evidence_json=report.evidence_json,
    )
    db_session.add(case)
    db_session.flush()
    return case


def test_company_list_is_admin_only_with_filters_counts_and_safe_fields(client, db_session, hr):
    admin = make_admin(db_session)
    acme = make_company(
        db_session, "Acme Technologies Private Limited", "U11111MP2020PTC111111",
        brand_name="Acme", enrollment_status="ENROLLED", snapshot_status="MATCH",
        snapshot_dataset_date="2026-11-01", snapshot_retrieved_at=None,
    )
    northstar = make_company(db_session, "Northstar Services", "U22222MP2020PTC222222", enrollment_status="PENDING")
    second_hr = User(email="inactive@example.com", supabase_auth_user_id="inactive", full_name="Inactive HR", role="HR", email_verified_at=iso())
    db_session.add(second_hr)
    db_session.flush()
    db_session.add_all([
        CompanyMembership(user_id=hr.id, company_id=acme.id, role="COMPANY_ADMIN", is_active=True),
        CompanyMembership(user_id=second_hr.id, company_id=acme.id, role="ISSUER", is_active=False),
    ])
    db_session.commit()

    assert client.get("/api/v1/companies").status_code == 401
    assert client.get("/api/v1/companies", headers=authenticate(client, hr)).status_code == 403

    response = client.get("/api/v1/companies", headers=authenticate(client, admin))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert body["limit"] == 20 and body["offset"] == 0
    acme_row = next(item for item in body["items"] if item["id"] == acme.id)
    assert acme_row["legal_name"] == acme.legal_name
    assert acme_row["brand_name"] == "Acme" and acme_row["cin"] == acme.cin
    assert acme_row["enrollment_status"] == "ENROLLED" and acme_row["snapshot_status"] == "MATCH"
    assert acme_row["snapshot_dataset_date"] == "2026-11-01" and acme_row["snapshot_retrieved_at"] is None
    assert acme_row["membership_count"] == 2 and acme_row["active_membership_count"] == 1
    assert acme_row["snapshot_caveat"] == "Company snapshot evidence; not live MCA21 and not offer issuance evidence."
    northstar_row = next(item for item in body["items"] if item["id"] == northstar.id)
    assert northstar_row["membership_count"] == 0 and northstar_row["active_membership_count"] == 0

    admin_headers = authenticate(client, admin)
    assert client.get("/api/v1/companies?legal_name=acme", headers=admin_headers).json()["total"] == 1
    assert client.get("/api/v1/companies?cin=U22222", headers=admin_headers).json()["total"] == 1
    assert client.get("/api/v1/companies?search=technologies", headers=admin_headers).json()["total"] == 1
    assert client.get("/api/v1/companies?search=u11111", headers=admin_headers).json()["total"] == 1
    paged = client.get("/api/v1/companies?limit=1&offset=1", headers=admin_headers).json()
    assert paged["total"] == 2 and len(paged["items"]) == 1 and paged["offset"] == 1


def test_admin_user_filters_and_confirmed_hr_membership(client, db_session, monkeypatch, candidate):
    admin = make_admin(db_session)
    company = make_company(db_session, "Acme Technologies", "U33333MP2020PTC333333")
    db_session.commit()
    created_ids = iter(["remote-1", "remote-2"])
    monkeypatch.setattr(supabase_auth, "find_user_by_email", lambda _email: None)
    monkeypatch.setattr(supabase_auth, "create_confirmed_user", lambda *_args: {"id": next(created_ids)})

    headers = authenticate(client, admin)
    response = client.post("/api/v1/admin/users", headers=headers, json={
        "email": "new-admin-hr@example.com", "password": "StrongPass123", "full_name": "New Admin HR",
        "role": "HR", "company_id": company.id, "membership_role": "COMPANY_ADMIN",
    })
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email"] == "new-admin-hr@example.com" and body["role"] == "HR"
    assert body["company_id"] == company.id and body["membership_role"] == "COMPANY_ADMIN"
    assert body["email_verified_at"] and body["created_at"]
    membership = db_session.query(CompanyMembership).filter_by(user_id=body["user_id"], company_id=company.id).one()
    assert membership.role == "COMPANY_ADMIN" and membership.is_active is True

    default_response = client.post("/api/v1/admin/users", headers=headers, json={
        "email": "default-hr@example.com", "password": "StrongPass123", "full_name": "Default HR",
        "role": "HR", "company_id": company.id,
    })
    assert default_response.status_code == 201, default_response.text
    assert default_response.json()["membership_role"] == "COMPANY_ADMIN"

    rejected = client.post("/api/v1/admin/users", headers=headers, json={
        "email": "bad-reviewer@example.com", "password": "StrongPass123", "full_name": "Bad Reviewer",
        "role": "REVIEWER", "membership_role": "COMPANY_ADMIN",
    })
    assert rejected.status_code == 400
    assert rejected.json()["error"]["code"] == "VALIDATION_FAILED"

    listing = client.get("/api/v1/admin/users?role=HR&is_active=true&search=new%20admin", headers=headers).json()
    assert listing["total"] == 1
    listed = listing["items"][0]
    assert listed["id"] == body["user_id"] and listed["full_name"] == "New Admin HR"
    assert listed["email"] == body["email"] and listed["role"] == "HR"
    assert listed["company_id"] == company.id and listed["is_active"] is True
    assert listed["email_verified_at"] == body["email_verified_at"]
    assert client.get("/api/v1/admin/users?role=CANDIDATE&search=Candidate", headers=headers).json()["total"] == 1
    assert client.get("/api/v1/admin/users?is_active=false", headers=headers).json()["total"] == 0
    assert client.get("/api/v1/admin/users", headers=authenticate(client, candidate)).status_code == 403


def test_existing_supabase_user_is_confirmed_before_admin_creates_account(client, db_session, monkeypatch):
    admin = make_admin(db_session, "admin-confirm@example.com")
    confirmed = []
    monkeypatch.setattr(supabase_auth, "find_user_by_email", lambda _email: {"id": "existing-remote"})
    monkeypatch.setattr(supabase_auth, "confirm_user", lambda user_id: confirmed.append(user_id))
    monkeypatch.setattr(supabase_auth, "create_confirmed_user", lambda *_args: (_ for _ in ()).throw(AssertionError("unexpected create")))

    response = client.post("/api/v1/admin/users", headers=authenticate(client, admin), json={
        "email": "existing@example.com", "password": "StrongPass123", "full_name": "Existing User", "role": "REVIEWER",
    })
    assert response.status_code == 201, response.text
    assert confirmed == ["existing-remote"]
    assert response.json()["email_verified_at"]


def test_admin_login_opens_admin_workspace(client, db_session, monkeypatch):
    admin = User(email="workspace-admin@example.com", supabase_auth_user_id="workspace-remote", full_name="Workspace Admin", role="ADMIN", email_verified_at=iso())
    db_session.add(admin)
    db_session.commit()
    monkeypatch.setattr(supabase_auth, "login", lambda email, password: {
        "user": {"id": "workspace-remote", "email": email, "user_metadata": {"full_name": admin.full_name}, "email_confirmed_at": iso()},
        "refresh_token": "refresh-token",
    })
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    response = client.post("/api/v1/auth/login", headers={"X-CSRF-Token": csrf}, json={"email": admin.email, "password": "StrongPass123"})
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "ADMIN"
    assert response.json()["workspace"] == "/admin"


def test_reviewer_opens_report_as_assigned_case_and_preserves_report(client, db_session, candidate):
    reviewer = make_reviewer(db_session)
    admin = make_admin(db_session, "case-admin@example.com")
    offer = make_offer(db_session, candidate, "OT-2026-970001")
    evidence = make_evidence(db_session, offer, "cin:970001")
    report = make_report(db_session, offer, candidate, evidence, "FR-2026-970001")
    db_session.commit()

    response = client.post(
        f"/api/v1/fraud-reports/{report.id}/case",
        headers=authenticate(client, reviewer),
        json={"assignee_user_id": reviewer.id},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["state"] == "UNDER_REVIEW" and body["assigned_reviewer_user_id"] == reviewer.id
    case = db_session.query(FraudCase).one()
    assert case.report_id == report.id and case.state == "UNDER_REVIEW"
    assert case.subject_type == "OFFER" and case.subject_id == offer.id
    assert case.assigned_reviewer_user_id == reviewer.id
    assert load(case.evidence_json) == [evidence.id]
    assert report.state == "UNDER_REVIEW" and report.offer_id == offer.id
    assert load(report.evidence_json) == [evidence.id]
    assert offer.authenticity_status == "PENDING_VERIFICATION"
    audit_row = db_session.query(AuditLog).filter_by(action="FRAUD_CASE_OPENED").one()
    assert audit_row.actor_user_id == reviewer.id and audit_row.actor_type == "REVIEWER"

    duplicate = client.post(
        f"/api/v1/fraud-reports/{report.id}/case",
        headers=authenticate(client, admin),
        json={"assignee_user_id": reviewer.id},
    )
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "CONFLICT"
    denied = client.post(
        f"/api/v1/fraud-reports/{report.id}/case",
        headers=authenticate(client, candidate),
        json={"assignee_user_id": reviewer.id},
    )
    assert denied.status_code == 403

    second_report = make_report(db_session, offer, candidate, evidence, "FR-2026-970002")
    db_session.commit()
    unassigned = client.post(
        f"/api/v1/fraud-reports/{second_report.id}/case",
        headers=authenticate(client, admin),
        json={},
    )
    assert unassigned.status_code == 400 and unassigned.json()["error"]["code"] == "VALIDATION_FAILED"


def test_registry_findings_are_restricted_to_assigned_reviewers_and_admin(client, db_session, candidate, hr):
    reviewer = make_reviewer(db_session)
    other_reviewer = make_reviewer(db_session, "other-registry-reviewer@example.com")
    admin = make_admin(db_session, "registry-admin@example.com")
    offer = make_offer(db_session, candidate, "OT-2026-970003")
    evidence = make_evidence(db_session, offer, "cin:970003")
    report = make_report(db_session, offer, candidate, evidence, "FR-2026-970003")
    case = make_case(db_session, report, reviewer, "FC-2026-970003")
    db_session.commit()

    fraud_decision(db_session, reviewer, case, FraudDecision(decision="SUBSTANTIATED", reason="Authenticated issuer denied the stated terms."))
    finding = db_session.query(FraudRegistryFinding).one()
    assert finding.case_id == case.id and finding.active is True
    assert finding.reviewer_user_id == reviewer.id and finding.finding == case.finding_text
    assert load(finding.evidence_references) == [evidence.id]

    assert client.get("/api/v1/admin/registry-findings", headers=authenticate(client, candidate)).status_code == 403
    assert client.get("/api/v1/admin/registry-findings", headers=authenticate(client, hr)).status_code == 403
    unassigned = client.get("/api/v1/admin/registry-findings", headers=authenticate(client, other_reviewer))
    assert unassigned.status_code == 200 and unassigned.json()["total"] == 0
    assigned = client.get("/api/v1/admin/registry-findings", headers=authenticate(client, reviewer))
    assert assigned.status_code == 200, assigned.text
    row = assigned.json()["items"][0]
    assert row["case_id"] == case.id and row["subject_id"] == offer.id and row["active"] is True
    assert row["finding"] == case.finding_text and row["evidence_references"] == [evidence.id]
    assert row["reviewer_user_id"] == reviewer.id
    assert client.get("/api/v1/admin/registry-findings", headers=authenticate(client, admin)).json()["total"] == 1

    access_logs = db_session.query(AuditLog).filter_by(action="REGISTRY_FINDINGS_ACCESSED").all()
    assert len(access_logs) == 5
    assert {row.actor_user_id for row in access_logs} == {reviewer.id, other_reviewer.id, admin.id, candidate.id, hr.id}
    assert {load(row.metadata_json)["granted"] for row in access_logs} == {True, False}


def test_appeal_outcomes_close_case_and_update_registry(client, db_session, candidate):
    reviewer = make_reviewer(db_session)
    for index, (decision, final_state) in enumerate((("UPHELD", "CLOSED_UPHELD"), ("OVERTURNED", "CLOSED_OVERTURNED"))):
        suffix = f"97001{index}"
        offer = make_offer(db_session, candidate, f"OT-2026-{suffix}")
        evidence = make_evidence(db_session, offer, f"cin:{suffix}")
        report = make_report(db_session, offer, candidate, evidence, f"FR-2026-{suffix}")
        case = make_case(db_session, report, reviewer, f"FC-2026-{suffix}")
        db_session.commit()

        fraud_decision(db_session, reviewer, case, FraudDecision(decision="SUBSTANTIATED", reason="The issuer record contradicts the submitted offer."))
        appeal_response = client.post(
            f"/api/v1/fraud-cases/{case.id}/appeal",
            headers=authenticate(client, candidate),
            json={"grounds": "The matching issuance record was provided during review."},
        )
        assert appeal_response.status_code == 201, appeal_response.text
        appeal = db_session.query(Appeal).filter_by(case_id=case.id).one()
        assert case.state == "APPEALED" and report.state == "APPEALED"

        response = client.post(
            f"/api/v1/fraud-cases/{case.id}/decision",
            headers=authenticate(client, reviewer),
            json={"decision": decision, "reason": "The appeal was reviewed against the recorded evidence."},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["state"] == final_state and body["appeal_state"] == final_state
        assert body["registry_visible"] is (decision == "UPHELD")
        assert case.state == final_state and report.state == final_state and appeal.state == final_state
        finding = db_session.query(FraudRegistryFinding).filter_by(case_id=case.id).one()
        assert finding.active is (decision == "UPHELD")
        assert finding.finding == "The issuer record contradicts the submitted offer."


def test_appeal_endpoint_returns_same_404_for_unknown_unrelated_and_unappealable(client, db_session, candidate):
    other_candidate = User(
        email="other-appeal@example.com", supabase_auth_user_id="other-appeal",
        full_name="Other Candidate", role="CANDIDATE", email_verified_at=iso(),
    )
    reviewer = make_reviewer(db_session)
    offer = make_offer(db_session, candidate, "OT-2026-970010")
    evidence = make_evidence(db_session, offer, "cin:970010")
    report = make_report(db_session, offer, candidate, evidence, "FR-2026-970010")
    case = make_case(db_session, report, reviewer, "FC-2026-970010", state="SUBSTANTIATED")
    case.notified_at = iso()
    second_offer = make_offer(db_session, candidate, "OT-2026-970011")
    second_report = make_report(db_session, second_offer, candidate, evidence, "FR-2026-970011")
    open_case = make_case(db_session, second_report, reviewer, "FC-2026-970011")
    db_session.add(other_candidate)
    db_session.commit()

    def appeal_error(path, user):
        response = client.post(
            path, headers=authenticate(client, user),
            json={"grounds": "The matching issuance record was provided during review."},
        )
        assert response.status_code == 404, response.text
        error = response.json()["error"]
        assert error["code"] == "NOT_FOUND"
        return error["message"]

    messages = {
        appeal_error("/api/v1/fraud-cases/FC-2026-999999/appeal", candidate),
        appeal_error(f"/api/v1/fraud-cases/{case.id}/appeal", other_candidate),
        appeal_error(f"/api/v1/fraud-cases/{open_case.id}/appeal", candidate),
    }
    assert len(messages) == 1
    assert db_session.query(Appeal).count() == 0

    case.notified_at = iso(utcnow() - timedelta(days=31))
    db_session.commit()
    assert appeal_error(f"/api/v1/fraud-cases/{case.id}/appeal", candidate) == messages.pop()


def test_review_flag_decisions_require_assignment_and_are_one_shot(client, db_session, candidate):
    reviewer = make_reviewer(db_session)
    other_reviewer = make_reviewer(db_session, "flag-other-reviewer@example.com")
    admin = make_admin(db_session, "flag-admin@example.com")
    offer = make_offer(db_session, candidate, "OT-2026-970020")
    flag = ReviewFlag(offer_id=offer.id, reason_code="ISSUANCE_FIELD_MISMATCH", detail="Mismatch", state="OPEN", created_by=reviewer.id, assignee_user_id=reviewer.id)
    unassigned = ReviewFlag(offer_id=offer.id, reason_code="DUPLICATE_OFFER", detail="Duplicate", state="OPEN")
    db_session.add_all([flag, unassigned])
    db_session.commit()
    payload = {"decision": "CLEAR_REVIEW_FLAG", "reason": "The reviewed evidence resolved the mismatch."}

    denied = client.post(f"/api/v1/reviews/{flag.id}/decision", headers=authenticate(client, other_reviewer), json=payload)
    assert denied.status_code == 403 and denied.json()["error"]["code"] == "REGISTRY_RESTRICTED"

    allowed = client.post(f"/api/v1/reviews/{flag.id}/decision", headers=authenticate(client, admin), json=payload)
    assert allowed.status_code == 200, allowed.text
    assert flag.state == "CLEARED"
    decision_log = db_session.query(AuditLog).filter_by(action="REVIEW_DECISION_RECORDED", subject_id=flag.id).one()
    assert decision_log.actor_user_id == admin.id and decision_log.actor_type == "ADMIN"

    repeated = client.post(f"/api/v1/reviews/{flag.id}/decision", headers=authenticate(client, admin), json=payload)
    assert repeated.status_code == 400 and repeated.json()["error"]["code"] == "STATE_CONFLICT"

    unassigned_attempt = client.post(f"/api/v1/reviews/{unassigned.id}/decision", headers=authenticate(client, reviewer), json=payload)
    assert unassigned_attempt.status_code == 403
    assigned = client.post(
        f"/api/v1/reviews/{unassigned.id}/assign",
        headers=authenticate(client, admin),
        json={"assignee_user_id": reviewer.id},
    )
    assert assigned.status_code == 200 and assigned.json()["assignee_user_id"] == reviewer.id
    decided = client.post(f"/api/v1/reviews/{unassigned.id}/decision", headers=authenticate(client, reviewer), json=payload)
    assert decided.status_code == 200, decided.text
    listing = client.get("/api/v1/reviews", headers=authenticate(client, reviewer)).json()
    assert listing["total"] == 2
    assert all(item["assignee"] == reviewer.id for item in listing["items"])
