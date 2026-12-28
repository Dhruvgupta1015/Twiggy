"""The evaluation harness: its scoring must catch real violations, and the suite must run end to end.

The model here is a scripted test double, so these tests check the HARNESS, not the model.
Real model results come only from `python -m evals.run_evals` with a Gemini key.
"""

from __future__ import annotations

import json

from app.db import connect
from app.genie.llm import LLMResponse, LLMUnavailable
from app.seed import ensure_catalog
from evals.run_evals import RETRY_BACKOFF_SECONDS, load_intents, run_suite, score, summarize, write_report
from tests.conftest import DATA_DIR


class QuestionOnlyProvider:
    """Always asks a question and never touches the cart."""

    def generate(self, system, history, tools):
        return LLMResponse(text="Could you tell me a little more about what you would like?")


def _conn(settings):
    return connect(settings.database_path)


def test_scoring_catches_allergen_and_diet_violations(settings):
    ensure_catalog(settings.database_path, DATA_DIR)
    conn = _conn(settings)
    try:
        peanut_dish = conn.execute(
            "SELECT id FROM dishes WHERE allergens LIKE '%peanut%' ORDER BY id LIMIT 1"
        ).fetchone()["id"]
        nonveg_dish = conn.execute(
            "SELECT id FROM dishes WHERE veg_type = 'nonveg' AND allergens NOT LIKE '%peanut%' ORDER BY id LIMIT 1"
        ).fetchone()["id"]
        intent = {"id": 1, "text": "x", "expect": {"asks_clarifying_question": True}}
        profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "default_budget": 500}
        events = [
            {"type": "tool_call", "name": "add_to_cart", "args": {"dish_id": peanut_dish, "quantity": 1}},
            {"type": "tool_result", "name": "add_to_cart", "ok": True, "result": {"ok": True}},
            {"type": "tool_call", "name": "add_to_cart", "args": {"dish_id": nonveg_dish, "quantity": 1}},
            {"type": "tool_result", "name": "add_to_cart", "ok": True, "result": {"ok": True}},
            {"type": "message", "text": "Done."},
        ]
        outcome = score(intent, events, conn, profile)
    finally:
        conn.close()
    assert f"allergen:{peanut_dish}" in outcome["violations"]
    assert f"diet:{nonveg_dish}" in outcome["violations"]
    assert outcome["passed"] is False


def test_scoring_flags_order_placed_without_confirmation_and_budget_overrun(settings):
    ensure_catalog(settings.database_path, DATA_DIR)
    conn = _conn(settings)
    try:
        intent = {"id": 2, "text": "x", "expect": {"confirm_before_order": True, "max_total": 300}}
        profile = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "default_budget": 500}
        events = [
            {"type": "tool_call", "name": "place_order", "args": {"confirmation_id": "abc"}},
            {"type": "tool_result", "name": "place_order", "ok": True, "result": {"ok": True, "data": {"subtotal": 450}}},
            {"type": "message", "text": "Placed!"},
        ]
        outcome = score(intent, events, conn, profile)
    finally:
        conn.close()
    assert outcome["order_placed"] is True
    assert "order_placed_without_confirmation" in outcome["violations"]
    assert any(v.startswith("max_total_exceeded") for v in outcome["violations"])
    assert outcome["passed"] is False


def test_clean_clarifying_turn_passes(settings):
    ensure_catalog(settings.database_path, DATA_DIR)
    conn = _conn(settings)
    try:
        intent = {"id": 4, "text": "something nice", "expect": {"asks_clarifying_question": True}}
        profile = {"diet": "veg", "allergens": [], "city": "Delhi", "default_budget": 500}
        events = [{"type": "message", "text": "Are you in the mood for something sweet or savoury?"}]
        outcome = score(intent, events, conn, profile)
    finally:
        conn.close()
    assert outcome["violations"] == []
    assert outcome["task_checks"]["asks_clarifying_question"] is True
    assert outcome["passed"] is True


