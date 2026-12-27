"""Thin HTTP REST routes for shared group orders.

Every route resolves the bearer token via `app.api.current_user_id` and delegates
directly to `app.services.groups` with zero duplicated business logic.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from app.api import current_user_id, get_conn, get_settings_dep
from app.config import Settings
from app.services import groups as group_service

router = APIRouter(prefix="/api/groups", tags=["groups"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class JoinGroupIn(_Strict):
    invite_code: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class GroupItemIn(_Strict):
    dish_id: str = Field(pattern=r"^D\d{4}$")
    quantity: int = Field(ge=0, le=20)
    replace_restaurant: bool = False


class GroupPreviewIn(_Strict):
    acknowledge_over_budget: bool = False
    confirm_high_value: bool = False


class GroupPlaceIn(_Strict):
    confirmation_id: str = Field(min_length=8, max_length=64)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_group(
    user_id: str = Depends(current_user_id),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return group_service.create_group(conn, user_id, _now())


@router.post("/join")
def join_group(
    body: JoinGroupIn,
    user_id: str = Depends(current_user_id),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return group_service.join_group(conn, user_id, body.invite_code, _now())


@router.get("/{group_id}")
def get_group(
    group_id: str,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return group_service.group_view_cart(conn, user_id, group_id, settings.travel_speed_kmph)


@router.post("/{group_id}/leave")
def leave_group(
    group_id: str,
    user_id: str = Depends(current_user_id),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return group_service.leave_group(conn, user_id, group_id, _now())


@router.post("/{group_id}/items")
def add_group_item(
    group_id: str,
    body: GroupItemIn,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return group_service.group_add_to_cart(
        conn,
        user_id,
        group_id,
        settings.travel_speed_kmph,
        dish_id=body.dish_id,
        quantity=body.quantity,
        replace_restaurant=body.replace_restaurant,
        now=_now(),
    )


@router.post("/{group_id}/preview")
def preview_group(
    group_id: str,
    body: GroupPreviewIn,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return group_service.group_preview_order(
        conn,
        user_id,
        group_id,
        settings.travel_speed_kmph,
        high_value_threshold=settings.high_value_threshold,
        ttl_seconds=settings.confirmation_ttl_seconds,
        now=_now(),
        acknowledge_over_budget=body.acknowledge_over_budget,
        confirm_high_value=body.confirm_high_value,
    )


@router.post("/{group_id}/place", status_code=status.HTTP_201_CREATED)
def place_group(
    group_id: str,
    body: GroupPlaceIn,
    user_id: str = Depends(current_user_id),
    settings: Settings = Depends(get_settings_dep),
    conn: Any = Depends(get_conn),
) -> dict[str, Any]:
    return group_service.group_place_order(
        conn,
        user_id,
        group_id,
        settings.travel_speed_kmph,
        settings.sim_speed,
        confirmation_id=body.confirmation_id,
        now=_now(),
    )
