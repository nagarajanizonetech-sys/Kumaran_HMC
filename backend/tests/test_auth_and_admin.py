import uuid

import pytest
from sqlalchemy import select

from app.core.security import hash_password
from app.models.auth import AuditLog, DepartmentModel, User


async def _seed_user(db_session, *, email: str, role: str, password: str = "Password@123", department: str | None = None, must_change: bool = False) -> User:
    if department:
        dept = await db_session.scalar(select(DepartmentModel).where(DepartmentModel.id == department))
        if dept is None:
            db_session.add(DepartmentModel(id=department, name=department.title(), is_active=(department == "orthopaedics")))
            await db_session.flush()

    user = User(
        id=f"USR-{uuid.uuid4().hex[:10].upper()}",
        email=email,
        display_name=f"{role.title()} User",
        role=role,
        department=department,
        password_hash=hash_password(password),
        is_active=True,
        must_change_password=must_change,
    )
    db_session.add(user)
    await db_session.commit()
    return user


@pytest.mark.asyncio
async def test_login_refresh_rotation_and_logout(client, db_session):
    email = f"rec-{uuid.uuid4().hex[:6]}@orthonova.in"
    await _seed_user(db_session, email=email, role="reception")

    # Wrong password & unknown user return identical error
    bad_user = await client.post("/api/v1/auth/login", json={"email": "nobody@orthonova.in", "password": "Password@123"})
    bad_pass = await client.post("/api/v1/auth/login", json={"email": email, "password": "wrong"})
    assert bad_user.status_code == 401
    assert bad_pass.status_code == 401
    assert bad_user.json()["code"] == bad_pass.json()["code"] == "INVALID_CREDENTIALS"
    assert bad_user.json()["message"] == bad_pass.json()["message"]

    # Valid login
    res = await client.post("/api/v1/auth/login", json={"email": email, "password": "Password@123"})
    assert res.status_code == 200
    data = res.json()
    assert "accessToken" in data
    assert "refreshToken" in data
    assert data["user"]["email"] == email
    assert data["user"]["role"] == "reception"
    assert "tosh_refresh_token" in res.cookies

    access_1 = data["accessToken"]
    refresh_1 = data["refreshToken"]

    # /auth/me
    me = await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_1}"})
    assert me.status_code == 200
    assert me.json()["email"] == email

    # Refresh rotation via body
    ref = await client.post("/api/v1/auth/refresh", json={"refreshToken": refresh_1})
    assert ref.status_code == 200
    refresh_2 = ref.json()["refreshToken"]
    assert refresh_2 != refresh_1

    # Reusing rotated token fails with TOKEN_REVOKED and revokes family
    reused = await client.post("/api/v1/auth/refresh", json={"refreshToken": refresh_1})
    assert reused.status_code == 401
    assert reused.json()["code"] == "TOKEN_REVOKED"

    # Family token refresh_2 is also revoked
    revoked_2 = await client.post("/api/v1/auth/refresh", json={"refreshToken": refresh_2})
    assert revoked_2.status_code == 401


@pytest.mark.asyncio
async def test_login_lockout_after_5_failures(client, db_session):
    email = f"lock-{uuid.uuid4().hex[:6]}@orthonova.in"
    await _seed_user(db_session, email=email, role="orthopaedics", department="orthopaedics")

    for _ in range(5):
        r = await client.post("/api/v1/auth/login", json={"email": email, "password": "wrong"})
        assert r.status_code == 401

    locked = await client.post("/api/v1/auth/login", json={"email": email, "password": "Password@123"})
    assert locked.status_code == 429
    assert locked.json()["code"] == "ACCOUNT_LOCKED"


@pytest.mark.asyncio
async def test_change_password_and_admin_endpoints(client, db_session):
    admin_email = f"admin-{uuid.uuid4().hex[:6]}@orthonova.in"
    await _seed_user(db_session, email=admin_email, role="admin")

    rec_email = f"rec2-{uuid.uuid4().hex[:6]}@orthonova.in"
    await _seed_user(db_session, email=rec_email, role="reception")

    # Non-admin denied admin endpoints
    rec_login = await client.post("/api/v1/auth/login", json={"email": rec_email, "password": "Password@123"})
    rec_token = rec_login.json()["accessToken"]
    denied = await client.get("/api/v1/admin/users", headers={"Authorization": f"Bearer {rec_token}"})
    assert denied.status_code == 403
    assert denied.json()["code"] == "FORBIDDEN"

    # Admin creates a doctor user
    admin_login = await client.post("/api/v1/auth/login", json={"email": admin_email, "password": "Password@123"})
    admin_token = admin_login.json()["accessToken"]
    doc_email = f"doc-{uuid.uuid4().hex[:6]}@orthonova.in"
    created = await client.post(
        "/api/v1/admin/users",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={
            "email": doc_email,
            "displayName": "Dr. M. John",
            "role": "orthopaedics",
            "password": "TempPassword123!",
            "mustChangePassword": True,
        },
    )
    assert created.status_code == 201
    doc_id = created.json()["id"]
    assert created.json()["mustChangePassword"] is True

    # Doctor logs in & changes password
    doc_login = await client.post("/api/v1/auth/login", json={"email": doc_email, "password": "TempPassword123!"})
    assert doc_login.status_code == 200
    doc_token = doc_login.json()["accessToken"]
    old_refresh = doc_login.json()["refreshToken"]

    chg = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {doc_token}"},
        json={"oldPassword": "TempPassword123!", "newPassword": "NewSecurePassword123!"},
    )
    assert chg.status_code == 200
    assert chg.json()["user"]["mustChangePassword"] is False

    # Old refresh token was revoked on password change
    old_ref_res = await client.post("/api/v1/auth/refresh", json={"refreshToken": old_refresh})
    assert old_ref_res.status_code == 401

    # Admin resets password -> mustChangePassword becomes True
    rst = await client.post(
        f"/api/v1/admin/users/{doc_id}/reset-password",
        headers={"Authorization": f"Bearer {admin_token}"},
        json={"temporaryPassword": "ResetPassword123!"},
    )
    assert rst.status_code == 200
    assert rst.json()["mustChangePassword"] is True

    # Audit log recorded
    logs = (await db_session.scalars(select(AuditLog).where(AuditLog.entity_id == doc_id))).all()
    assert len(logs) >= 2
