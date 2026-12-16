# free signals: https://194-242-56-10.sslip.io/m/gh
"""High-level batch verification for user trade logs and bundled cross-language suites."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ._resources import load_case_suite
from ._types import CheckResult, SuiteReport
from .book import OrderBookVerifier, check_book_scenario
from .clocks import check_clock_causality
from .fees import check_fee
from .identity import check_keyset_query, resolve_outcome_asset
from .inputs import load_rows
from .settlement import check_settlement


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.strip().lower() in {"1", "true", "yes", "maker"}
    return bool(val)


def check_trades(
    source: str | Path | Iterable[Mapping[str, Any]],
    *,
    column_map: str | Path | Mapping[str, str] | None = None,
    book_events: list[dict[str, Any]] | None = None,
    requested_latency_ms: int | None = 205,
    default_order_type: str = "FAK",
) -> SuiteReport:
    """Run all applicable correctness checks (fees, identity, clocks, settlement, L2 depth) on rows.

    Never fabricates missing historical order-book data: if sub-second execution verification
    is requested (`requested_latency_ms` set) without millisecond `book_events`, reports an
    explicit `UNKNOWN` finding rather than inferring fillability from trade prints.
    """
    rows = load_rows(source, column_map=column_map)
    results: list[CheckResult] = []

    verifier: OrderBookVerifier | None = None
    if book_events is not None:
        verifier = OrderBookVerifier()
        for ev in book_events:
            err = verifier.apply_event(ev)
            if err is not None:
                results.append(err)

    has_subsecond_book = book_events is not None
    missing_l2_reported = False

    for idx, r in enumerate(rows, start=1):
        row_id = str(r.get("trade_id", f"row-{idx}"))

        # 1. Fee verification
        if all(k in r for k in ("shares", "price", "claimed_fee", "trade_time")):
            f_res = check_fee(
                shares=r["shares"],
                price=r["price"],
                claimed_fee=r["claimed_fee"],
                trade_time=r["trade_time"],
                category=str(r.get("category", "crypto_updown_short")),
                asset=str(r["asset"]) if "asset" in r else "BTC",
                period=str(r["period"]) if "period" in r else "5m",
                is_maker=_parse_bool(r.get("is_maker", False)),
                raw_clob_base_fee=int(r["raw_clob_base_fee"]) if "raw_clob_base_fee" in r else None,
            )
            results.append(
                CheckResult(
                    status=f_res.status,
                    code=f_res.code,
                    summary=f"[{row_id}] {f_res.summary}",
                    details={"row_id": row_id, **f_res.details},
                )
            )

        # 2. Protocol V1/V2 outcome-token pairing verification
        if "outcomes" in r and "target_outcome" in r and ("clob_token_ids" in r or "position_ids" in r):
            id_res = resolve_outcome_asset(
                version=str(r["version"]) if "version" in r else "v1",
                outcomes=r["outcomes"],
                clob_token_ids=r.get("clob_token_ids"),
                position_ids=r.get("position_ids"),
                target_outcome=str(r["target_outcome"]),
                claimed_asset_id=str(r["token_id"]) if "token_id" in r else None,
            )
            results.append(
                CheckResult(
                    status=id_res.status,
                    code=id_res.code,
                    summary=f"[{row_id}] {id_res.summary}",
                    details={"row_id": row_id, **id_res.details},
                )
            )

        # 3. Clock causality verification
        if "decision_ts_ns" in r:
            default_clock_src = (
                "OBSERVED"
                if ("recv_ts_ns" in r or "available_ts_ns" in r)
                else ("BUCKET_LABEL" if "bucket_start_ns" in r else "UNKNOWN")
            )
            c_res = check_clock_causality(
                decision_ts_ns=int(r["decision_ts_ns"]),
                clock_source=str(r.get("clock_source", default_clock_src)),
                exchange_ts_ms=int(r["exchange_ts_ms"]) if "exchange_ts_ms" in r else None,
                recv_ts_ns=int(r["recv_ts_ns"]) if "recv_ts_ns" in r else None,
                available_ts_ns=int(r["available_ts_ns"]) if "available_ts_ns" in r else None,
                bucket_start_ns=int(r["bucket_start_ns"]) if "bucket_start_ns" in r else None,
                bucket_width_ns=int(r["bucket_width_ns"]) if "bucket_width_ns" in r else None,
                close_ts_ms=int(r["close_ts_ms"]) if "close_ts_ms" in r else None,
                resolved_ts_ms=int(r["resolved_ts_ms"]) if "resolved_ts_ms" in r else None,
                uses_settlement_label=_parse_bool(r.get("uses_settlement_label", False)),
                is_post_resolution_snapshot=_parse_bool(r.get("is_post_resolution_snapshot", False)),
            )
            results.append(
                CheckResult(
                    status=c_res.status,
                    code=c_res.code,
                    summary=f"[{row_id}] {c_res.summary}",
                    details={"row_id": row_id, **c_res.details},
                )
            )

        # 4. Settlement regime & Spot-vs-TWAP flip verification
        if "trade_time" in r and any(
            k in r for k in ("claimed_winner", "claimed_formula", "claimed_window_seconds")
        ):
            s_res = check_settlement(
                open_time=r["trade_time"],
                domain="crypto_updown",
                period=str(r.get("period", "5m")),
                price_to_beat=str(r["price_to_beat"]) if "price_to_beat" in r else None,
                close_spot=str(r["close_spot"]) if "close_spot" in r else None,
                official_settlement_price=(
                    str(r["official_settlement_price"]) if "official_settlement_price" in r else None
                ),
                claimed_formula=str(r["claimed_formula"]) if "claimed_formula" in r else None,
                claimed_window_seconds=(
                    int(r["claimed_window_seconds"]) if "claimed_window_seconds" in r else None
                ),
                claimed_winner=str(r["claimed_winner"]) if "claimed_winner" in r else None,
            )
            results.append(
                CheckResult(
                    status=s_res.status,
                    code=s_res.code,
                    summary=f"[{row_id}] {s_res.summary}",
                    details={"row_id": row_id, **s_res.details},
                )
            )

        # 5. L2 order-book depth & latency feasibility check
        if verifier is not None and all(k in r for k in ("token_id", "side", "shares")):
            b_res, _ = verifier.execute_order(
                order_id=row_id,
                token_id=str(r["token_id"]),
                side=str(r["side"]),
                shares=r["shares"],
                limit_price=r.get("price"),
                order_type=default_order_type,
            )
            results.append(
                CheckResult(
                    status=b_res.status,
                    code=b_res.code,
                    summary=f"[{row_id}] {b_res.summary}",
                    details={"row_id": row_id, **b_res.details},
                )
            )
        elif requested_latency_ms is not None and not has_subsecond_book and not missing_l2_reported:
            missing_l2_reported = True
            results.append(
                CheckResult(
                    status="UNKNOWN",
                    code="MISSING_MILLISECOND_L2_BOOK",
                    summary=(
                        f"Execution feasibility at +{requested_latency_ms}ms cannot be verified from trade "
                        "rows or 1s snapshots alone; supply millisecond L2 book events (--book-events)."
                    ),
                    details={"requested_latency_ms": requested_latency_ms, "rows_evaluated": len(rows)},
                )
            )

    if not results:
        results.append(
            CheckResult(
                status="UNKNOWN",
                code="NO_CHECKABLE_COLUMNS",
                summary="Input contained no recognized fee, identity, clock, settlement, or order columns; pass --map.",
                details={"rows_read": len(rows)},
            )
        )

    return SuiteReport(
        title="Polymarket Backtest Verification Report",
        results=tuple(results),
        metadata={"rows_read": len(rows), "has_book_events": has_subsecond_book},
    )


def run_builtin_cases() -> SuiteReport:
    """Execute all bundled cross-language JSON test vectors against the reference Python modules."""
    outcomes: list[CheckResult] = []

    for c in load_case_suite("fees")["cases"]:
        inp, exp = c["input"], c["expected"]
        actual = check_fee(
            shares=inp["shares"],
            price=inp["price"],
            claimed_fee=inp["claimed_fee"],
            trade_time=inp["trade_time"],
            category=inp["category"],
            asset=inp.get("asset"),
            period=inp.get("period"),
            is_maker=bool(inp.get("is_maker", False)),
            raw_clob_base_fee=inp.get("raw_clob_base_fee"),
        )
        ok = (
            actual.status == exp["status"]
            and actual.details.get("expected_fee") == exp.get("expected_fee")
            and (exp.get("code") is None or actual.code == exp["code"])
        )
        outcomes.append(
            CheckResult(
                status="PASS" if ok else "FAIL",
                code=c["id"],
                summary=f"{c['id']}: expected {exp['status']}, got {actual.status} ({actual.code})",
                details={"case_id": c["id"], "expected": exp, "actual": actual.to_dict()},
            )
        )

    for c in load_case_suite("identity")["cases"]:
        inp, exp = c["input"], c["expected"]
        if "endpoint" in inp:
            actual = check_keyset_query(inp["endpoint"], inp.get("query_params"), as_of=inp["as_of"])
        else:
            actual = resolve_outcome_asset(
                version=inp.get("version"),
                outcomes=inp.get("outcomes"),
                clob_token_ids=inp.get("clobTokenIds"),
                position_ids=inp.get("positionIds"),
                target_outcome=inp["target_outcome"],
                claimed_asset_id=inp.get("claimed_asset_id"),
            )
        ok = (
            actual.status == exp["status"]
            and actual.details.get("resolved_asset_id") == exp.get("resolved_asset_id")
            and (exp.get("code") is None or actual.code == exp["code"])
        )
        outcomes.append(
            CheckResult(
                status="PASS" if ok else "FAIL",
                code=c["id"],
                summary=f"{c['id']}: expected {exp['status']}, got {actual.status} ({actual.code})",
                details={"case_id": c["id"], "expected": exp, "actual": actual.to_dict()},
            )
        )

    for c in load_case_suite("settlement")["cases"]:
        inp, exp = c["input"], c["expected"]
        actual = check_settlement(
            open_time=inp["open_time"],
            domain=inp["domain"],
            period=inp["period"],
            price_to_beat=inp.get("price_to_beat"),
            close_spot=inp.get("close_spot"),
            official_settlement_price=inp.get("official_settlement_price"),
            claimed_formula=inp.get("claimed_formula"),
            claimed_window_seconds=inp.get("claimed_window_seconds"),
            claimed_winner=inp.get("claimed_winner"),
        )
        ok = (
            actual.status == exp["status"]
            and actual.details.get("expected_window_seconds") == exp.get("expected_window_seconds")
            and (exp.get("expected_winner") is None or actual.details.get("expected_winner") == exp["expected_winner"])
            and (exp.get("code") is None or actual.code == exp["code"])
        )
        outcomes.append(
            CheckResult(
                status="PASS" if ok else "FAIL",
                code=c["id"],
                summary=f"{c['id']}: expected {exp['status']}, got {actual.status} ({actual.code})",
                details={"case_id": c["id"], "expected": exp, "actual": actual.to_dict()},
            )
        )

    for c in load_case_suite("clocks")["cases"]:
        inp, exp = c["input"], c["expected"]
        actual = check_clock_causality(
            decision_ts_ns=inp["decision_ts_ns"],
            clock_source=inp.get("clock_source", "OBSERVED"),
            exchange_ts_ms=inp.get("exchange_ts_ms"),
            recv_ts_ns=inp.get("recv_ts_ns"),
            bucket_start_ns=inp.get("bucket_start_ns"),
            bucket_width_ns=inp.get("bucket_width_ns"),
            close_ts_ms=inp.get("close_ts_ms"),
            resolved_ts_ms=inp.get("resolved_ts_ms"),
            uses_settlement_label=bool(inp.get("uses_settlement_label", False)),
            is_post_resolution_snapshot=bool(inp.get("is_post_resolution_snapshot", False)),
            requested_latency_ms=inp.get("requested_latency_ms"),
        )
        ok = actual.status == exp["status"] and (exp.get("code") is None or actual.code == exp["code"])
        outcomes.append(
            CheckResult(
                status="PASS" if ok else "FAIL",
                code=c["id"],
                summary=f"{c['id']}: expected {exp['status']}, got {actual.status} ({actual.code})",
                details={"case_id": c["id"], "expected": exp, "actual": actual.to_dict()},
            )
        )

    for c in load_case_suite("book")["cases"]:
        inp, exp = c["input"], c["expected"]
        actual, fills = check_book_scenario(
            events=inp["events"],
            orders=inp["orders"],
            tick_size=inp["tick_size"],
            fee_rate=inp["fee_rate"],
        )
        ok = actual.status == exp["status"] and (exp.get("code") is None or actual.code == exp["code"])
        if ok and "fills" in exp:
            got_fills = [f.to_dict() for f in fills]
            for g, e in zip(got_fills, exp["fills"], strict=True):
                for key in ("order_id", "filled_shares", "unfilled_shares", "vwap", "fee_usdc"):
                    if g[key] != e[key]:
                        ok = False
        outcomes.append(
            CheckResult(
                status="PASS" if ok else "FAIL",
                code=c["id"],
                summary=f"{c['id']}: expected {exp['status']}, got {actual.status} ({actual.code})",
                details={"case_id": c["id"], "expected": exp, "actual": actual.to_dict()},
            )
        )

    return SuiteReport(
        title="Bundled Cross-Language Test Vector Suite",
        results=tuple(outcomes),
        metadata={"total_vectors": len(outcomes)},
    )
