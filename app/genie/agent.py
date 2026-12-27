"""The Genie agent loop.

Each user message starts a turn. The agent alternates between the LLM and the shared
tools until the LLM answers in text or the step limit is reached. Every step is saved
to the user's chat history and streamed as an event, so the UI can show the tool-call
trace as it happens.

Guardrail enforced here: a confirmation issued in the current turn cannot be used to
place an order in that same turn. The user must reply before an order can be placed.
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime, timezone
from typing import Any

from app.config import Settings
from app.genie import store
from app.genie.llm import LLMProvider, LLMUnavailable, clean_schema
from app.genie.prompts import SYSTEM_PROMPT
from app.tools import TOOL_SPECS, ToolContext, call_tool

FALLBACK_TEXT = "I could not finish that request. Please try again, or rephrase it."
CONTEXT_ERROR_TEXT = "The language model is unavailable right now. Please try again in a moment."


GROUP_ONLY_TOOLS = frozenset({"create_group", "join_group", "leave_group"})


def tool_declarations() -> list[dict[str, Any]]:
    """Expose only the original 8 personal tools (without group_id) to Genie in v1."""
    declarations = []
    for spec in TOOL_SPECS:
        if spec.name in GROUP_ONLY_TOOLS:
            continue
        schema = _clean(spec.args_model.model_json_schema())
        props = schema.get("properties")
        if isinstance(props, dict) and "group_id" in props:
            props.pop("group_id")
            if isinstance(schema.get("required"), list):
                schema["required"] = [r for r in schema["required"] if r != "group_id"]
        declarations.append(
            {
                "name": spec.name,
                "description": spec.description,
                "parameters": schema,
            }
        )
    return declarations


def _clean(node: Any) -> Any:
    return clean_schema(node)


class GenieAgent:
    def __init__(
        self,
        *,
        conn: sqlite3.Connection,
        user_id: str,
        settings: Settings,
        provider: LLMProvider,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._conn = conn
        self._user_id = user_id
        self._settings = settings
        self._provider = provider
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._tools = tool_declarations()
        # Usage counters, read by the evaluation harness.
        self.llm_calls = 0
        self.input_tokens = 0
        self.output_tokens = 0

    def chat(self, conversation_id: str, message: str) -> Iterator[dict[str, Any]]:
        turn_id = str(uuid.uuid4())
        ctx = ToolContext(
            conn=self._conn,
            user_id=self._user_id,
            settings=self._settings,
            clock=self._clock,
            turn_id=turn_id,
        )
        self._save(conversation_id, turn_id, "user_text", {"text": message})
        tool_calls_made = 0

        for _ in range(self._settings.genie_max_steps):
            history = store.load(
                self._conn,
                user_id=self._user_id,
                conversation_id=conversation_id,
                limit=self._settings.genie_history_limit,
            )
            try:
                response = self._provider.generate(SYSTEM_PROMPT, history, self._tools)
            except LLMUnavailable:
                yield {"type": "error", "code": "llm_unavailable", "message": CONTEXT_ERROR_TEXT}
                yield {"type": "done", "turn_id": turn_id, "tool_calls": tool_calls_made}
                return
            self.llm_calls += 1
            self.input_tokens += response.input_tokens
            self.output_tokens += response.output_tokens

            if response.tool_calls:
                for call in response.tool_calls:
                    self._save(
                        conversation_id,
                        turn_id,
                        "tool_call",
                        {"name": call.name, "args": call.args, "signature": call.signature},
                    )
                    yield {"type": "tool_call", "name": call.name, "args": call.args}
                    result = call_tool(ctx, call.name, call.args)
                    tool_calls_made += 1
                    self._save(conversation_id, turn_id, "tool_result", {"name": call.name, "result": result})
                    yield {"type": "tool_result", "name": call.name, "ok": result["ok"], "result": result}
                continue

            text = response.text.strip() or FALLBACK_TEXT
            self._save(conversation_id, turn_id, "assistant_text", {"text": text})
            yield {"type": "message", "text": text}
            yield {"type": "done", "turn_id": turn_id, "tool_calls": tool_calls_made}
            return

        self._save(conversation_id, turn_id, "assistant_text", {"text": FALLBACK_TEXT})
        yield {"type": "message", "text": FALLBACK_TEXT}
        yield {"type": "done", "turn_id": turn_id, "tool_calls": tool_calls_made}

    def _save(self, conversation_id: str, turn_id: str, kind: str, payload: dict[str, Any]) -> None:
        store.save(
            self._conn,
            user_id=self._user_id,
            conversation_id=conversation_id,
            turn_id=turn_id,
            kind=kind,
            payload=payload,
        )
