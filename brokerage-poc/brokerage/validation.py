"""Validation for the local demo's JSON actions."""

from __future__ import annotations

import math
import re

from .fixtures import CLIENTS
from .storage import PREFIXES

ACTORS = {"operator": "Operator", "reviewer": "Reviewer", "executive": "Executive"}


class RequestError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def permit(actor: str, *roles: str) -> None:
    if actor not in roles:
        allowed = " or ".join(ACTORS[role] for role in roles)
        raise RequestError(f"Switch to the {allowed} demo role for this action.", 403)


def clean_text(value, name: str, *, limit: int = 500, required: bool = True) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        raise RequestError(f"{name} must be text.")
    value = value.strip()
    if required and not value:
        raise RequestError(f"Enter {name.lower()}.")
    if len(value) > limit:
        raise RequestError(f"{name} must be at most {limit} characters.")
    return value


def choice(data: dict, field: str, allowed) -> str:
    value = clean_text(data.get(field), field.replace("_", " "), limit=80).lower()
    value = value.replace("-", "_").replace(" ", "_")
    if value not in allowed:
        raise RequestError(f"Choose a valid {field.replace('_', ' ')}.")
    return value


def number(value, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise RequestError(f"{name} must be a number.")
    try:
        result = float(value)
    except (ValueError, OverflowError):
        raise RequestError(f"{name} must be a number.") from None
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise RequestError(f"{name} must be between {minimum:g} and {maximum:g}.")
    rounded = round(result, 2)
    if abs(result - rounded) > 1e-8:
        raise RequestError(f"{name} accepts up to two decimal places.")
    return rounded


def client_id(data: dict) -> str:
    value = clean_text(data.get("client_id"), "Client", limit=30).upper()
    if value not in CLIENTS:
        raise RequestError("Select a demo client.")
    return value


def record_number(table: str, reference: str) -> int:
    prefix = PREFIXES[table]
    match = re.fullmatch(rf"(?:{prefix}-)?([0-9]{{1,12}})", reference, re.IGNORECASE)
    if match is None or int(match[1]) < 1:
        raise RequestError("Record not found.", 404)
    return int(match[1])


def record(database, table: str, reference: str):
    row = database.execute(f"SELECT * FROM {table} WHERE id = ?", (record_number(table, reference),)).fetchone()
    if row is None:
        raise RequestError("Record not found.", 404)
    return row
