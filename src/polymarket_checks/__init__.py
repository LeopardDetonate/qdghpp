# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Offline correctness checks and cross-language test vectors for Polymarket research."""

from ._resources import load_case_suite, load_polymarket_ledger
from ._types import CheckResult, Status, SuiteReport
from .book import OrderBookVerifier, SimulatedFill, check_book_scenario, price_to_units, tick_to_units
from .checks import check_trades, run_builtin_cases
from .clocks import check_clock_causality
from .fees import calc_taker_fee, check_fee, lookup_fee_rule
from .identity import check_keyset_query, resolve_outcome_asset
from .inputs import load_column_map, load_rows
from .settlement import check_settlement, lookup_settlement_rule

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "CheckResult",
    "OrderBookVerifier",
    "SimulatedFill",
    "Status",
    "SuiteReport",
    "calc_taker_fee",
    "check_book_scenario",
    "check_clock_causality",
    "check_fee",
    "check_keyset_query",
    "check_settlement",
    "check_trades",
    "load_case_suite",
    "load_column_map",
    "load_polymarket_ledger",
    "load_rows",
    "lookup_fee_rule",
    "lookup_settlement_rule",
    "price_to_units",
    "resolve_outcome_asset",
    "run_builtin_cases",
    "tick_to_units",
]
