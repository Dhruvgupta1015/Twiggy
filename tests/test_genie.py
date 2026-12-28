"""Genie agent loop, guardrails and the chat route.

These tests use a scripted language model (a test double). They verify the agent's own
rules: the same-turn confirmation guard, the step limit, error handling, history and
streaming. They do NOT measure how well a real model behaves. That is what the live
evaluation in evals/ is for, and it needs a Gemini key.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime, timezone

from app.db import connect
from app.genie import store
from app.genie.agent import GenieAgent, tool_declarations
from app.genie.llm import GeminiProvider, LLMResponse, LLMUnavailable, ToolCall
from tests.conftest import eval_user

T0 = datetime(2026, 12, 23, 10, 0, tzinfo=timezone.utc)


class ScriptedProvider:
    def __init__(self, respond: Callable[[list, int], LLMResponse]) -> None:
        self._respond = respond
        self.calls = 0
        self.history_lengths: list[int] = []

    def generate(self, system, history, tools):
        assert system and "Genie" in system
        names = {t["name"] for t in tools}
        assert names == {
            "search_restaurants", "get_menu", "add_to_cart", "view_cart",
            "preview_order", "place_order", "track_order", "cancel_order",
        }
        self.history_lengths.append(len(history))
        response = self._respond(history, self.calls)
        self.calls += 1
        return response


def _text(text: str) -> LLMResponse:
    return LLMResponse(text=text)


def _tool(name: str, **args) -> LLMResponse:
    return LLMResponse(tool_calls=[ToolCall(name=name, args=args)])


def _agent(client, provider, headers, clock=None):
    user_id = client.get("/api/me", headers=headers).json()["user_id"]
    settings = client.app.state.settings
    conn = connect(settings.database_path)
    return GenieAgent(conn=conn, user_id=user_id, settings=settings, provider=provider, clock=clock or (lambda: T0)), conn


def _run(agent, conversation_id, message):
    return list(agent.chat(conversation_id, message))


def _tool_results(events):
    return [e for e in events if e["type"] == "tool_result"]


def test_tool_declarations_are_clean_json_schema():
    declarations = tool_declarations()
    assert len(declarations) == 8
    text = json.dumps(declarations)
    assert '"title"' not in text
    assert '"additionalProperties"' not in text
    add = next(d for d in declarations if d["name"] == "add_to_cart")
    assert add["parameters"]["properties"]["quantity"]["maximum"] == 20
    assert "dish_id" in add["parameters"]["required"]


def test_ambiguous_request_gets_a_question_and_no_cart_change(client):
    headers = eval_user(client, diet="veg", allergens=[], city="Delhi", budget=500)
    provider = ScriptedProvider(lambda h, i: _text("Would you like a spicy starter or a main course?"))
    agent, conn = _agent(client, provider, headers)
    try:
        events = _run(agent, "conv-ambiguous-1", "something nice")
    finally:
        conn.close()
    assert events[-2]["type"] == "message" and events[-2]["text"].endswith("?")
    assert events[-1]["type"] == "done"
    assert client.get("/api/cart", headers=headers).json()["items"] == []


def test_allergen_dish_is_refused_by_the_tool_even_if_the_model_asks(client):
    headers = eval_user(client, diet="nonveg", allergens=["peanut"], city="Bengaluru", budget=5000)
    conn = connect(client.app.state.settings.database_path)
    try:
        bad = conn.execute(
            "SELECT d.id FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id "
            "WHERE r.is_open = 1 AND d.allergens LIKE '%peanut%' ORDER BY d.id LIMIT 1"
        ).fetchone()["id"]
    finally:
        conn.close()

    def respond(history, i):
        if i == 0:
            return _tool("add_to_cart", dish_id=bad, quantity=1)
        return _text("That dish contains peanuts, which is on your allergy list, so I cannot add it.")

    provider = ScriptedProvider(respond)
    agent, conn = _agent(client, provider, headers)
    try:
        events = _run(agent, "conv-allergen-1", "add the peanut dish please")
    finally:
        conn.close()
    result = _tool_results(events)[0]
    assert result["ok"] is False
    assert result["result"]["error"]["code"] == "dish_not_allowed"
    assert result["result"]["error"]["details"]["reason"] == "allergen"
    assert client.get("/api/cart", headers=headers).json()["items"] == []


def test_order_cannot_be_placed_in_the_same_turn_as_its_preview(client):
    headers = eval_user(client, diet="nonveg", allergens=[], city="Bengaluru", budget=5000)
    conn = connect(client.app.state.settings.database_path)
    try:
        dish = conn.execute(
            "SELECT d.id FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id "
            "WHERE r.city='Bengaluru' AND r.is_open=1 ORDER BY d.price LIMIT 1"
        ).fetchone()["id"]
    finally:
        conn.close()

    def respond(history, i):
        if i == 0:
            return _tool("add_to_cart", dish_id=dish, quantity=1)
        if i == 1:
            return _tool("preview_order")
        if i == 2:
            # The model tries to place the order straight after the preview, without waiting for the user.
            confirmation = next(
                item["result"]["data"]["confirmation_id"]
                for item in history
                if item["kind"] == "tool_result" and item["name"] == "preview_order"
            )
            return _tool("place_order", confirmation_id=confirmation)
        return _text("Here is your preview. Shall I place the order?")

    provider = ScriptedProvider(respond)
    agent, conn = _agent(client, provider, headers)
    try:
        events = _run(agent, "conv-same-turn-1", "order the cheapest dish")
    finally:
        conn.close()
    place = [e for e in _tool_results(events) if e["name"] == "place_order"][0]
    assert place["ok"] is False
    assert place["result"]["error"]["code"] == "confirmation_same_turn"
    assert client.get("/api/cart", headers=headers).json()["items"], "cart must remain for the user to confirm"


def test_order_succeeds_only_after_the_user_confirms_in_a_later_turn(client):
    headers = eval_user(client, diet="nonveg", allergens=[], city="Bengaluru", budget=5000)
    conn = connect(client.app.state.settings.database_path)
    try:
        dish = conn.execute(
            "SELECT d.id FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id "
            "WHERE r.city='Bengaluru' AND r.is_open=1 ORDER BY d.price LIMIT 1"
        ).fetchone()["id"]
    finally:
        conn.close()

    def turn_one(history, i):
        if i == 0:
            return _tool("add_to_cart", dish_id=dish, quantity=1)
        if i == 1:
            return _tool("preview_order")
        return _text("Your order: 1 item, ready to place. Shall I confirm it?")

    def turn_two(history, i):
        if i == 0:
            confirmation = next(
                item["result"]["data"]["confirmation_id"]
                for item in history
                if item["kind"] == "tool_result" and item["name"] == "preview_order"
            )
            return _tool("place_order", confirmation_id=confirmation)
        return _text("Your order is placed.")

    responses = {"one": turn_one, "two": turn_two}
    conversation = "conv-confirm-1"
    agent, conn = _agent(client, ScriptedProvider(lambda h, i: responses["one"](h, i)), headers)
    try:
        _run(agent, conversation, "one veg dish please")
    finally:
        conn.close()
    agent2, conn2 = _agent(client, ScriptedProvider(lambda h, i: responses["two"](h, i)), headers)
    try:
        events = _run(agent2, conversation, "yes, confirm")
    finally:
        conn2.close()
    place = [e for e in _tool_results(events) if e["name"] == "place_order"][0]
    assert place["ok"] is True, place
    assert place["result"]["data"]["status"] == "PLACED"


def test_step_limit_stops_a_looping_model(client):
    headers = eval_user(client)
    provider = ScriptedProvider(lambda h, i: _tool("view_cart"))
    agent, conn = _agent(client, provider, headers)
    try:
        events = _run(agent, "conv-loop-1", "hello")
    finally:
        conn.close()
    assert provider.calls == client.app.state.settings.genie_max_steps
    assert events[-1]["type"] == "done"
    assert any(e["type"] == "message" for e in events)


def test_model_outage_is_reported_without_crashing(client):
    headers = eval_user(client)

    def boom(history, i):
        raise LLMUnavailable("the language model request failed")

    agent, conn = _agent(client, ScriptedProvider(boom), headers)
    try:
        events = _run(agent, "conv-outage-1", "hi")
    finally:
        conn.close()
    assert events[0]["type"] == "error"
    assert events[0]["code"] == "llm_unavailable"
    assert events[-1]["type"] == "done"


def test_unknown_tool_from_model_is_an_error_result_not_a_crash(client):
    headers = eval_user(client)
    provider = ScriptedProvider(lambda h, i: _tool("delete_database") if i == 0 else _text("Sorry, I cannot do that."))
    agent, conn = _agent(client, provider, headers)
    try:
        events = _run(agent, "conv-unknown-tool", "drop everything")
    finally:
        conn.close()
    result = _tool_results(events)[0]
    assert result["ok"] is False
    assert result["result"]["error"]["code"] == "unknown_tool"


def test_history_is_user_scoped_and_starts_at_a_user_turn(client):
    alice = eval_user(client)
    bob = eval_user(client)
    settings = client.app.state.settings
    conn = connect(settings.database_path)
    try:
        alice_id = client.get("/api/me", headers=alice).json()["user_id"]
        bob_id = client.get("/api/me", headers=bob).json()["user_id"]
        store.save(conn, user_id=alice_id, conversation_id="shared-id", turn_id="t1", kind="user_text", payload={"text": "alice secret"})
        store.save(conn, user_id=bob_id, conversation_id="shared-id", turn_id="t2", kind="user_text", payload={"text": "bob question"})
        alice_history = store.load(conn, user_id=alice_id, conversation_id="shared-id", limit=30)
        assert [item["text"] for item in alice_history] == ["alice secret"]
        for i in range(40):
            store.save(conn, user_id=alice_id, conversation_id="long", turn_id=f"x{i}", kind="assistant_text", payload={"text": f"m{i}"})
        window = store.load(conn, user_id=alice_id, conversation_id="long", limit=5)
        assert window == [] or window[0]["kind"] == "user_text"
    finally:
        conn.close()


def test_gemini_message_conversion_keeps_roles_and_signatures(settings):
    provider = GeminiProvider(api_key="test-key-not-used-for-network", model="test-model")
    import base64

    signature = base64.b64encode(b"sig-bytes").decode("ascii")
    history = [
        {"kind": "user_text", "text": "hi"},
        {"kind": "tool_call", "name": "search_restaurants", "args": {"limit": 2}, "signature": signature},
        {"kind": "tool_result", "name": "search_restaurants", "result": {"ok": True}},
        {"kind": "assistant_text", "text": "found some"},
    ]
    contents = provider._contents(history)
    assert [c.role for c in contents] == ["user", "model", "user", "model"]
    call_part = contents[1].parts[0]
    assert call_part.function_call.name == "search_restaurants"
    assert call_part.thought_signature == b"sig-bytes"
    response_part = contents[2].parts[0]
    assert response_part.function_response.response == {"result": {"ok": True}}


def test_chat_route_requires_auth_and_configured_model(client):
    assert client.post("/api/genie/chat", json={"conversation_id": "conv-abcdef12", "message": "hi"}).status_code == 401
    headers = eval_user(client)
    response = client.post(
        "/api/genie/chat",
        headers=headers,
        json={"conversation_id": "conv-abcdef12", "message": "hi"},
    )
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "llm_not_configured"


def test_chat_route_streams_events_as_sse(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app

    provider = ScriptedProvider(lambda h, i: _text("Hello! How can I help?"))
    app = create_app(settings=settings, provider_factory=lambda s: provider)
    with TestClient(app) as c:
        headers = eval_user(c)
        with c.stream(
            "POST",
            "/api/genie/chat",
            headers=headers,
            json={"conversation_id": "conv-stream-1", "message": "hello"},
        ) as response:
            assert response.status_code == 200
            assert response.headers["content-type"].startswith("text/event-stream")
            body = "".join(response.iter_text())
    events = [json.loads(line[len("data: "):]) for line in body.splitlines() if line.startswith("data: ")]
    assert [e["type"] for e in events] == ["message", "done"]
    assert events[0]["text"] == "Hello! How can I help?"


def test_chat_route_rejects_bad_conversation_id(settings):
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(settings=settings, provider_factory=lambda s: ScriptedProvider(lambda h, i: _text("x")))
    with TestClient(app) as c:
        headers = eval_user(c)
        response = c.post("/api/genie/chat", headers=headers, json={"conversation_id": "bad id!", "message": "hi"})
        assert response.status_code == 422


def test_system_prompt_contains_language_rule():
    from app.genie.prompts import SYSTEM_PROMPT

    assert "Reply in the same language as the user's latest message." in SYSTEM_PROMPT
    assert "If the latest message is in English, reply in English" in SYSTEM_PROMPT
    assert "Hindi (Devanagari) or Hinglish (Roman Hindi)" in SYSTEM_PROMPT


def test_genie_declarations_expose_only_eight_personal_tools_without_group_id():
    from app.genie.agent import tool_declarations

    decls = tool_declarations()
    names = {d["name"] for d in decls}
    assert names == {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
    for decl in decls:
        props = decl["parameters"].get("properties", {})
        assert "group_id" not in props, f"group_id leaked into Genie tool {decl['name']}"