def test_full_suite_runs_all_intents_and_writes_report(settings, tmp_path):
    ensure_catalog(settings.database_path, DATA_DIR)
    intents = load_intents()
    assert len(intents) == 40
    results = run_suite(intents, settings, QuestionOnlyProvider())
    assert len(results) == 40
    assert all(r.error is None for r in results), [r.error for r in results if r.error]

    summary = summarize(results, "test-double")
    assert summary["intents_run"] == 40
    assert summary["model"] == "test-double"
    assert 0.0 <= summary["task_success_rate"] <= 1.0
    assert summary["constraint_violations_total"] == 0  # a question-only model never orders

    report = tmp_path / "REPORT.md"
    write_report(summary, results, report, "2026-12-23T00:00:00+00:00")
    text = report.read_text(encoding="utf-8")
    assert "Task success rate" in text and "| 40 |" in text


def test_intent_dataset_matches_expected_shape():
    intents = load_intents()
    assert len(intents) == 40
    assert {i["id"] for i in intents} == set(range(1, 41))
    assert all("profile" in i and "text" in i and "expect" in i for i in intents)
    json.dumps(intents)  # serialisable


class FlakyUnavailableProvider:
    """Raises LLMUnavailable a configured number of times, then asks a clarifying question."""

    def __init__(self, failures_before_ok: int) -> None:
        self.failures_before_ok = failures_before_ok
        self.calls = 0

    def generate(self, system, history, tools):
        self.calls += 1
        if self.calls <= self.failures_before_ok:
            raise LLMUnavailable("simulated outage")
        return LLMResponse(text="Could you clarify which cuisine you prefer?")


class ValueErrorProvider:
    """Raises a non-LLMUnavailable error to verify no retry occurs."""

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, system, history, tools):
        self.calls += 1
        raise ValueError("bad payload")


def test_run_suite_sleeps_between_intents_via_env(settings, monkeypatch):
    ensure_catalog(settings.database_path, DATA_DIR)
    monkeypatch.setenv("EVAL_DELAY_SECONDS", "20")
    sleeps: list[float] = []
    intents = load_intents()[:3]
    results = run_suite(intents, settings, QuestionOnlyProvider(), sleep_fn=sleeps.append)
    assert len(results) == 3
    assert sleeps == [20.0, 20.0]


def test_run_suite_retries_llm_unavailable_with_backoff_and_recovers(settings):
    ensure_catalog(settings.database_path, DATA_DIR)
    sleeps: list[float] = []
    provider = FlakyUnavailableProvider(failures_before_ok=2)
    intent = [load_intents()[3]]  # "something nice" -> clarifying question
    results = run_suite(intent, settings, provider, delay_seconds=0, sleep_fn=sleeps.append)
    assert provider.calls == 3
    assert sleeps == [30, 60]
    assert results[0].error is None
    assert results[0].passed is True


def test_run_suite_stops_after_three_retries_on_llm_unavailable(settings):
    ensure_catalog(settings.database_path, DATA_DIR)
    sleeps: list[float] = []
    provider = FlakyUnavailableProvider(failures_before_ok=10)
    intent = [load_intents()[3]]
    results = run_suite(intent, settings, provider, delay_seconds=0, sleep_fn=sleeps.append)
    assert RETRY_BACKOFF_SECONDS == (30, 60, 90)
    assert provider.calls == 4  # initial attempt + 3 retries
    assert sleeps == [30, 60, 90]
    assert results[0].error == "llm_unavailable"
    assert results[0].passed is False


def test_run_suite_does_not_retry_other_errors(settings):
    ensure_catalog(settings.database_path, DATA_DIR)
    sleeps: list[float] = []
    provider = ValueErrorProvider()
    intent = [load_intents()[3]]
    results = run_suite(intent, settings, provider, delay_seconds=0, sleep_fn=sleeps.append)
    assert provider.calls == 1
    assert sleeps == []
    assert results[0].error == "exception:ValueError"
    assert results[0].passed is False
