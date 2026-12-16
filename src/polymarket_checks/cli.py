# free signals: https://194-242-56-10.sslip.io/m/gh
"""Zero-dependency CLI for Polymarket backtest correctness verification (`demo` and `check`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ._resources import load_case_suite
from .checks import check_trades, run_builtin_cases


def _cmd_demo(as_json: bool) -> int:
    summary = load_case_suite("demo_summary")
    suite = run_builtin_cases()
    if suite.has_failures:
        print("Internal test vector regression failed.", file=sys.stderr)
        return 1

    if as_json:
        print(json.dumps({"demo": summary, "vector_suite": {"total": len(suite.results), "counts": suite.counts}}, indent=2))
        return 0

    fc = summary["fee_case"]
    cc = summary["clock_case"]
    sc = summary["settlement_case"]
    ec = summary["execution_case"]

    print("Polymarket Checks · offline verification demo (0 network calls, 0 account required)")
    print("=" * 78)
    print(
        f"[FAIL] Historical fee drift ({fc['market_date']} · {fc['market_kind']}, {fc['shares']} sh @ ${fc['price']})\n"
        f"       Historical rule (rate={fc['historical_rate']}) -> ${fc['historical_fee_usdc']} USDC\n"
        f"       Today's Gamma API (rate={fc['current_gamma_rate']}) -> ${fc['current_metadata_fee_usdc']} USDC "
        f"(understated by {fc['understatement_pct']}%, verified across {fc['verified_fills_sampled']} fills)"
    )
    print("-" * 78)
    print(
        f"[FAIL] 1s bucket label look-ahead ({cc['sample_date']} · {cc['rows_checked']:,} snapshots)\n"
        f"       Decision clock {cc['decision_clock']} matched 1s bucket whose exchange_ts_ms closed at "
        f"{cc['matched_snapshot_exchange_clock']} (+{cc['median_lookahead_ms']}ms future book peek)"
    )
    print("-" * 78)
    print(
        f"[FAIL] Spot close vs Chainlink 60s TWAP settlement ({sc['sample_date']})\n"
        f"       {sc['spot_vs_twap60_flips']} / {sc['comparable_rounds']} rounds ({sc['flip_pct']}%) differ "
        f"from spot close ({sc['narrow_5bps_flips']}/{sc['narrow_5bps_rounds']} = {sc['narrow_5bps_flip_pct']}% within <=5 bps)"
    )
    print("-" * 78)
    print(
        f"[INFO] Millisecond L2 execution drag ({ec['markets']} markets · {ec['book_deltas']:,} deltas · "
        f"paired n={ec['paired_comparable_signals']}/{ec['triggered_signals']}, ${ec['notional_usd']} order)\n"
        f"       +{ec['horizon_s']}s markout: Last trade (no fee) {ec['last_trade_no_fee_cents']}c/sh -> "
        + " · ".join(
            f"{row['latency_ms']}ms {row['walk_500_net_cents']}c/sh"
            for row in ec["scenarios"]
            if row["latency_ms"] in (0, 205, 1000)
        )
    )
    print("-" * 78)
    print(
        f"[PASS] Self-verified {len(suite.results)}/{len(suite.results)} bundled cross-language test vectors.\n"
        "Next:  polymarket-checks check <your_trades.csv|signals.jsonl> [--map columns.toml]"
    )
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    book_events = None
    if args.book_events is not None:
        bp = Path(args.book_events)
        if bp.suffix.lower() in {".jsonl", ".ndjson"}:
            book_events = [json.loads(ln) for ln in bp.read_text(encoding="utf-8").splitlines() if ln.strip()]
        else:
            payload = json.loads(bp.read_text(encoding="utf-8"))
            book_events = payload["events"] if isinstance(payload, dict) and "events" in payload else list(payload)

    latency = None if args.latency_ms < 0 else args.latency_ms
    report = check_trades(
        args.input,
        column_map=args.map,
        book_events=book_events,
        requested_latency_ms=latency,
        default_order_type=args.order_type,
    )

    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        c = report.counts
        print(
            f"{report.title} · rows={report.metadata.get('rows_read', 0)} · "
            f"PASS={c['PASS']} FAIL={c['FAIL']} WARN={c['WARN']} UNKNOWN={c['UNKNOWN']}"
        )
        print("-" * 78)
        for res in report.results:
            print(f"[{res.status:<7}] {res.code}: {res.summary}")

    return 1 if report.has_failures else 0


def _cmd_selftest(as_json: bool) -> int:
    suite = run_builtin_cases()
    if as_json:
        print(json.dumps(suite.to_dict(), indent=2))
    else:
        c = suite.counts
        print(f"{suite.title}: {c['PASS']}/{len(suite.results)} passed (FAIL={c['FAIL']})")
        for r in suite.results:
            if r.status != "PASS":
                print(f"  [FAIL] {r.summary}")
    return 1 if suite.has_failures else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="polymarket-checks",
        description="Offline correctness checks for Polymarket backtests (fees, V1/V2 identity, TWAP settlement, clocks, L2 depth).",
    )
    sub = parser.add_subparsers(dest="command")

    p_demo = sub.add_parser("demo", help="Run offline empirical traps and self-verify all bundled test vectors.")
    p_demo.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")

    p_check = sub.add_parser("check", help="Check an existing trade/signal CSV, JSONL, JSON, or Parquet file.")
    p_check.add_argument("input", help="Path to user trade/signal file (.csv, .jsonl, .json, .parquet).")
    p_check.add_argument("--map", default=None, help="Optional TOML column-mapping file.")
    p_check.add_argument("--book-events", default=None, help="Optional JSON/JSONL file of L2 book events.")
    p_check.add_argument(
        "--latency-ms",
        type=int,
        default=205,
        help="Target sub-second execution latency in ms (pass -1 to skip L2 latency check).",
    )
    p_check.add_argument("--order-type", choices=("FAK", "FOK"), default="FAK", help="Execution fill rule.")
    p_check.add_argument("--json", action="store_true", help="Emit machine-readable JSON report.")

    p_self = sub.add_parser("selftest", help="Execute all bundled cross-language JSON test vectors.")
    p_self.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command in (None, "demo"):
        return _cmd_demo(getattr(args, "json", False))
    if args.command == "check":
        return _cmd_check(args)
    if args.command == "selftest":
        return _cmd_selftest(args.json)
    parser.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
