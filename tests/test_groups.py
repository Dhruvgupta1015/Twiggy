"""Tests for group orders Phase 1: migration, invite codes, authorisation, confirmations and concurrency."""

from __future__ import annotations

import hashlib
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.db import connect, init_schema
from app.errors import ServiceError
from app.models import EvalTokenIn
from app.seed import ensure_catalog
from app.services import auth, cart, groups, orders
from tests.conftest import DATA_DIR

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)
SPEED = 18.0


def _make_user(conn, *, diet="nonveg", allergens=(), city="Bengaluru", budget=5000) -> str:
    token = auth.create_eval_user(
        conn,
        EvalTokenIn(diet=diet, allergens=list(allergens), city=city, budget=budget),
        NOW,
    )
    user_id = auth.user_id_for_token(conn, token)
    assert user_id is not None
    return user_id


def _two_dishes_same_open_restaurant(conn) -> tuple[str, str, str]:
    row = conn.execute(
        """
        SELECT r.id AS rid
        FROM restaurants r
        JOIN dishes d ON d.restaurant_id = r.id
        WHERE r.is_open = 1 AND r.city = 'Bengaluru'
        GROUP BY r.id
        HAVING COUNT(d.id) >= 2
        LIMIT 1
        """
    ).fetchone()
    rid = row["rid"]
    dishes = conn.execute(
        "SELECT id FROM dishes WHERE restaurant_id = ? ORDER BY price, id LIMIT 2", (rid,)
    ).fetchall()
    return rid, dishes[0]["id"], dishes[1]["id"]


def _dish_from_other_open_restaurant(conn, exclude_rid: str) -> str:
    row = conn.execute(
        """
        SELECT d.id
        FROM dishes d
        JOIN restaurants r ON r.id = d.restaurant_id
        WHERE r.is_open = 1 AND r.id != ?
        LIMIT 1
        """,
        (exclude_rid,),
    ).fetchone()
    return row["id"]


@pytest.fixture
def db_conn(settings):
    ensure_catalog(settings.database_path, DATA_DIR)
    conn = connect(settings.database_path)
    try:
        yield conn
    finally:
        conn.close()


def test_non_member_gets_not_found_for_every_group_operation(db_conn):
    host = _make_user(db_conn)
    outsider = _make_user(db_conn)
    _, d1, _ = _two_dishes_same_open_restaurant(db_conn)
    grp = groups.create_group(db_conn, host, NOW)
    gid = grp["group_id"]

    with pytest.raises(ServiceError) as exc:
        groups.group_view_cart(db_conn, outsider, gid, SPEED)
    assert exc.value.code == "not_found"

    with pytest.raises(ServiceError) as exc:
        groups.group_add_to_cart(db_conn, outsider, gid, SPEED, dish_id=d1, quantity=1, now=NOW)
    assert exc.value.code == "not_found"

    with pytest.raises(ServiceError) as exc:
        groups.group_remove(db_conn, outsider, gid, SPEED, dish_id=d1, now=NOW)
    assert exc.value.code == "not_found"

    with pytest.raises(ServiceError) as exc:
        groups.group_preview_order(
            db_conn, outsider, gid, SPEED, high_value_threshold=2000, ttl_seconds=600, now=NOW
        )
    assert exc.value.code == "not_found"

    with pytest.raises(ServiceError) as exc:
        groups.group_place_order(
            db_conn, outsider, gid, SPEED, 1.0, confirmation_id="missing-conf-id", now=NOW
        )
    assert exc.value.code == "not_found"

    with pytest.raises(ServiceError) as exc:
        groups.leave_group(db_conn, outsider, gid, NOW)
    assert exc.value.code == "not_found"


def test_invite_code_is_hashed_only_and_unknown_code_returns_not_found(db_conn):
    host = _make_user(db_conn)
    guest = _make_user(db_conn)
    grp = groups.create_group(db_conn, host, NOW)
    plain = grp["invite_code"]
    gid = grp["group_id"]

    row = db_conn.execute("SELECT code_hash FROM groups WHERE id = ?", (gid,)).fetchone()
    assert row["code_hash"] == hashlib.sha256(plain.encode("utf-8")).hexdigest()
    assert plain not in str(dict(row))

    # Plaintext code must not appear in any table row across the groups tables.
    for table in ("groups", "group_members", "group_cart_items"):
        dump = "\n".join(str(tuple(r)) for r in db_conn.execute(f"SELECT * FROM {table}"))
        assert plain not in dump

    with pytest.raises(ServiceError) as exc:
        groups.join_group(db_conn, guest, "definitely-not-a-valid-code", NOW)
    assert exc.value.code == "not_found"

    joined = groups.join_group(db_conn, guest, plain, NOW)
    assert joined["group_id"] == gid
    assert guest in joined["members"]


