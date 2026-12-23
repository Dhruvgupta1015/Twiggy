"""Request and response validation models for the HTTP API."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalise_allergens(values: list[str]) -> list[str]:
    cleaned: list[str] = []
    for raw in values:
        value = raw.strip().lower().replace(" ", "_")
        if not value:
            continue
        if len(value) > 30 or not re.fullmatch(r"[a-z_]+", value):
            raise ValueError(f"invalid allergen name: {raw!r}")
        if value not in cleaned:
            cleaned.append(value)
    return cleaned


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SignupIn(_Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=128)
    name: str | None = Field(default=None, max_length=100)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip().lower()
        if not _EMAIL_RE.match(value):
            raise ValueError("invalid email address")
        return value


class LoginIn(_Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return value.strip().lower()


class ProfileIn(_Strict):
    address: str | None = Field(default=None, max_length=300)
    city: str | None = Field(default=None, max_length=60)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=20)
    default_budget: int = Field(ge=0, le=1_000_000)

    @field_validator("allergens")
    @classmethod
    def _allergens(cls, value: list[str]) -> list[str]:
        return _normalise_allergens(value)


class EvalTokenIn(_Strict):
    diet: Diet
    allergens: list[str] = Field(default_factory=list, max_length=20)
    city: str = Field(min_length=1, max_length=60)
    budget: int = Field(ge=0, le=1_000_000)

    @field_validator("allergens")
    @classmethod
    def _allergens(cls, value: list[str]) -> list[str]:
        return _normalise_allergens(value)


class ChatIn(_Strict):
    conversation_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    message: str = Field(min_length=1, max_length=2000)


class CartItemIn(_Strict):
    dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int = Field(ge=0, le=20)
    replace_restaurant: bool = False


class PreviewOrderIn(_Strict):
    acknowledge_over_budget: bool = False
    confirm_high_value: bool = False


class PlaceOrderIn(_Strict):
    confirmation_id: str = Field(min_length=8, max_length=64)
