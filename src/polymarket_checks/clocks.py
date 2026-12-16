# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Six-clock point-in-time causality checks.

Separates six distinct timestamps that backtests frequently conflate:
  1. exchange_ts_ms   : upstream matching engine or block timestamp
  2. recv_ts_ns       : physical capture receipt clock on raw event streams
  3. bucket_start_ns  : aggregation bar/snapshot interval open label (e.g. ts_s * 1e9)
  4. available_ts_ns  : earliest causal time the observation could be known
  5. decision_ts_ns   : strategy signal / order formation timestamp
  6. resolved_ts_ms   : timestamp when final settlement label became publicly known
"""

from __future__ import annotations

from ._types import CheckResult

VALID_CLOCK_SOURCES = frozenset({"OBSERVED", "BUCKET_LABEL", "DERIVED_BOUND", "UNKNOWN"})
# Allow up to 5ms minor NTP jitter before flagging exchange_ts > recv_ts as a disguised bucket label.
CLOCK_SKEW_TOLERANCE_NS = 5_000_000


def check_clock_causality(
    *,
    decision_ts_ns: int,
    clock_source: str = "OBSERVED",
    exchange_ts_ms: int | None = None,
    recv_ts_ns: int | None = None,
    bucket_start_ns: int | None = None,
    bucket_width_ns: int | None = None,
    available_ts_ns: int | None = None,
    close_ts_ms: int | None = None,
    resolved_ts_ms: int | None = None,
    uses_settlement_label: bool = False,
    is_post_resolution_snapshot: bool = False,
    requested_latency_ms: int | None = None,
) -> CheckResult:
    """Audit a single feature/book observation against the strategy decision clock."""
    src = clock_source.strip().upper()
    if src not in VALID_CLOCK_SOURCES:
        raise ValueError(f"Unsupported clock_source {clock_source!r}; expected one of { sorted(VALID_CLOCK_SOURCES) }")

    if is_post_resolution_snapshot and (close_ts_ms is None or decision_ts_ns < close_ts_ms * 1_000_000):
        return CheckResult(
            status="FAIL",
            code="POST_RESOLUTION_SNAPSHOT_LEAK",
            summary="Post-resolution snapshot (e.g. Gamma outcomePrices=['1','0']) used as an in-play feature.",
            details={"decision_ts_ns": decision_ts_ns},
        )

    if uses_settlement_label:
        if resolved_ts_ms is None or decision_ts_ns < resolved_ts_ms * 1_000_000:
            return CheckResult(
                status="FAIL",
                code="PREMATURE_RESOLUTION_LABEL",
                summary="Settlement outcome read before resolved_ts_ms (close_ts_ms is not final resolution).",
                details={"decision_ts_ns": decision_ts_ns, "resolved_ts_ms": resolved_ts_ms},
            )

    # Detect 1s bucket labels disguised as physical receipt timestamps (e.g., recv_ts_ns == ts_s*1e9
    # while exchange_ts_ms inside that row is ts_s*1000 + 998ms).
    if recv_ts_ns is not None and exchange_ts_ms is not None:
        exch_ns = exchange_ts_ms * 1_000_000
        if exch_ns > recv_ts_ns + CLOCK_SKEW_TOLERANCE_NS:
            leak_ms = (exch_ns - decision_ts_ns) / 1e6
            return CheckResult(
                status="FAIL",
                code="BUCKET_LABEL_LOOKAHEAD",
                summary=(
                    f"exchange_ts_ms ({exchange_ts_ms}) is {(exch_ns - recv_ts_ns)/1e6:.1f}ms after recv_ts_ns; "
                    f"recv_ts_ns acts as a bucket start label (leaks {leak_ms:+.1f}ms vs decision)."
                ),
                details={
                    "exchange_ts_ms": exchange_ts_ms,
                    "recv_ts_ns": recv_ts_ns,
                    "decision_ts_ns": decision_ts_ns,
                },
            )

    if src == "BUCKET_LABEL":
        if bucket_start_ns is None or bucket_width_ns is None or bucket_width_ns <= 0:
            return CheckResult(
                status="UNKNOWN",
                code="MISSING_BUCKET_BOUNDS",
                summary="BUCKET_LABEL observation requires bucket_start_ns and positive bucket_width_ns.",
                details={"decision_ts_ns": decision_ts_ns},
            )
        bucket_close_ns = bucket_start_ns + bucket_width_ns
        if bucket_close_ns > decision_ts_ns:
            leak_ms = (bucket_close_ns - decision_ts_ns) / 1e6
            return CheckResult(
                status="FAIL",
                code="UNCLOSED_BUCKET_LOOKAHEAD",
                summary=(
                    f"Unclosed {bucket_width_ns // 1_000_000}ms bar/snapshot read {leak_ms:.1f}ms "
                    "before bucket completion."
                ),
                details={
                    "bucket_close_ns": bucket_close_ns,
                    "decision_ts_ns": decision_ts_ns,
                    "lookahead_ms": round(leak_ms, 3),
                },
            )
        if requested_latency_ms is not None and requested_latency_ms * 1_000_000 < bucket_width_ns:
            return CheckResult(
                status="UNKNOWN",
                code="INSUFFICIENT_CLOCK_PRECISION",
                summary=(
                    f"Cannot verify +{requested_latency_ms}ms execution on "
                    f"{bucket_width_ns // 1_000_000}ms bucket snapshots; millisecond L2 deltas required."
                ),
                details={"requested_latency_ms": requested_latency_ms, "bucket_width_ns": bucket_width_ns},
            )
        return CheckResult(
            status="PASS",
            code="CLOCK_OK",
            summary="Completed bucket observation is causally prior to decision_ts_ns.",
            details={"available_ts_ns": bucket_close_ns, "decision_ts_ns": decision_ts_ns},
        )

    eff_avail_ns = available_ts_ns if available_ts_ns is not None else recv_ts_ns
    if src == "UNKNOWN" or eff_avail_ns is None:
        return CheckResult(
            status="UNKNOWN",
            code="MISSING_AVAILABLE_CLOCK",
            summary="No physical recv_ts_ns or available_ts_ns bound supplied; causality cannot be proven.",
            details={"exchange_ts_ms": exchange_ts_ms, "decision_ts_ns": decision_ts_ns},
        )

    if eff_avail_ns > decision_ts_ns:
        leak_ms = (eff_avail_ns - decision_ts_ns) / 1e6
        return CheckResult(
            status="FAIL",
            code="FUTURE_RECEIPT_LEAK",
            summary=f"Observation arrived {leak_ms:.3f}ms after decision_ts_ns.",
            details={
                "available_ts_ns": eff_avail_ns,
                "decision_ts_ns": decision_ts_ns,
                "lookahead_ms": round(leak_ms, 3),
            },
        )

    return CheckResult(
        status="PASS",
        code="CLOCK_OK",
        summary="Observation arrived at or before decision_ts_ns.",
        details={"available_ts_ns": eff_avail_ns, "decision_ts_ns": decision_ts_ns},
    )