def test_non_host_cannot_place_order_and_returns_403_not_host(db_conn):
    host = _make_user(db_conn, budget=5000)
    guest = _make_user(db_conn, budget=5000)
    _, d1, _ = _two_dishes_same_open_restaurant(db_conn)
    grp = groups.create_group(db_conn, host, NOW)
    gid = grp["group_id"]
    groups.join_group(db_conn, guest, grp["invite_code"], NOW)

    groups.group_add_to_cart(db_conn, guest, gid, SPEED, dish_id=d1, quantity=1, now=NOW)
    preview = groups.group_preview_order(
        db_conn, guest, gid, SPEED, high_value_threshold=2000, ttl_seconds=600, now=NOW
    )
    assert preview["status"] == "ready"

    with pytest.raises(ServiceError) as exc:
        groups.group_place_order(
            db_conn, guest, gid, SPEED, 1.0, confirmation_id=preview["confirmation_id"], now=NOW
        )
    assert exc.value.code == "not_host"
    assert exc.value.http_status == 403


def test_host_cannot_leave_while_members_remain_and_guest_can_leave(db_conn):
    host = _make_user(db_conn)
    guest = _make_user(db_conn)
    grp = groups.create_group(db_conn, host, NOW)
    gid = grp["group_id"]
    groups.join_group(db_conn, guest, grp["invite_code"], NOW)

    with pytest.raises(ServiceError) as exc:
        groups.leave_group(db_conn, host, gid, NOW)
    assert exc.value.code == "host_cannot_leave"
    assert exc.value.http_status == 409

    left = groups.leave_group(db_conn, guest, gid, NOW)
    assert left == {"group_id": gid, "left": True, "group_deleted": False}

    host_left = groups.leave_group(db_conn, host, gid, NOW)
    assert host_left == {"group_id": gid, "left": True, "group_deleted": True}
    assert db_conn.execute("SELECT 1 FROM groups WHERE id = ?", (gid,)).fetchone() is None


def test_one_restaurant_rule_and_item_ownership_and_host_budget(db_conn):
    host = _make_user(db_conn, budget=100)  # intentionally low to prove host budget governs
    guest = _make_user(db_conn, budget=5000)
    rid, d1, _ = _two_dishes_same_open_restaurant(db_conn)
    other_dish = _dish_from_other_open_restaurant(db_conn, rid)

    grp = groups.create_group(db_conn, host, NOW)
    gid = grp["group_id"]
    groups.join_group(db_conn, guest, grp["invite_code"], NOW)

    groups.group_add_to_cart(db_conn, host, gid, SPEED, dish_id=d1, quantity=1, now=NOW)

    # Guest cannot remove host's line item.
    with pytest.raises(ServiceError) as exc:
        groups.group_remove(db_conn, guest, gid, SPEED, dish_id=d1, now=NOW)
    assert exc.value.code == "not_item_owner"

    # One-restaurant rule applies across different members.
    with pytest.raises(ServiceError) as exc:
        groups.group_add_to_cart(db_conn, guest, gid, SPEED, dish_id=other_dish, quantity=1, now=NOW)
    assert exc.value.code == "cart_has_other_restaurant"

    # Budget uses HOST's budget (100), not guest's (5000).
    preview = groups.group_preview_order(
        db_conn, guest, gid, SPEED, high_value_threshold=2000, ttl_seconds=600, now=NOW
    )
    assert preview["status"] == "needs_user_confirmation"
    assert "over_budget" in preview["reasons"]
    assert preview["default_budget"] == 100


