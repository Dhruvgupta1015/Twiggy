"""Accounts, profiles, token handling, validation and security properties."""

from __future__ import annotations

from pathlib import Path

from app.db import connect
from app.security import hash_password, hash_token, verify_password
from tests.conftest import eval_user, make_settings
from fastapi.testclient import TestClient
from app.main import create_app


def _signup(client, email="user@example.com", password="password123", name="Asha"):
    return client.post("/api/auth/signup", json={"email": email, "password": password, "name": name})


def test_signup_login_and_me(client):
    response = _signup(client)
    assert response.status_code == 201
    token = response.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    me = client.get("/api/me", headers=headers).json()
    assert me["email"] == "user@example.com"
    assert me["diet"] == "nonveg"
    assert "password" not in str(me).lower()

    login = client.post("/api/auth/login", json={"email": "USER@example.com", "password": "password123"})
    assert login.status_code == 200
    assert client.get("/api/me", headers={"Authorization": f"Bearer {login.json()['token']}"}).status_code == 200


def test_duplicate_email_is_conflict_regardless_of_case(client):
    assert _signup(client).status_code == 201
    response = _signup(client, email="USER@EXAMPLE.COM")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "email_taken"


def test_wrong_password_and_unknown_email_return_same_message(client):
    _signup(client)
    wrong = client.post("/api/auth/login", json={"email": "user@example.com", "password": "nope-nope"})
    unknown = client.post("/api/auth/login", json={"email": "nobody@example.com", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_short_password_and_bad_email_rejected(client):
    assert _signup(client, password="short").status_code == 422
    assert _signup(client, email="not-an-email").status_code == 422


def test_unknown_fields_are_rejected(client):
    response = client.post(
        "/api/auth/signup",
        json={"email": "a@example.com", "password": "password123", "is_admin": True},
    )
    assert response.status_code == 422


def test_password_is_stored_as_scrypt_not_plaintext(client, settings):
    _signup(client, password="password123")
    conn = connect(settings.database_path)
    try:
        stored = conn.execute("SELECT password_hash FROM users WHERE email = 'user@example.com'").fetchone()[0]
    finally:
        conn.close()
    assert stored.startswith("scrypt$")
    assert "password123" not in stored
    assert verify_password("password123", stored)
    assert not verify_password("password124", stored)


def test_tokens_are_stored_hashed_only(client, settings):
    token = _signup(client).json()["token"]
    conn = connect(settings.database_path)
    try:
        hashes = [r[0] for r in conn.execute("SELECT token_hash FROM api_tokens")]
        dump = "\n".join(str(tuple(r)) for r in conn.execute("SELECT * FROM api_tokens"))
    finally:
        conn.close()
    assert hash_token(token) in hashes
    assert token not in dump


def test_protected_routes_require_valid_token(client):
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Bearer not-a-real-token"}).status_code == 401
    assert client.get("/api/me", headers={"Authorization": "Basic abc"}).status_code == 401
    assert client.get("/api/cart").status_code == 401


def test_users_cannot_read_each_others_profile_or_cart(client):
    alice = eval_user(client, diet="veg", allergens=["peanut"], city="Bengaluru")
    bob = eval_user(client, diet="nonveg", allergens=[], city="Mumbai", budget=5000)
    assert client.get("/api/me", headers=alice).json()["city"] == "Bengaluru"
    assert client.get("/api/me", headers=bob).json()["city"] == "Mumbai"

    # Put a real item in Bob's cart so Alice's emptiness check is non-vacuous.
    bob_rest_id = client.get("/api/restaurants", headers=bob, params={"limit": 1}).json()["restaurants"][0]["id"]
    bob_dish_id = client.get(f"/api/restaurants/{bob_rest_id}/menu", headers=bob).json()["dishes"][0]["id"]
    added = client.put(
        "/api/cart/items",
        headers=bob,
        json={"dish_id": bob_dish_id, "quantity": 2, "replace_restaurant": False},
    )
    assert added.status_code == 200
    assert client.get("/api/cart", headers=alice).json()["items"] == []
    # Alice removing that dish id affects only her own empty cart, never Bob's.
    client.put(
        "/api/cart/items",
        headers=alice,
        json={"dish_id": bob_dish_id, "quantity": 0, "replace_restaurant": False},
    )
    bob_cart = client.get("/api/cart", headers=bob).json()["items"]
    assert len(bob_cart) == 1 and bob_cart[0]["dish_id"] == bob_dish_id and bob_cart[0]["quantity"] == 2


def test_profile_update_validates_and_normalises(client):
    headers = eval_user(client)
    ok = client.put(
        "/api/profile",
        headers=headers,
        json={"diet": "jain", "allergens": [" Peanut ", "tree nut", "peanut"], "default_budget": 350, "city": "pune"},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["diet"] == "jain"
    assert body["allergens"] == ["peanut", "tree_nut"]
    assert body["city"] == "Pune"
    assert body["default_budget"] == 350

    assert client.put("/api/profile", headers=headers, json={"diet": "keto", "default_budget": 1}).status_code == 422
    assert client.put("/api/profile", headers=headers, json={"diet": "veg", "default_budget": -5}).status_code == 422
    assert client.put("/api/profile", headers=headers, json={"diet": "veg", "default_budget": 5, "allergens": ["x; drop table users"]}).status_code == 422


def test_profile_rejects_unknown_city(client):
    headers = eval_user(client)
    response = client.put(
        "/api/profile",
        headers=headers,
        json={"diet": "veg", "default_budget": 300, "city": "Atlantis"},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_city"


def test_eval_token_creates_a_fresh_user_each_call(client):
    first = eval_user(client, diet="veg", allergens=["peanut"])
    second = eval_user(client, diet="veg", allergens=["peanut"])
    assert first != second
    assert client.get("/api/me", headers=first).json()["user_id"] != client.get("/api/me", headers=second).json()["user_id"]


def test_eval_token_can_be_disabled(tmp_path: Path):
    settings = make_settings(tmp_path / "off.db", enable_eval_token=False)
    with TestClient(create_app(settings=settings)) as c:
        response = c.post("/api/eval/token", json={"diet": "veg", "city": "Pune", "budget": 300})
        assert response.status_code == 404


def test_error_responses_never_contain_tracebacks(client):
    response = client.get("/api/orders/does-not-exist", headers=eval_user(client))
    assert response.status_code == 404
    assert "Traceback" not in response.text
    bad = client.post("/api/eval/token", json={"diet": "veg"})
    assert bad.status_code == 422
    assert "Traceback" not in bad.text


def test_cors_allows_only_configured_origin(client):
    allowed = client.options(
        "/api/me",
        headers={"Origin": "http://allowed.test", "Access-Control-Request-Method": "GET"},
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://allowed.test"
    denied = client.options(
        "/api/me",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in denied.headers


def test_sql_injection_strings_are_inert(client, settings):
    eval_user(client)
    hostile = "x' OR '1'='1'; DROP TABLE restaurants; --"
    response = client.get("/api/me", headers={"Authorization": f"Bearer {hostile}"})
    assert response.status_code == 401
    result = client.post(
        "/api/auth/login",
        json={"email": "admin' OR '1'='1@example.com", "password": hostile},
    )
    assert result.status_code in (401, 422)
    conn = connect(settings.database_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0] == 120
    finally:
        conn.close()


def test_password_hash_roundtrip_and_tamper_detection():
    stored = hash_password("correct horse")
    assert verify_password("correct horse", stored)
    assert not verify_password("correct horse ", stored)
    assert not verify_password("correct horse", "scrypt$bad")
    assert not verify_password("correct horse", "md5$x$y$z$w$v")


def test_concurrent_signups_for_one_email_create_exactly_one_account(settings):
    import threading
    from datetime import datetime, timezone

    from app.errors import ServiceError
    from app.models import SignupIn
    from app.seed import ensure_catalog
    from app.services import auth as auth_service
    from tests.conftest import DATA_DIR

    ensure_catalog(settings.database_path, DATA_DIR)  # creates the schema for this bare database
    outcomes: list[str] = []
    lock = threading.Lock()

    def attempt():
        conn = connect(settings.database_path)
        try:
            auth_service.signup(conn, SignupIn(email="race@example.com", password="password123"), datetime.now(timezone.utc))
            result = "ok"
        except ServiceError as exc:
            result = exc.code
        except Exception as exc:  # anything other than a clean conflict fails the test below
            result = f"EXC:{type(exc).__name__}"
        finally:
            conn.close()
        with lock:
            outcomes.append(result)

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert outcomes.count("ok") == 1, outcomes
    assert all(o in ("ok", "email_taken") for o in outcomes), outcomes
