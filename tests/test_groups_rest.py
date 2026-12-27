"""Tests for the thin group orders HTTP REST routes."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import eval_user


def test_group_routes_require_auth(client: TestClient):
    for method, path in [
        ("POST", "/api/groups"),
        ("POST", "/api/groups/join"),
        ("GET", "/api/groups/some-group-id"),
        ("POST", "/api/groups/some-group-id/leave"),
        ("POST", "/api/groups/some-group-id/items"),
        ("POST", "/api/groups/some-group-id/preview"),
        ("POST", "/api/groups/some-group-id/place"),
    ]:
        res = client.request(method, path)
        assert res.status_code == 401, f"{method} {path} returned {res.status_code}"


def test_group_rest_flow_and_authorisation(client: TestClient):
    host = eval_user(client, diet="veg", city="Bengaluru", budget=5000)
    member = eval_user(client, diet="veg", city="Bengaluru", budget=5000)
    outsider = eval_user(client, diet="veg", city="Bengaluru", budget=5000)

    created = client.post("/api/groups", headers=host)
    assert created.status_code == 201, created.text
    gid = created.json()["group_id"]
    invite_code = created.json()["invite_code"]

    joined = client.post("/api/groups/join", headers=member, json={"invite_code": invite_code})
    assert joined.status_code == 200, joined.text
    assert joined.json()["group_id"] == gid

    # Non-member GET returns 404 (not_found).
    non_member = client.get(f"/api/groups/{gid}", headers=outsider)
    assert non_member.status_code == 404
    assert non_member.json()["error"]["code"] == "not_found"

    # Member adds a dish via REST.
    rest_id = client.get("/api/restaurants", headers=member, params={"limit": 1}).json()["restaurants"][0]["id"]
    dish_id = client.get(f"/api/restaurants/{rest_id}/menu", headers=member).json()["dishes"][0]["id"]

    added = client.post(
        f"/api/groups/{gid}/items",
        headers=member,
        json={"dish_id": dish_id, "quantity": 2, "replace_restaurant": False},
    )
    assert added.status_code == 200, added.text
    assert added.json()["items"][0]["dish_id"] == dish_id
    assert added.json()["items"][0]["quantity"] == 2
    assert added.json()["blocked_items"] == []

    # Member preview returns confirmation_id, but member place returns 403 not_host.
    preview = client.post(
        f"/api/groups/{gid}/preview",
        headers=member,
        json={"acknowledge_over_budget": False, "confirm_high_value": False},
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["status"] == "ready"
    member_conf = preview.json()["confirmation_id"]

    member_place = client.post(
        f"/api/groups/{gid}/place",
        headers=member,
        json={"confirmation_id": member_conf},
    )
    assert member_place.status_code == 403
    assert member_place.json()["error"]["code"] == "not_host"

    # Host previews and places the order cleanly.
    host_preview = client.post(
        f"/api/groups/{gid}/preview",
        headers=host,
        json={"acknowledge_over_budget": False, "confirm_high_value": False},
    )
    assert host_preview.status_code == 200
    host_conf = host_preview.json()["confirmation_id"]

    placed = client.post(
        f"/api/groups/{gid}/place",
        headers=host,
        json={"confirmation_id": host_conf},
    )
    assert placed.status_code == 201, placed.text
    assert placed.json()["group_id"] == gid
    assert placed.json()["status"] == "PLACED"

    # Group cart is now empty, and member can leave cleanly.
    assert client.get(f"/api/groups/{gid}", headers=host).json()["items"] == []
    left = client.post(f"/api/groups/{gid}/leave", headers=member)
    assert left.status_code == 200
    assert left.json()["left"] is True