def test_confirmations_cannot_cross_personal_and_group_carts(db_conn):
    host = _make_user(db_conn, budget=5000)
    host_profile = auth.get_profile(db_conn, host)
    _, d1, _ = _two_dishes_same_open_restaurant(db_conn)

    # Build both a personal cart and a group cart with the exact same dish.
    cart.add_to_cart(
        db_conn, host, host_profile, SPEED, dish_id=d1, quantity=1, replace_restaurant=False, now=NOW
    )
    grp = groups.create_group(db_conn, host, NOW)
    gid = grp["group_id"]
    groups.group_add_to_cart(db_conn, host, gid, SPEED, dish_id=d1, quantity=1, now=NOW)

    personal_conf = orders.preview_order(
        db_conn, host, host_profile, SPEED, high_value_threshold=2000, ttl_seconds=600, now=NOW
    )["confirmation_id"]
    group_conf = groups.group_preview_order(
        db_conn, host, gid, SPEED, high_value_threshold=2000, ttl_seconds=600, now=NOW
    )["confirmation_id"]

    # Group confirmation refused on personal cart.
    with pytest.raises(ServiceError) as exc:
        orders.place_order(db_conn, host, host_profile, SPEED, 1.0, confirmation_id=group_conf, now=NOW)
    assert exc.value.code == "confirmation_invalid"

    # Personal confirmation refused on group cart.
    with pytest.raises(ServiceError) as exc:
        groups.group_place_order(db_conn, host, gid, SPEED, 1.0, confirmation_id=personal_conf, now=NOW)
    assert exc.value.code == "confirmation_invalid"

    # Group confirmation succeeds on the group cart and clears group items only.
    placed = groups.group_place_order(db_conn, host, gid, SPEED, 1.0, confirmation_id=group_conf, now=NOW)
    assert placed["group_id"] == gid
    assert placed["placed_by_user_id"] == host
    assert groups.group_view_cart(db_conn, host, gid, SPEED)["items"] == []
    assert len(cart.view_cart(db_conn, host, host_profile, SPEED)["items"]) == 1


def test_concurrent_group_adds_do_not_lose_items(settings):
    ensure_catalog(settings.database_path, DATA_DIR)
    conn = connect(settings.database_path)
    try:
        host = _make_user(conn, budget=5000)
        guest = _make_user(conn, budget=5000)
        _, d1, d2 = _two_dishes_same_open_restaurant(conn)
        grp = groups.create_group(conn, host, NOW)
        gid = grp["group_id"]
        groups.join_group(conn, guest, grp["invite_code"], NOW)
    finally:
        conn.close()

    errors: list[Exception] = []

    def add(uid: str, dish_id: str) -> None:
        c = connect(settings.database_path)
        try:
            groups.group_add_to_cart(c, uid, gid, SPEED, dish_id=dish_id, quantity=1, now=NOW)
        except Exception as exc:
            errors.append(exc)
        finally:
            c.close()

    t1 = threading.Thread(target=add, args=(host, d1))
    t2 = threading.Thread(target=add, args=(guest, d2))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert errors == []
    verify = connect(settings.database_path)
    try:
        items = groups.group_view_cart(verify, host, gid, SPEED)["items"]
    finally:
        verify.close()
    assert {i["dish_id"] for i in items} == {d1, d2}


