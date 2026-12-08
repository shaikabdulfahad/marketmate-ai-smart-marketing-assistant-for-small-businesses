"""Input validation. Every value that reaches the database or the AI prompt passes through here."""
from __future__ import annotations

import math
import re
from datetime import date
from typing import Any

STATUSES = ("draft", "planned", "active", "completed")
CHANNELS = ("Instagram", "Facebook", "WhatsApp", "Email", "In store")
GOALS = ("Drive in-store visits", "Promote a new product", "Increase online orders",
         "Grow repeat purchases", "Build awareness", "Collect inquiries")
CURRENCIES = ("USD", "CAD", "GBP", "EUR", "AUD", "INR")
GENERATE_MODES = ("content", "campaign", "audiences", "offers", "insights")

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
MAX_MONEY = 10_000_000
MAX_COUNT = 1_000_000_000


class ValidationError(ValueError):
    """Raised with a message that is safe to show to the user."""


def _label(key: str) -> str:
    return key.replace("_", " ")


def text(data: dict, key: str, max_len: int = 200, required: bool = False, default: str = "") -> str:
    value = data.get(key, default)
    if value is None:
        value = default
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        raise ValidationError(f"{_label(key).capitalize()} must be text.")
    value = _CONTROL.sub("", str(value)).strip()
    if required and not value:
        raise ValidationError(f"{_label(key).capitalize()} is required.")
    if len(value) > max_len:
        raise ValidationError(f"{_label(key).capitalize()} must be {max_len} characters or fewer.")
    return value


def number(data: dict, key: str, minimum: float = 0, maximum: float = MAX_MONEY,
           default: float = 0, integer: bool = False) -> float | int:
    raw = data.get(key, default)
    if raw in (None, ""):
        raw = default
    if isinstance(raw, bool):
        raise ValidationError(f"{_label(key).capitalize()} must be a number.")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValidationError(f"{_label(key).capitalize()} must be a number.") from None
    if not math.isfinite(value):
        raise ValidationError(f"{_label(key).capitalize()} must be a finite number.")
    if value < minimum or value > maximum:
        raise ValidationError(f"{_label(key).capitalize()} must be between {minimum:g} and {maximum:g}.")
    return int(round(value)) if integer else round(value, 2)


def choice(data: dict, key: str, options: tuple, default: str) -> str:
    value = text(data, key, 60, default=default) or default
    if value not in options:
        raise ValidationError(f"{_label(key).capitalize()} must be one of: {', '.join(options)}.")
    return value


def iso_date(data: dict, key: str) -> date:
    raw = text(data, key, 10, required=True)
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValidationError(f"{_label(key).capitalize()} must be a valid date (YYYY-MM-DD).") from None


def optional_id(data: dict, key: str) -> int | None:
    raw = data.get(key)
    if raw in (None, ""):
        return None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        raise ValidationError(f"{_label(key).capitalize()} is not valid.") from None
    if value < 1:
        raise ValidationError(f"{_label(key).capitalize()} is not valid.")
    return value


def business(data: dict) -> dict[str, Any]:
    return {
        "name": text(data, "name", 80, required=True),
        "category": text(data, "category", 80),
        "location": text(data, "location", 80),
        "description": text(data, "description", 500),
        "goal": text(data, "goal", 120),
        "channels": text(data, "channels", 120),
        "voice": text(data, "voice", 80),
        "monthly_goal": number(data, "monthly_goal", 1, MAX_COUNT, 5000, integer=True),
        "currency": choice(data, "currency", CURRENCIES, "USD"),
    }


def product(data: dict) -> dict[str, Any]:
    return {
        "name": text(data, "name", 80, required=True),
        "category": text(data, "category", 60),
        "description": text(data, "description", 400),
        "price": number(data, "price"),
        "cost": number(data, "cost"),
        "differentiator": text(data, "differentiator", 200),
    }


def campaign(data: dict) -> dict[str, Any]:
    start, end = iso_date(data, "start_date"), iso_date(data, "end_date")
    if end < start:
        raise ValidationError("End date must be on or after the start date.")
    return {
        "name": text(data, "name", 100, required=True),
        "product_id": optional_id(data, "product_id"),
        "goal": choice(data, "goal", GOALS, GOALS[0]),
        "channel": choice(data, "channel", CHANNELS, CHANNELS[0]),
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "audience": text(data, "audience", 200),
        "offer": text(data, "offer", 200),
        "budget": number(data, "budget"),
        "status": choice(data, "status", STATUSES, "planned"),
        "content": text(data, "content", 2200),
        "notes": text(data, "notes", 500),
    }


def results(data: dict) -> dict[str, Any]:
    values = {
        "reach": number(data, "reach", 0, MAX_COUNT, integer=True),
        "clicks": number(data, "clicks", 0, MAX_COUNT, integer=True),
        "orders": number(data, "orders", 0, MAX_COUNT, integer=True),
        "spend": number(data, "spend"),
    }
    if values["clicks"] > values["reach"] > 0:
        raise ValidationError("Clicks cannot be higher than reach.")
    if values["orders"] > values["clicks"] > 0:
        raise ValidationError("Orders cannot be higher than clicks or inquiries.")
    return values


def generate_request(data: dict) -> dict[str, Any]:
    """Only these fields are accepted from the client; everything else is loaded server-side."""
    return {
        "mode": choice(data, "mode", GENERATE_MODES, "content"),
        "product_id": optional_id(data, "product_id"),
        "goal": choice(data, "goal", GOALS, GOALS[4]),
        "channel": choice(data, "channel", CHANNELS, CHANNELS[0]),
        "audience": text(data, "audience", 200, default="nearby customers") or "nearby customers",
        "offer": text(data, "offer", 200),
    }
