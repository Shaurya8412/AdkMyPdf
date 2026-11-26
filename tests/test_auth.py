from datetime import datetime, timedelta, timezone

import jwt
from sqlalchemy import select

from app.core.config import settings
from app.db.models import User

CREDS = {"email": "Alice@Example.com", "password": "correct-horse-battery"}


def register(client, creds=CREDS):
    return client.post("/auth/register", json=creds)


def login(client, email, password):
    # Login uses form data (OAuth2 standard), not JSON.
    return client.post("/auth/login", data={"username": email, "password": password})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def make_token(key, exp_delta):
    now = datetime.now(timezone.utc)
    payload = {"sub": "1", "iat": now, "exp": now + exp_delta}
    return jwt.encode(payload, key, algorithm=settings.jwt_algorithm)


def test_register_success_normalizes_email_and_hides_password(client):
    r = register(client)
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "alice@example.com"
    assert "password" not in body and "hashed_password" not in body


def test_password_is_stored_hashed(client, testing_session):
    register(client)
    with testing_session() as db:
        user = db.scalar(select(User))
        assert user.hashed_password.startswith("$argon2")
        assert CREDS["password"] not in user.hashed_password


def test_register_duplicate_email_is_conflict_even_with_different_case(client):
    register(client)
    assert register(client).status_code == 409
    other_case = {"email": "ALICE@example.com", "password": "another-password"}
    assert register(client, other_case).status_code == 409


def test_register_validation_errors(client):
    bad_email = {"email": "not-an-email", "password": "long-enough-1"}
    short_pw = {"email": "b@example.com", "password": "short"}
    assert register(client, bad_email).status_code == 422
    assert register(client, short_pw).status_code == 422


def test_login_success_then_me(client):
    register(client)
    r = login(client, "alice@example.com", CREDS["password"])
    assert r.status_code == 200
    assert r.json()["token_type"] == "bearer"
    me = client.get("/auth/me", headers=bearer(r.json()["access_token"]))
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"


def test_wrong_password_and_unknown_email_give_identical_errors(client):
    register(client)
    wrong = login(client, "alice@example.com", "wrong-password")
    unknown = login(client, "nobody@example.com", "whatever-123")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_me_without_token_is_401(client):
    assert client.get("/auth/me").status_code == 401


def test_me_with_garbage_token_is_401(client):
    assert client.get("/auth/me", headers=bearer("garbage")).status_code == 401


def test_me_with_expired_token_is_401(client):
    register(client)  # creates user id 1, so only expiry can cause the failure
    token = make_token(settings.jwt_secret_key, timedelta(hours=-1))
    assert client.get("/auth/me", headers=bearer(token)).status_code == 401


def test_me_with_token_signed_by_wrong_key_is_401(client):
    register(client)
    token = make_token("a-completely-different-32-char-secret!!", timedelta(hours=1))
    assert client.get("/auth/me", headers=bearer(token)).status_code == 401


def test_token_for_deleted_user_is_401(client, testing_session):
    register(client)
    token = login(client, "alice@example.com", CREDS["password"]).json()["access_token"]
    with testing_session() as db:
        db.delete(db.scalar(select(User)))
        db.commit()
    assert client.get("/auth/me", headers=bearer(token)).status_code == 401