def test_old_schema_migrates_idempotently_without_losing_rows(tmp_path: Path):
    db_path = tmp_path / "old.db"
    conn = connect(str(db_path))
    try:
        # Create minimal pre-group schema without groups*, confirmations.group_id, orders.group_id/placed_by_user_id.
        conn.executescript(
            """
            CREATE TABLE restaurants (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, city TEXT NOT NULL, cuisine TEXT NOT NULL,
                description TEXT NOT NULL, lat REAL NOT NULL, lng REAL NOT NULL, rating REAL NOT NULL,
                open_hours TEXT NOT NULL, is_open INTEGER NOT NULL, price_band INTEGER NOT NULL
            );
            CREATE TABLE dishes (
                id TEXT PRIMARY KEY, restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
                name TEXT NOT NULL, veg_type TEXT NOT NULL, jain_friendly INTEGER NOT NULL,
                spice_level INTEGER NOT NULL, allergens TEXT NOT NULL, price INTEGER NOT NULL,
                prep_minutes INTEGER NOT NULL, rating REAL NOT NULL
            );
            CREATE TABLE users (
                id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL, name TEXT, created_at TEXT NOT NULL
            );
            CREATE TABLE confirmations (
                id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
                cart_fingerprint TEXT NOT NULL, subtotal INTEGER NOT NULL, eta_minutes INTEGER NOT NULL,
                restaurant_id TEXT NOT NULL REFERENCES restaurants(id), created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL, used_at TEXT, turn_id TEXT
            );
            CREATE TABLE orders (
                id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
                restaurant_id TEXT NOT NULL REFERENCES restaurants(id), subtotal INTEGER NOT NULL,
                eta_minutes INTEGER NOT NULL, placed_at TEXT NOT NULL, cancelled_at TEXT
            );
            INSERT INTO restaurants VALUES ('R001', 'Test', 'Pune', 'Indian', 'desc', 18.5, 73.8, 4.2, '9-21', 1, 2);
            INSERT INTO users VALUES ('u1', 'old@example.com', 'hash', 'Old', '2026-12-20T00:00:00+00:00');
            INSERT INTO confirmations VALUES ('c1', 'u1', 'fp', 200, 20, 'R001', '2026-12-20T00:00:00+00:00', '2026-12-20T00:10:00+00:00', NULL, NULL);
            INSERT INTO orders VALUES ('o1', 'u1', 'R001', 200, 20, '2026-12-20T00:01:00+00:00', NULL);
            """
        )

        # Run migration twice to prove idempotency.
        init_schema(conn)
        init_schema(conn)

        tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"groups", "group_members", "group_cart_items"} <= tables

        conf = conn.execute("SELECT id, subtotal, group_id FROM confirmations WHERE id = 'c1'").fetchone()
        assert conf["id"] == "c1" and conf["subtotal"] == 200 and conf["group_id"] is None

        order = conn.execute("SELECT id, subtotal, group_id, placed_by_user_id FROM orders WHERE id = 'o1'").fetchone()
        assert order["id"] == "o1" and order["subtotal"] == 200
        assert order["group_id"] is None and order["placed_by_user_id"] is None
    finally:
        conn.close()


def _find_dish_sql(conn, where_clause: str) -> str:
    row = conn.execute(
        f"""
        SELECT d.id
        FROM dishes d
        JOIN restaurants r ON r.id = d.restaurant_id
        WHERE r.is_open = 1 AND ({where_clause})
        LIMIT 1
        """
    ).fetchone()
    assert row is not None, f"no dish matched: {where_clause}"
    return row["id"]


def test_group_preview_and_place_refuse_nonveg_dish_when_host_is_veg(db_conn):
    host = _make_user(db_conn, diet="veg", budget=5000)
    member = _make_user(db_conn, diet="nonveg", budget=5000)
    host_email = auth.get_profile(db_conn, host)["email"]
    nonveg_dish = _find_dish_sql(db_conn, "d.veg_type = 'nonveg'")

    grp = groups.create_group(db_conn, host, NOW)
    gid = grp["group_id"]
    groups.join_group(db_conn, member, grp["invite_code"], NOW)

    # First obtain a valid confirmation on a veg dish, then replace/add a nonveg dish?
    # Simpler: preview fails with group_dish_blocked; also verify place refuses via stale/new state.
    groups.group_add_to_cart(db_conn, member, gid, SPEED, dish_id=nonveg_dish, quantity=1, now=NOW)

    view = groups.group_view_cart(db_conn, host, gid, SPEED)
    assert len(view["blocked_items"]) == 1
    item = view["blocked_items"][0]
    assert item["dish_id"] == nonveg_dish
    assert item["reason"] == "diet"
    assert host in item["member_user_ids"]
    assert member not in item["member_user_ids"]
    assert host_email not in str(item)

    with pytest.raises(ServiceError) as exc:
        groups.group_preview_order(
            db_conn, host, gid, SPEED, high_value_threshold=2000, ttl_seconds=600, now=NOW
        )
    assert exc.value.code == "group_dish_blocked"
    assert exc.value.http_status == 409
    assert exc.value.details["blocked_items"][0]["member_user_ids"] == [host]
    assert host_email not in str(exc.value.to_dict())

    # Insert a valid unused confirmation directly bound to the current group cart to prove place_order also re-checks.
    from app.services.orders import _fingerprint
    lines = groups._group_cart_lines(db_conn, gid)
    db_conn.execute(
        """
        INSERT INTO confirmations (id, user_id, cart_fingerprint, subtotal, eta_minutes,
                                   restaurant_id, created_at, expires_at, turn_id, group_id)
        VALUES ('conf-nonveg-check', ?, ?, 200, 20, ?, ?, ?, NULL, ?)
        """,
        (host, _fingerprint(lines), lines[0]["restaurant_id"], NOW.isoformat(),
         datetime(2026, 12, 27, 13, 0, tzinfo=timezone.utc).isoformat(), gid),
    )
    with pytest.raises(ServiceError) as exc_place:
        groups.group_place_order(
            db_conn, host, gid, SPEED, 1.0, confirmation_id="conf-nonveg-check", now=NOW
        )
    assert exc_place.value.code == "group_dish_blocked"
    assert exc_place.value.http_status == 409


