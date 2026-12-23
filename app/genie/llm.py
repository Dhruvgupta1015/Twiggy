"""LLM provider abstraction and the Gemini implementation.

The agent talks to a provider through two methods (generate) and nothing else. This keeps
the agent testable with a scripted provider. The Gemini provider is the only code path
that calls an external model.

History items use the store format: user_text, assistant_text, tool_call, tool_result.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from typing import Any, Protocol


class LLMUnavailable(RuntimeError):
    """Raised when the model cannot be reached. The message never contains credentials."""


@dataclass
class ToolCall:
    name: str
    args: dict[str, Any]
    signature: str | None = None  # base64 thought signature, echoed back on later calls


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


class LLMProvider(Protocol):
    def generate(self, system: str, history: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse: ...


def clean_schema(node: Any) -> Any:
    """Remove JSON-schema keys that model providers do not need."""
    if isinstance(node, dict):
        return {
            key: clean_schema(value)
            for key, value in node.items()
            if key not in {"title", "additionalProperties", "default"}
        }
    if isinstance(node, list):
        return [clean_schema(item) for item in node]
    return node


class GeminiProvider:
    def __init__(self, api_key: str, model: str) -> None:
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self._model = model

    def _contents(self, history: list[dict[str, Any]]) -> list[Any]:
        from google.genai import types

        contents: list[Any] = []
        for item in history:
            kind = item["kind"]
            if kind == "user_text":
                contents.append(types.Content(role="user", parts=[types.Part(text=item["text"])]))
            elif kind == "assistant_text":
                contents.append(types.Content(role="model", parts=[types.Part(text=item["text"])]))
            elif kind == "tool_call":
                part_kwargs: dict[str, Any] = {
                    "function_call": types.FunctionCall(name=item["name"], args=item["args"]),
                }
                if item.get("signature"):
                    part_kwargs["thought_signature"] = base64.b64decode(item["signature"])
                contents.append(types.Content(role="model", parts=[types.Part(**part_kwargs)]))
            elif kind == "tool_result":
                contents.append(
                    types.Content(
                        role="user",
                        parts=[
                            types.Part(
                                function_response=types.FunctionResponse(
                                    name=item["name"], response={"result": item["result"]}
                                )
                            )
                        ],
                    )
                )
        return contents

    def generate(self, system: str, history: list[dict[str, Any]], tools: list[dict[str, Any]]) -> LLMResponse:
        from google.genai import types

        declarations = [
            types.FunctionDeclaration(
                name=tool["name"],
                description=tool["description"],
                parameters_json_schema=tool["parameters"],
            )
            for tool in tools
        ]
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=[types.Tool(function_declarations=declarations)],
            temperature=0,
            max_output_tokens=1024,
        )
        try:
            response = self._client.models.generate_content(
                model=self._model, contents=self._contents(history), config=config
            )
        except Exception as exc:  # the SDK error text can echo request details, so it is not forwarded
            raise LLMUnavailable("the language model request failed") from exc

        result = LLMResponse()
        candidates = response.candidates or []
        parts = (candidates[0].content.parts or []) if candidates and candidates[0].content else []
        for part in parts:
            if part.function_call:
                signature = None
                if part.thought_signature:
                    signature = base64.b64encode(part.thought_signature).decode("ascii")
                result.tool_calls.append(
                    ToolCall(
                        name=part.function_call.name,
                        args=dict(part.function_call.args or {}),
                        signature=signature,
                    )
                )
            elif part.text and not part.thought:
                result.text += part.text
        usage = response.usage_metadata
        if usage is not None:
            result.input_tokens = usage.prompt_token_count or 0
            result.output_tokens = usage.candidates_token_count or 0
        return result
