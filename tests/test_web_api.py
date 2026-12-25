"""Tests for the thin REST routes backing the Genie web workspace."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import eval_user


def test_cities_returns_dataset_cities(client: TestClient):
    res = client.get("/api/cities")
    assert res.status_code == 200
    assert res.json()["cities"] == ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"]


def test_web_routes_require_auth(client: TestClient):
    for method, path in [
        ("GET", "/api/restaurants"),
        ("GET", "/api/restaurants/R001/menu"),
        ("PUT", "/api/cart/items"),
        ("POST", "/api/orders/preview"),
        ("POST", "/api/orders/place"),
        ("GET", "/api/orders"),
        ("POST", "/api/orders/fake-order-id/cancel"),
        ("GET", "/api/genie/history?conversation_id=conv-12345678"),
    ]:
        res = client.request(method, path)
        assert res.status_code == 401, f"{method} {path} returned {res.status_code}"


def test_explore_cart_preview_place_list_cancel_flow(client: TestClient):
    headers = eval_user(client, diet="veg", allergens=["peanut"], city="Bengaluru", budget=5000)

    search = client.get("/api/restaurants", headers=headers, params={"limit": 5})
    assert search.status_code == 200
    restaurants = search.json()["restaurants"]
    assert restaurants
    for r in restaurants:
        assert "description" not in r

    rest_id = restaurants[0]["id"]
    menu = client.get(f"/api/restaurants/{rest_id}/menu", headers=headers)
    assert menu.status_code == 200
    menu_data = menu.json()
    assert "description" not in menu_data["restaurant"]
    assert menu_data["dishes"]
    dish = menu_data["dishes"][0]
    assert dish["veg_type"] == "veg"
    assert "peanut" not in [a.lower() for a in dish["allergens"]]

    added = client.put(
        "/api/cart/items",
        headers=headers,
        json={"dish_id": dish["id"], "quantity": 1, "replace_restaurant": False},
    )
    assert added.status_code == 200
    assert added.json()["items"][0]["dish_id"] == dish["id"]

    preview = client.post(
        "/api/orders/preview",
        headers=headers,
        json={"acknowledge_over_budget": False, "confirm_high_value": False},
    )
    assert preview.status_code == 200
    assert preview.json()["status"] == "ready"
    conf_id = preview.json()["confirmation_id"]

    placed = client.post("/api/orders/place", headers=headers, json={"confirmation_id": conf_id})
    assert placed.status_code == 201
    order_id = placed.json()["order_id"]
    assert placed.json()["status"] == "PLACED"

    listed = client.get("/api/orders", headers=headers)
    assert listed.status_code == 200
    assert any(o["order_id"] == order_id for o in listed.json()["orders"])

    # Another user must never see this order.
    other = eval_user(client, diet="nonveg", city="Bengaluru", budget=500)
    other_orders = client.get("/api/orders", headers=other)
    assert other_orders.status_code == 200
    assert other_orders.json()["orders"] == []

    cancelled = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"


def test_history_endpoint_returns_empty_for_new_conversation(client: TestClient):
    headers = eval_user(client)
    res = client.get("/api/genie/history", headers=headers, params={"conversation_id": "conv-abcdef1234"})
    assert res.status_code == 200
    assert res.json() == {"messages": []}


def test_cross_user_cannot_read_or_cancel_order_or_clear_cart(client: TestClient):
    owner = eval_user(client, diet="nonveg", city="Bengaluru", budget=5000)
    other = eval_user(client, diet="nonveg", city="Bengaluru", budget=5000)

    rest_id = client.get("/api/restaurants", headers=owner, params={"limit": 1}).json()["restaurants"][0]["id"]
    dish_id = client.get(f"/api/restaurants/{rest_id}/menu", headers=owner).json()["dishes"][0]["id"]
    assert client.put(
        "/api/cart/items",
        headers=owner,
        json={"dish_id": dish_id, "quantity": 1, "replace_restaurant": False},
    ).status_code == 200

    # Other user cannot read or remove the owner's cart item.
    assert client.get("/api/cart", headers=other).json()["items"] == []
    client.put(
        "/api/cart/items",
        headers=other,
        json={"dish_id": dish_id, "quantity": 0, "replace_restaurant": False},
    )
    assert len(client.get("/api/cart", headers=owner).json()["items"]) == 1

    conf_id = client.post(
        "/api/orders/preview",
        headers=owner,
        json={"acknowledge_over_budget": False, "confirm_high_value": False},
    ).json()["confirmation_id"]
    order_id = client.post("/api/orders/place", headers=owner, json={"confirmation_id": conf_id}).json()["order_id"]

    # Other user cannot track or cancel the owner's order; owner's order stays PLACED.
    assert client.get(f"/api/orders/{order_id}", headers=other).status_code == 404
    assert client.post(f"/api/orders/{order_id}/cancel", headers=other).status_code == 404
    assert client.get(f"/api/orders/{order_id}", headers=owner).json()["status"] == "PLACED"
