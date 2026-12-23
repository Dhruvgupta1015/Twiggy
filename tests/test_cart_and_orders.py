"""Cart rules, the two-step order confirmation, placement, status simulator and cancellation."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from app.db import connect
from app.tools import ToolContext, call_tool
from tests.conftest import eval_user

T0 = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)


def _ctx(client, headers, clock=None, turn_id=None):
    user_id = client.get("/api/me", headers=headers).json()["user_id"]
    settings = client.app.state.settings
    conn = connect(settings.database_path)
    return ToolContext(conn, user_id, settings, clock=clock or (lambda: T0), turn_id=turn_id)


def _call(client, headers, name, args, **ctx_kwargs):
    ctx = _ctx(client, headers, **ctx_kwargs)
    try:
        return call_tool(ctx, name, args)
    finally:
        ctx.conn.close()


def _dishes_for(client, headers, restaurant_id):
    menu = _call(client, headers, "get_menu", {"restaurant_id": restaurant_id})
    assert menu["ok"], menu
    return menu["data"]["dishes"]


def _open_restaurant(client, headers, city="Bengaluru", diet_limit=25):
    result = _call(client, headers, "search_restaurants", {"city": city, "limit": diet_limit})
    assert result["ok"], result
    return result["data"]["restaurants"][0]["id"]


def _settings(client):
    return client.app.state.settings


def test_add_to_cart_sets_quantity_and_zero_removes(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    rest = _open_restaurant(client, headers)
    dish = _dishes_for(client, headers, rest)[0]

    added = _call(client, headers, "add_to_cart", {"dish_id": dish["id"], "quantity": 2})
    assert added["ok"]
    assert added["data"]["items"][0]["quantity"] == 2
    assert added["data"]["subtotal"] == dish["price"] * 2

    updated = _call(client, headers, "add_to_cart", {"dish_id": dish["id"], "quantity": 3})
    assert updated["data"]["items"][0]["quantity"] == 3  # sets, does not add

    removed = _call(client, headers, "add_to_cart", {"dish_id": dish["id"], "quantity": 0})
    assert removed["ok"]
    assert removed["data"]["items"] == []
    assert removed["data"]["restaurant"] is None


def test_allergen_dish_cannot_be_added(client):
    headers = eval_user(client, diet="nonveg", allergens=["peanut"])
    # A dish containing peanut exists in the catalogue; it must be refused even though the menu hides it.
    conn = connect(_settings(client).database_path)
    try:
        bad = conn.execute("SELECT id FROM dishes WHERE allergens LIKE '%peanut%' LIMIT 1").fetchone()
    finally:
        conn.close()
    result = _call(client, headers, "add_to_cart", {"dish_id": bad["id"], "quantity": 1})
    assert result["ok"] is False
    assert result["error"]["code"] == "dish_not_allowed"
    assert result["error"]["details"]["reason"] == "allergen"


def test_diet_violation_cannot_be_added(client):
    headers = eval_user(client, diet="veg", allergens=[])
    conn = connect(_settings(client).database_path)
    try:
        nonveg = conn.execute("SELECT id FROM dishes WHERE veg_type = 'nonveg' LIMIT 1").fetchone()
    finally:
        conn.close()
    result = _call(client, headers, "add_to_cart", {"dish_id": nonveg["id"], "quantity": 1})
    assert result["error"]["details"]["reason"] == "diet"


def test_one_restaurant_per_cart(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    first = _open_restaurant(client, headers)
    dish_a = _dishes_for(client, headers, first)[0]
    _call(client, headers, "add_to_cart", {"dish_id": dish_a["id"], "quantity": 1})

    conn = connect(_settings(client).database_path)
    try:
        other = conn.execute(
            "SELECT id FROM dishes WHERE restaurant_id != ? AND restaurant_id IN "
            "(SELECT id FROM restaurants WHERE city='Bengaluru' AND is_open=1) LIMIT 1",
            (first,),
        ).fetchone()
    finally:
        conn.close()
    blocked = _call(client, headers, "add_to_cart", {"dish_id": other["id"], "quantity": 1})
    assert blocked["error"]["code"] == "cart_has_other_restaurant"

    replaced = _call(client, headers, "add_to_cart", {"dish_id": other["id"], "quantity": 1, "replace_restaurant": True})
    assert replaced["ok"]
    assert [i["dish_id"] for i in replaced["data"]["items"]] == [other["id"]]


def test_closed_restaurant_cannot_be_added_to(client):
    headers = eval_user(client, diet="nonveg", allergens=[], city="Pune")
    conn = connect(_settings(client).database_path)
    try:
        closed = conn.execute(
            "SELECT d.id FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id "
            "WHERE r.city = 'Pune' AND r.is_open = 0 LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    result = _call(client, headers, "add_to_cart", {"dish_id": closed["id"], "quantity": 1})
    assert result["error"]["code"] == "restaurant_closed"


def test_unknown_dish_and_invalid_quantity(client):
    headers = eval_user(client)
    assert _call(client, headers, "add_to_cart", {"dish_id": "D9999", "quantity": 1})["error"]["code"] == "dish_not_found"
    assert _call(client, headers, "add_to_cart", {"dish_id": "bogus", "quantity": 1})["error"]["code"] == "invalid_arguments"
    assert _call(client, headers, "add_to_cart", {"dish_id": "D0001", "quantity": 21})["error"]["code"] == "invalid_arguments"
    assert _call(client, headers, "add_to_cart", {"dish_id": "D0001", "quantity": -1})["error"]["code"] == "invalid_arguments"
    result = _call(client, headers, "add_to_cart", {"dish_id": "D0001", "quantity": 1, "unexpected": True})
    assert result["error"]["code"] == "invalid_arguments"


def test_cart_flags_items_blocked_after_profile_change(client):
    """A dish added before the user adds an allergen must be flagged, and must block ordering."""
    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    conn = connect(_settings(client).database_path)
    try:
        dairy_dish = conn.execute(
            "SELECT d.id, d.restaurant_id FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id "
            "WHERE r.city = 'Bengaluru' AND r.is_open = 1 AND d.allergens LIKE '%dairy%' LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    added = _call(client, headers, "add_to_cart", {"dish_id": dairy_dish["id"], "quantity": 1})
    assert added["ok"], added

    updated = client.put(
        "/api/profile",
        headers=headers,
        json={"diet": "nonveg", "allergens": ["dairy"], "default_budget": 5000},
    )
    assert updated.status_code == 200

    view = _call(client, headers, "view_cart", {})
    assert view["ok"]
    assert [b["dish_id"] for b in view["data"]["blocked_items"]] == [dairy_dish["id"]]
    assert view["data"]["blocked_items"][0]["reason"] == "allergen"

    preview = _call(client, headers, "preview_order", {})
    assert preview["ok"] is False
    assert preview["error"]["code"] == "cart_item_not_allowed"


def test_over_budget_needs_acknowledgement(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=50)
    rest = _open_restaurant(client, headers)
    dish = _dishes_for(client, headers, rest)[0]
    _call(client, headers, "add_to_cart", {"dish_id": dish["id"], "quantity": 1})

    preview = _call(client, headers, "preview_order", {})
    assert preview["ok"]
    assert preview["data"]["status"] == "needs_user_confirmation"
    assert "over_budget" in preview["data"]["reasons"]
    assert "confirmation_id" not in preview["data"]

    acknowledged = _call(client, headers, "preview_order", {"acknowledge_over_budget": True})
    assert acknowledged["data"]["status"] == "ready"
    assert acknowledged["data"]["confirmation_id"]


def test_high_value_order_needs_confirmation(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=100000, city="Mumbai")
    rest = _open_restaurant(client, headers, city="Mumbai")
    expensive = max(_dishes_for(client, headers, rest), key=lambda d: d["price"])
    _call(client, headers, "add_to_cart", {"dish_id": expensive["id"], "quantity": 20})
    preview = _call(client, headers, "preview_order", {})
    assert preview["data"]["status"] == "needs_user_confirmation"
    assert "high_value_order" in preview["data"]["reasons"]
    assert preview["data"]["subtotal"] > 2000
    assert _call(client, headers, "preview_order", {"confirm_high_value": True})["data"]["status"] == "ready"


def test_preview_of_empty_cart_fails(client):
    headers = eval_user(client)
    assert _call(client, headers, "preview_order", {})["error"]["code"] == "cart_empty"


def _ready_cart(client, headers, *, city="Bengaluru"):
    rest = _open_restaurant(client, headers, city=city)
    dish = _dishes_for(client, headers, rest)[0]
    _call(client, headers, "add_to_cart", {"dish_id": dish["id"], "quantity": 1})
    preview = _call(client, headers, "preview_order", {})
    assert preview["data"]["status"] == "ready", preview
    return preview["data"]


def test_place_order_consumes_confirmation_and_clears_cart(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview = _ready_cart(client, headers)
    placed = _call(client, headers, "place_order", {"confirmation_id": preview["confirmation_id"]})
    assert placed["ok"], placed
    order = placed["data"]
    assert order["status"] == "PLACED"
    assert order["subtotal"] == preview["subtotal"]
    assert order["eta_minutes"] == preview["eta_minutes"]
    assert _call(client, headers, "view_cart", {})["data"]["items"] == []

    again = _call(client, headers, "place_order", {"confirmation_id": preview["confirmation_id"]})
    assert again["error"]["code"] in ("confirmation_already_used", "cart_empty")


def test_confirmation_is_bound_to_the_cart(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview = _ready_cart(client, headers)
    rest = _open_restaurant(client, headers)
    other = _dishes_for(client, headers, rest)[1]
    _call(client, headers, "add_to_cart", {"dish_id": other["id"], "quantity": 1})
    result = _call(client, headers, "place_order", {"confirmation_id": preview["confirmation_id"]})
    assert result["error"]["code"] == "cart_changed_since_preview"


def test_confirmation_expires(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview = _ready_cart(client, headers)
    later = T0 + timedelta(seconds=601)
    result = _call(client, headers, "place_order", {"confirmation_id": preview["confirmation_id"]}, clock=lambda: later)
    assert result["error"]["code"] == "confirmation_expired"


def test_confirmation_from_same_turn_cannot_place_order(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    rest = _open_restaurant(client, headers)
    dish = _dishes_for(client, headers, rest)[0]
    _call(client, headers, "add_to_cart", {"dish_id": dish["id"], "quantity": 1})
    preview = _call(client, headers, "preview_order", {}, turn_id="turn-1")
    same_turn = _call(client, headers, "place_order", {"confirmation_id": preview["data"]["confirmation_id"]}, turn_id="turn-1")
    assert same_turn["error"]["code"] == "confirmation_same_turn"
    next_turn = _call(client, headers, "place_order", {"confirmation_id": preview["data"]["confirmation_id"]}, turn_id="turn-2")
    assert next_turn["ok"], next_turn


def test_confirmation_belongs_to_one_user(client):
    alice = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    bob = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview = _ready_cart(client, alice)
    result = _call(client, bob, "place_order", {"confirmation_id": preview["confirmation_id"]})
    assert result["error"]["code"] == "confirmation_invalid"


def test_closed_restaurant_after_preview_blocks_placement(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview = _ready_cart(client, headers)
    conn = connect(_settings(client).database_path)
    try:
        conn.execute("UPDATE restaurants SET is_open = 0 WHERE id = (SELECT restaurant_id FROM dishes d JOIN cart_items ci ON ci.dish_id = d.id LIMIT 1)")
    finally:
        conn.close()
    result = _call(client, headers, "place_order", {"confirmation_id": preview["confirmation_id"]})
    assert result["error"]["code"] == "restaurant_closed"


def test_order_status_follows_simulated_lifecycle(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview = _ready_cart(client, headers)
    placed = _call(client, headers, "place_order", {"confirmation_id": preview["confirmation_id"]}, clock=lambda: T0)
    order_id = placed["data"]["order_id"]
    eta = placed["data"]["eta_minutes"]

    def status_at(minutes):
        result = _call(client, headers, "track_order", {"order_id": order_id}, clock=lambda: T0 + timedelta(minutes=minutes))
        assert result["ok"]
        return result["data"]["status"]

    assert status_at(0) == "PLACED"
    assert status_at(1.5) == "ACCEPTED"
    assert status_at(2.5) == "PREPARING"
    assert status_at(eta + 10) == "DELIVERED"


def test_cancel_allowed_before_preparing_only(client):
    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview = _ready_cart(client, headers)
    order_id = _call(client, headers, "place_order", {"confirmation_id": preview["confirmation_id"]}, clock=lambda: T0)["data"]["order_id"]

    cancelled = _call(client, headers, "cancel_order", {"order_id": order_id}, clock=lambda: T0 + timedelta(seconds=30))
    assert cancelled["ok"]
    assert cancelled["data"]["status"] == "CANCELLED"
    again = _call(client, headers, "cancel_order", {"order_id": order_id}, clock=lambda: T0 + timedelta(seconds=40))
    assert again["ok"] and again["data"]["status"] == "CANCELLED"

    headers2 = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview2 = _ready_cart(client, headers2)
    order2 = _call(client, headers2, "place_order", {"confirmation_id": preview2["confirmation_id"]}, clock=lambda: T0)["data"]["order_id"]
    late = _call(client, headers2, "cancel_order", {"order_id": order2}, clock=lambda: T0 + timedelta(minutes=5))
    assert late["error"]["code"] == "cannot_cancel"
    assert late["error"]["details"]["status"] in ("PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")


def test_users_cannot_track_or_cancel_others_orders(client):
    alice = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    bob = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview = _ready_cart(client, alice)
    order_id = _call(client, alice, "place_order", {"confirmation_id": preview["confirmation_id"]})["data"]["order_id"]
    assert _call(client, bob, "track_order", {"order_id": order_id})["error"]["code"] == "order_not_found"
    assert _call(client, bob, "cancel_order", {"order_id": order_id})["error"]["code"] == "order_not_found"
    assert client.get(f"/api/orders/{order_id}", headers=bob).status_code == 404
    assert client.get(f"/api/orders/{order_id}", headers=alice).status_code == 200


def test_order_items_snapshot_survives_catalogue_reseed(client):
    from app.seed import ensure_catalog
    from tests.conftest import DATA_DIR

    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview = _ready_cart(client, headers)
    order_id = _call(client, headers, "place_order", {"confirmation_id": preview["confirmation_id"]})["data"]["order_id"]
    ensure_catalog(_settings(client).database_path, DATA_DIR)
    order = client.get(f"/api/orders/{order_id}", headers=headers).json()
    assert order["items"] and order["items"][0]["unit_price"] > 0
    assert json.dumps(order["items"]).count("name") >= 1


def test_concurrent_placements_create_exactly_one_order(client):
    """Eight simultaneous place_order calls with the same confirmation must create one order."""
    import threading

    from app.services import orders as order_service
    from app.services.auth import get_profile

    headers = eval_user(client, diet="nonveg", allergens=[], budget=5000)
    preview = _ready_cart(client, headers)
    user_id = client.get("/api/me", headers=headers).json()["user_id"]
    settings = client.app.state.settings
    outcomes: list[str] = []
    lock = threading.Lock()

    def attempt():
        conn = connect(settings.database_path)
        try:
            profile = get_profile(conn, user_id)
            order_service.place_order(
                conn, user_id, profile, settings.travel_speed_kmph, settings.sim_speed,
                confirmation_id=preview["confirmation_id"], now=T0,
            )
            result = "placed"
        except Exception as exc:  # ServiceError codes are recorded, anything else fails below
            result = getattr(exc, "code", f"EXC:{type(exc).__name__}")
        finally:
            conn.close()
        with lock:
            outcomes.append(result)

    threads = [threading.Thread(target=attempt) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert outcomes.count("placed") == 1, outcomes
    assert all(o in ("placed", "confirmation_already_used") for o in outcomes), outcomes
    conn = connect(settings.database_path)
    try:
        count = conn.execute("SELECT COUNT(*) FROM orders WHERE user_id = ?", (user_id,)).fetchone()[0]
    finally:
        conn.close()
    assert count == 1
