"""The sign-in for a hosted copy. The values here are made up for the test."""
import pytest
from fastapi.testclient import TestClient

from copilot import login
from copilot.api import app


@pytest.fixture()
def locked(monkeypatch):
    monkeypatch.setenv("COPILOT_LOGIN_EMAIL", "someone@example.com")
    monkeypatch.setenv("COPILOT_PASSWORD", "test-only-value")
    monkeypatch.setattr(login.asyncio, "sleep", lambda _: _done())
    login.FAILED.clear()
    return TestClient(app, follow_redirects=False)


async def _done():
    return None


def test_a_local_run_needs_no_sign_in(database, monkeypatch):
    monkeypatch.delenv("COPILOT_PASSWORD", raising=False)
    assert TestClient(app).get("/api/session").status_code == 200


def test_nothing_is_reachable_without_signing_in(database, locked):
    assert locked.get("/").headers["location"] == "/login"
    assert locked.get("/api/portfolio").status_code == 401
    assert locked.post("/api/ask", json={"session_id": "x", "question": "top 5"}).status_code == 401
    assert locked.get("/app.js").status_code == 303
    assert locked.get("/healthz").status_code == 200 and "password" in locked.get("/login").text


def test_the_right_details_open_the_app(database, locked):
    wrong = locked.post("/login", data={"email": "someone@example.com", "password": "nope"})
    assert wrong.status_code == 401 and "crm_session" not in locked.cookies
    right = locked.post("/login", data={"email": "Someone@Example.com", "password": "test-only-value"})
    assert right.status_code == 303 and "HttpOnly" in right.headers["set-cookie"]
    assert locked.get("/api/session").status_code == 200


def test_a_made_up_or_expired_cookie_is_refused(database, locked):
    for value in ("9999999999.abc", f"1.{login._sign(1)}", "rubbish"):
        assert not login.signed_in(value)


def test_guessing_is_slowed_to_a_stop(database, locked):
    for _ in range(login.TRIES):
        locked.post("/login", data={"email": "someone@example.com", "password": "guess"})
    blocked = locked.post("/login", data={"email": "someone@example.com", "password": "test-only-value"})
    assert blocked.status_code == 429
