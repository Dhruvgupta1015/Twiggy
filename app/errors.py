"""Domain errors shared by services, HTTP routes and tools.

A ServiceError carries a stable machine-readable code. Tools return it to the
client as a structured error instead of raising, so an LLM or MCP client can
read the reason and recover.
"""

from __future__ import annotations

from typing import Any

HTTP_STATUS_BY_CODE: dict[str, int] = {
    "unauthorized": 401,
    "not_found": 404,
    "dish_not_found": 404,
    "restaurant_not_found": 404,
    "order_not_found": 404,
    "email_taken": 409,
    "cart_has_other_restaurant": 409,
    "confirmation_already_used": 409,
    "cannot_cancel": 409,
    "cart_changed_since_preview": 409,
    "host_cannot_leave": 409,
    "group_dish_blocked": 409,
    "not_host": 403,
    "not_item_owner": 403,
    "rate_limited": 429,
    "llm_not_configured": 503,
}


class ServiceError(Exception):
    def __init__(self, code: str, message: str, **details: Any) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    @property
    def http_status(self) -> int:
        return HTTP_STATUS_BY_CODE.get(self.code, 400)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            payload["details"] = self.details
        return payload
