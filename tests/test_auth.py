from datetime import timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.models import PasswordResetToken, User, utcnow
from tests.conftest import register_and_login


def test_register_hashes_password_with_bcrypt_and_prevents_duplicates(
    client: TestClient, test_db
) -> None:
    resp = client.post(
        "/auth/register",
        json={
            "full_name": "Priya Nair",
            "email": "priya@example.com",
            "password": "StrongPass1",
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "priya@example.com"
    assert body["role"] == "passenger"
    assert "password" not in body
    assert "hashed_password" not in body

    with Session(test_db) as session:
        user = session.exec(select(User).where(User.email == "priya@example.com")).first()
        assert user is not None
        assert user.hashed_password != "StrongPass1"
        assert user.hashed_password.startswith("$2")

    dup = client.post(
        "/auth/register",
        json={
            "full_name": "Priya Duplicate",
            "email": "priya@example.com",
            "password": "StrongPass1",
        },
    )
    assert dup.status_code == 409


def test_password_validation_rejects_weak_and_overlong_passwords(client: TestClient) -> None:
    weak = client.post(
        "/auth/register",
        json={"full_name": "Test User", "email": "weak@example.com", "password": "short"},
    )
    assert weak.status_code == 422

    overlong = client.post(
        "/auth/register",
        json={
            "full_name": "Test User",
            "email": "long@example.com",
            "password": "A1" + ("x" * 80),
        },
    )
    assert overlong.status_code == 422


def test_login_logout_and_server_side_token_revocation(client: TestClient) -> None:
    headers, _ = register_and_login(client, email="rohan@example.com")

    me = client.get("/users/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["email"] == "rohan@example.com"

    logout = client.post("/auth/logout", headers=headers)
    assert logout.status_code == 200

    # Revoked token must no longer work
    me_after = client.get("/users/me", headers=headers)
    assert me_after.status_code == 401
    assert "revoked" in me_after.json()["detail"].lower()


def test_invalid_login_and_missing_token_rejected(client: TestClient) -> None:
    register_and_login(client, email="meera@example.com")

    bad_login = client.post(
        "/auth/login",
        json={"email": "meera@example.com", "password": "WrongPassword99"},
    )
    assert bad_login.status_code == 401

    unauth = client.get("/users/me")
    assert unauth.status_code == 401

    bad_token = client.get("/users/me", headers={"Authorization": "Bearer not-a-real-jwt"})
    assert bad_token.status_code == 401


def test_forgot_and_reset_password_single_use_and_expiry(
    client: TestClient, test_db
) -> None:
    register_and_login(client, email="vikram@example.com", password="OldPassword1")

    # Unknown email still returns generic 200 without leaking token
    unknown_resp = client.post(
        "/auth/forgot-password",
        json={"email": "nobody@example.com"},
    )
    assert unknown_resp.status_code == 200
    assert unknown_resp.json()["dev_reset_token"] is None

    forgot = client.post(
        "/auth/forgot-password",
        json={"email": "vikram@example.com"},
    )
    assert forgot.status_code == 200
    reset_token = forgot.json()["dev_reset_token"]
    assert reset_token is not None

    # Reset succeeds once
    reset = client.post(
        "/auth/reset-password",
        json={"token": reset_token, "new_password": "NewPassword2"},
    )
    assert reset.status_code == 200

    # Reusing the same token fails
    reuse = client.post(
        "/auth/reset-password",
        json={"token": reset_token, "new_password": "AnotherPass3"},
    )
    assert reuse.status_code == 400
    assert "already been used" in reuse.json()["detail"].lower()

    # Old password fails, new password works
    old_login = client.post(
        "/auth/login",
        json={"email": "vikram@example.com", "password": "OldPassword1"},
    )
    assert old_login.status_code == 401

    new_login = client.post(
        "/auth/login",
        json={"email": "vikram@example.com", "password": "NewPassword2"},
    )
    assert new_login.status_code == 200

    # Expired token test
    forgot2 = client.post(
        "/auth/forgot-password",
        json={"email": "vikram@example.com"},
    )
    expired_token = forgot2.json()["dev_reset_token"]
    with Session(test_db) as session:
        rec = session.exec(
            select(PasswordResetToken).where(PasswordResetToken.is_used == False)  # noqa: E712
        ).first()
        assert rec is not None
        rec.expires_at = utcnow() - timedelta(minutes=1)
        session.add(rec)
        session.commit()

    exp_resp = client.post(
        "/auth/reset-password",
        json={"token": expired_token, "new_password": "ExpiredTry3"},
    )
    assert exp_resp.status_code == 400
    assert "expired" in exp_resp.json()["detail"].lower()


def test_update_own_profile(client: TestClient) -> None:
    headers, _ = register_and_login(client, email="kavya@example.com", full_name="Kavya Rao")
    patch = client.patch("/users/me", headers=headers, json={"full_name": "Kavya Menon"})
    assert patch.status_code == 200
    assert patch.json()["full_name"] == "Kavya Menon"