def test_group_preview_and_place_refuse_allergen_dish_for_member(db_conn):
    host = _make_user(db_conn, diet="nonveg", allergens=[], budget=5000)
    member = _make_user(db_conn, diet="nonveg", allergens=["peanut"], budget=5000)
    member_email = auth.get_profile(db_conn, member)["email"]
    peanut_dish = _find_dish_sql(db_conn, "d.allergens LIKE '%peanut%'")

    grp = groups.create_group(db_conn, host, NOW)
    gid = grp["group_id"]
    groups.join_group(db_conn, member, grp["invite_code"], NOW)

    # Host can add the peanut dish individually, then member-wide check blocks preview/place.
    groups.group_add_to_cart(db_conn, host, gid, SPEED, dish_id=peanut_dish, quantity=1, now=NOW)

    with pytest.raises(ServiceError) as exc:
        groups.group_preview_order(
            db_conn, host, gid, SPEED, high_value_threshold=2000, ttl_seconds=600, now=NOW
        )
    assert exc.value.code == "group_dish_blocked"
    assert exc.value.http_status == 409
    blocked = exc.value.details["blocked_items"][0]
    assert blocked["dish_id"] == peanut_dish
    assert "allergen" in blocked["reason"]
    assert blocked["member_user_ids"] == [member]
    assert member_email not in str(exc.value.to_dict())

    # Verify group_place_order also refuses the peanut dish.
    from app.services.orders import _fingerprint
    lines = groups._group_cart_lines(db_conn, gid)
    db_conn.execute(
        """
        INSERT INTO confirmations (id, user_id, cart_fingerprint, subtotal, eta_minutes,
                                   restaurant_id, created_at, expires_at, turn_id, group_id)
        VALUES ('conf-peanut-check', ?, ?, 200, 20, ?, ?, ?, NULL, ?)
        """,
        (host, _fingerprint(lines), lines[0]["restaurant_id"], NOW.isoformat(),
         datetime(2026, 12, 27, 13, 0, tzinfo=timezone.utc).isoformat(), gid),
    )
    with pytest.raises(ServiceError) as exc_place:
        groups.group_place_order(
            db_conn, host, gid, SPEED, 1.0, confirmation_id="conf-peanut-check", now=NOW
        )
    assert exc_place.value.code == "group_dish_blocked"
    assert exc_place.value.http_status == 409


def test_group_dish_allowed_for_all_members_previews_and_places(db_conn):
    host = _make_user(db_conn, diet="veg", allergens=[], budget=5000)
    member = _make_user(db_conn, diet="nonveg", allergens=["peanut"], budget=5000)
    safe_dish = _find_dish_sql(db_conn, "d.veg_type = 'veg' AND d.allergens NOT LIKE '%peanut%'")

    grp = groups.create_group(db_conn, host, NOW)
    gid = grp["group_id"]
    groups.join_group(db_conn, member, grp["invite_code"], NOW)

    view = groups.group_add_to_cart(db_conn, member, gid, SPEED, dish_id=safe_dish, quantity=1, now=NOW)
    assert view["blocked_items"] == []

    preview = groups.group_preview_order(
        db_conn, host, gid, SPEED, high_value_threshold=2000, ttl_seconds=600, now=NOW
    )
    assert preview["status"] == "ready"
    placed = groups.group_place_order(
        db_conn, host, gid, SPEED, 1.0, confirmation_id=preview["confirmation_id"], now=NOW
    )
    assert placed["status"] == "PLACED"
    assert placed["group_id"] == gid
