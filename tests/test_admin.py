"""Admin panel end-to-end smoke tests (login, auth gating, CSRF, pages render)."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    import asyncio

    from app.database.base import Base
    from app.database.session import engine

    async def _create():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create())

    from app.main import app

    with TestClient(app) as c:
        yield c


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_login_page_renders(client):
    response = client.get("/admin/login")
    assert response.status_code == 200
    assert "Sign in to console" in response.text


def test_admin_requires_login(client):
    response = client.get("/admin", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/admin/login"


def test_login_wrong_password(client):
    response = client.post(
        "/admin/login", data={"username": "admin", "password": "wrong"}, follow_redirects=False
    )
    assert response.status_code == 401


def test_login_success_sets_cookie_and_redirects(client):
    response = client.post(
        "/admin/login",
        data={"username": "admin", "password": "test-password"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert response.headers["location"] == "/admin"
    assert "admin_session" in response.cookies


def test_dashboard_renders_when_authenticated(client):
    client.post("/admin/login", data={"username": "admin", "password": "test-password"})
    response = client.get("/admin")
    assert response.status_code == 200
    assert "Dashboard" in response.text


def test_post_without_csrf_rejected(client):
    client.post("/admin/login", data={"username": "admin", "password": "test-password"})
    response = client.post("/admin/content/new", data={"title": "x"}, follow_redirects=False)
    assert response.status_code == 403


def test_users_page_renders(client):
    response = client.get("/admin/users")
    assert response.status_code == 200


def test_logout_clears_session(client):
    client.post("/admin/login", data={"username": "admin", "password": "test-password"})
    response = client.get("/admin/logout", follow_redirects=False)
    assert response.status_code == 303
