from app.core.security import create_session_token, iso
from app.integrations.supabase_auth import supabase_auth
from app.models import Company, CompanyMembership, User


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
