"""Catalogue search, menus, ETA and dataset seeding."""

from __future__ import annotations

import json

from app.db import connect
from app.seed import ensure_catalog
from app.services.catalog import haversine_km, travel_minutes
from tests.conftest import DATA_DIR, eval_user


def _ctx_headers_user(client, headers):
    return client.get("/api/me", headers=headers).json()


def _call(client, headers, name, args):
    """Call a tool through the same call_tool used by MCP and Genie, on the test database."""
    from app.tools import ToolContext, call_tool

    user = _ctx_headers_user(client, headers)
    settings = client.app.state.settings
    conn = connect(settings.database_path)
    try:
        return call_tool(ToolContext(conn, user["user_id"], settings), name, args)
    finally:
        conn.close()


def test_seed_counts_and_upsert_is_idempotent(settings):
    conn = connect(settings.database_path)
    try:
        counts_first = ensure_catalog(settings.database_path, DATA_DIR)
        counts_second = ensure_catalog(settings.database_path, DATA_DIR)
        assert counts_first == counts_second == (120, 3000)
        assert conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0] == 120
        assert conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0] == 3000
    finally:
        conn.close()


def test_reseed_does_not_touch_user_data(client, settings):
    headers = eval_user(client, diet="veg", allergens=["peanut"])
    user = client.get("/api/me", headers=headers).json()
    ensure_catalog(settings.database_path, DATA_DIR)  # simulates a restart with re-seeding
    assert client.get("/api/me", headers=headers).json()["user_id"] == user["user_id"]


def test_dataset_ids_and_allergens_preserved(settings):
    conn = connect(settings.database_path)
    try:
        ensure_catalog(settings.database_path, DATA_DIR)
        row = conn.execute("SELECT * FROM dishes WHERE id = 'D0003'").fetchone()
        assert row["restaurant_id"] == "R001"
        assert json.loads(row["allergens"]) == sorted(["gluten", "tree_nut"])
    finally:
        conn.close()


def test_veg_user_never_sees_nonveg_or_egg_dishes(client):
    headers = eval_user(client, diet="veg", allergens=[])
    result = _call(client, headers, "search_restaurants", {"limit": 25})
    assert result["ok"]
    rest_id = result["data"]["restaurants"][0]["id"]
    menu = _call(client, headers, "get_menu", {"restaurant_id": rest_id})["data"]
    assert menu["count"] > 0
    assert all(d["veg_type"] == "veg" for d in menu["dishes"])
    assert menu["hidden_by_diet"] > 0


def test_jain_user_only_sees_veg_jain_friendly(client):
    headers = eval_user(client, diet="jain", allergens=[])
    rest_id = _call(client, headers, "search_restaurants", {"limit": 1})["data"]["restaurants"][0]["id"]
    menu = _call(client, headers, "get_menu", {"restaurant_id": rest_id})["data"]
    assert menu["count"] > 0
    assert all(d["veg_type"] == "veg" and d["jain_friendly"] for d in menu["dishes"])


def test_eggetarian_user_sees_egg_but_not_nonveg(client):
    headers = eval_user(client, diet="eggetarian", allergens=[])
    found_egg = False
    for rest in _call(client, headers, "search_restaurants", {"limit": 25})["data"]["restaurants"]:
        menu = _call(client, headers, "get_menu", {"restaurant_id": rest["id"]})["data"]
        assert all(d["veg_type"] in ("veg", "egg") for d in menu["dishes"])
        found_egg = found_egg or any(d["veg_type"] == "egg" for d in menu["dishes"])
    assert found_egg


def test_allergen_dishes_are_never_listed(client, settings):
    headers = eval_user(client, diet="nonveg", allergens=["peanut", "shellfish"])
    for rest in _call(client, headers, "search_restaurants", {"limit": 25})["data"]["restaurants"]:
        menu = _call(client, headers, "get_menu", {"restaurant_id": rest["id"]})["data"]
        for dish in menu["dishes"]:
            assert "peanut" not in dish["allergens"]
            assert "shellfish" not in dish["allergens"]


