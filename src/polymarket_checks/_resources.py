# free signals: https://194-242-56-10.sslip.io/m/gh
"""Offline resource loading and strict UTC timestamp parsing (standard library only)."""

from __future__ import annotations

import datetime as dt
import importlib.resources
import json
import tomllib
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path
from typing import Any


@lru_cache(maxsize=1)
def load_polymarket_ledger() -> dict[str, Any]:
    """Load the bundled versioned Polymarket TOML rules ledger."""
    pkg = importlib.resources.files("polymarket_checks")
    raw = pkg.joinpath("rules/polymarket.toml").read_bytes()
    return tomllib.loads(raw.decode("utf-8"))


def _cases_dir() -> Path:
    """Locate bundled JSON test cases in both wheel installs and repo checkouts."""
    pkg_dir = Path(__file__).resolve().parent
    bundled = pkg_dir / "_bundled_cases"
    if bundled.is_dir():
        return bundled
    repo_cases = pkg_dir.parents[1] / "cases"
    if repo_cases.is_dir():
        return repo_cases
    raise FileNotFoundError("Bundled test cases directory was not found.")


def load_case_suite(name: str) -> dict[str, Any]:
    """Load a named JSON test vector file (e.g., 'fees', 'identity', 'demo_summary')."""
    filename = name if name.endswith(".json") else f"{name}.json"
    target = _cases_dir() / filename
    return json.loads(target.read_text(encoding="utf-8"))


def parse_utc_timestamp_s(value: str | int | float) -> int:
    """Parse an ISO-8601 UTC string or epoch seconds/milliseconds/nanoseconds into UTC seconds."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        iv = int(value)
        if iv >= 10**17:
            return iv // 1_000_000_000
        if iv >= 10**12:
            return iv // 1_000
        return iv
    if isinstance(value, str):
        s = value.strip()
        if s.isdigit():
            return parse_utc_timestamp_s(int(s))
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        parsed = dt.datetime.fromisoformat(s)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return int(parsed.astimezone(dt.timezone.utc).timestamp())
    raise ValueError(f"Unsupported UTC timestamp representation: {value!r}")


def parse_decimal(value: str | int | Decimal, field_name: str) -> Decimal:
    """Parse a decimal value without binary floating-point conversion drift.

    Passing a binary float directly is rejected so callers convert from exact string
    representations rather than propagating IEEE-754 rounding artifacts.
    """
    if isinstance(value, bool):
        raise ValueError(f"{field_name} cannot be a boolean")
    if isinstance(value, float):
        raise ValueError(f"{field_name} must be passed as str, int, or Decimal (got float {value!r})")
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value).strip())
    except InvalidOperation as exc:
        raise ValueError(f"Invalid decimal for {field_name}: {value!r}") from exc
