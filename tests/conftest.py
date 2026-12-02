from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app import database as db_module
from app.main import app
from app.models import User
from app.security import hash_password


@pytest.fixture()
def test_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Create an isolated file-backed SQLite DB per test for real WAL concurrency testing."""
    db_file = tmp_path / "test_railconnect.db"
    test_engine = db_module.build_engine(f"sqlite:///{db_file}")

    monkeypatch.setattr(db_module, "engine", test_engine)
    db_module.init_db(test_engine)

    def _override_get_session() -> Generator[Session, None, None]:
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[db_module.get_session] = _override_get_session
    yield test_engine
    app.dependency_overrides.clear()
    test_engine.dispose()


@pytest.fixture()
def client(test_db) -> Generator[TestClient, None, None]:
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def admin_headers(test_db, client: TestClient) -> dict[str, str]:
    """Create an admin user directly in DB and return Bearer auth headers."""
    with Session(test_db) as session:
        admin = User(
            full_name="Chief Railway Admin",
            email="admin@railconnect.com",
            hashed_password=hash_password("AdminPass123"),
            role="admin",
            is_active=True,
        )
        session.add(admin)
        session.commit()

    resp = client.post(
        "/auth/login",
        json={"email": "admin@railconnect.com", "password": "AdminPass123"},
    )
    assert resp.status_code == 200
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def register_and_login(
    client: TestClient,
    email: str = "passenger@railconnect.com",
    password: str = "Passenger123",
    full_name: str = "Aarav Sharma",
) -> tuple[dict[str, str], dict]:
    reg = client.post(
        "/auth/register",
        json={"full_name": full_name, "email": email, "password": password},
    )
    assert reg.status_code == 201, reg.text
    login = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200, login.text
    data = login.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["user"]
