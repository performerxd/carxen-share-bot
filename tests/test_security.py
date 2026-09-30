"""Security helper tests."""
from app.core import security
from app.core.config import settings


def test_password_hash_and_verify(monkeypatch):
    hashed = security.hash_password("s3cret-password")
    monkeypatch.setattr(settings, "admin_password_hash", hashed)
    monkeypatch.setattr(settings, "admin_password", "")
    assert security.verify_admin_password("s3cret-password")
    assert not security.verify_admin_password("wrong")


def test_plain_password_verify(monkeypatch):
    monkeypatch.setattr(settings, "admin_password_hash", "")
    monkeypatch.setattr(settings, "admin_password", "plain-pass")
    assert security.verify_admin_password("plain-pass")
    assert not security.verify_admin_password("nope")


def test_session_token_roundtrip():
    token = security.create_session_token({"username": "admin", "csrf": "abc"})
    payload = security.read_session_token(token)
    assert payload == {"username": "admin", "csrf": "abc"}
    assert security.read_session_token(token + "tampered") is None


def test_csrf():
    token = security.generate_csrf_token()
    assert security.verify_csrf(token, token)
    assert not security.verify_csrf(token, "other")
    assert not security.verify_csrf(token, None)


def test_admin_id_list():
    monkeypatch_ids = "1, 2 ,3"
    settings.admin_ids = monkeypatch_ids
    settings.admin_id = 1
    assert settings.admin_id_list == [1, 2, 3]
    settings.admin_ids = ""
    settings.admin_id = None