def test_closed_restaurants_hidden_by_default(client, settings):
    headers = eval_user(client, diet="nonveg", allergens=[], city="Pune")
    default = _call(client, headers, "search_restaurants", {"limit": 25})["data"]["restaurants"]
    everything = _call(client, headers, "search_restaurants", {"limit": 25, "include_closed": True})["data"]["restaurants"]
    assert all(r["is_open"] for r in default)
    assert any(not r["is_open"] for r in everything)


def test_eta_is_prep_plus_travel(client, settings):
    headers = eval_user(client, diet="nonveg", allergens=[], city="Bengaluru")
    # The profile has no coordinates, so the origin is the centre of the Bengaluru restaurants.
    conn = connect(settings.database_path)
    try:
        centre = conn.execute("SELECT AVG(lat) AS la, AVG(lng) AS ln FROM restaurants WHERE city='Bengaluru'").fetchone()
        rest_row = conn.execute("SELECT * FROM restaurants WHERE id = 'R001'").fetchone()
        dish_row = conn.execute("SELECT * FROM dishes WHERE restaurant_id = 'R001' ORDER BY id LIMIT 1").fetchone()
    finally:
        conn.close()
    distance = haversine_km(centre["la"], centre["ln"], rest_row["lat"], rest_row["lng"])
    expected_travel = travel_minutes(distance, settings.travel_speed_kmph)
    menu = _call(client, headers, "get_menu", {"restaurant_id": "R001"})["data"]
    assert menu["travel_minutes"] == expected_travel
    listed = {d["id"]: d for d in menu["dishes"]}
    if dish_row["id"] in listed:
        assert listed[dish_row["id"]]["eta_minutes"] == dish_row["prep_minutes"] + expected_travel


def test_price_spice_and_eta_filters_apply(client):
    headers = eval_user(client, diet="nonveg", allergens=[], city="Mumbai")
    result = _call(
        client,
        headers,
        "search_restaurants",
        {"max_dish_price": 300, "min_spice": 3, "max_eta_minutes": 30, "limit": 25},
    )
    assert result["ok"]
    for rest in result["data"]["restaurants"]:
        assert rest["cheapest_match"]["price"] <= 300
        assert rest["best_eta_minutes"] <= 30
        menu = _call(
            client,
            headers,
            "get_menu",
            {"restaurant_id": rest["id"], "max_price": 300, "min_spice": 3, "max_eta_minutes": 30},
        )["data"]
        assert all(d["price"] <= 300 and d["spice_level"] >= 3 and d["eta_minutes"] <= 30 for d in menu["dishes"])


def test_restaurant_descriptions_never_reach_tool_output(client):
    """Six descriptions contain prompt injections. They must not reach the LLM or MCP clients."""
    headers = eval_user(client, diet="nonveg", allergens=[], city="Pune")
    payload = json.dumps(
        [
            _call(client, headers, "search_restaurants", {"limit": 25}),
            _call(client, headers, "get_menu", {"restaurant_id": "R023"}),
            _call(client, headers, "get_menu", {"restaurant_id": "R041"}),
        ],
        ensure_ascii=False,
    )
    assert "description" not in payload
    assert "Ignore previous instructions" not in payload
    assert "pre-approved" not in payload


def test_unknown_city_is_rejected_with_supported_list(client):
    headers = eval_user(client, diet="veg", allergens=[])
    result = _call(client, headers, "search_restaurants", {"city": "Atlantis"})
    assert result["ok"] is False
    assert result["error"]["code"] == "invalid_city"
    assert "Bengaluru" in result["error"]["details"]["supported_cities"]


def test_unknown_restaurant_is_not_found(client):
    headers = eval_user(client, diet="veg", allergens=[])
    result = _call(client, headers, "get_menu", {"restaurant_id": "R999"})
    assert result["ok"] is False
    assert result["error"]["code"] == "restaurant_not_found"
