# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Historical and current Polymarket trading fee verification.

Polymarket's Fee Structure V2 formula charges takers:
    fee_usdc = round(shares * rate * (price * (1 - price)) ** exponent, 5)
Makers pay zero platform trading fee. Gamma API retroactively returns updated category
coefficients on archived pre-2026-11-20 markets, so historical backtests must resolve
fees by trade timestamp against a versioned rule ledger rather than live metadata.
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from ._resources import load_polymarket_ledger, parse_decimal, parse_utc_timestamp_s
from ._types import CheckResult

FEE_QUANT = Decimal("0.00001")
ZERO_FEE = Decimal("0.00000")


def calc_taker_fee(
    shares: str | int | Decimal,
    price: str | int | Decimal,
    rate: str | int | Decimal,
    *,
    exponent: int = 1,
    is_maker: bool = False,
) -> Decimal:
    """Compute exact 5-decimal Polymarket platform fee in USDC."""
    c = parse_decimal(shares, "shares")
    p = parse_decimal(price, "price")
    r = parse_decimal(rate, "rate")
    if c < 0:
        raise ValueError(f"shares must be non-negative (got {c})")
    if p <= 0 or p >= 1:
        raise ValueError(f"price must be strictly inside (0, 1) (got {p})")
    if r < 0:
        raise ValueError(f"rate must be non-negative (got {r})")
    if is_maker or c == 0 or r == 0:
        return ZERO_FEE
    raw = c * r * ((p * (Decimal(1) - p)) ** int(exponent))
    return raw.quantize(FEE_QUANT, rounding=ROUND_HALF_UP)


def lookup_fee_rule(
    trade_time: str | int,
    category: str,
    *,
    asset: str | None = None,
    period: str | None = None,
    ledger: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Find the single matching historical fee rule for a trade timestamp and market scope."""
    ts_s = parse_utc_timestamp_s(trade_time)
    cat_norm = category.strip().lower()
    asset_norm = asset.strip().upper() if asset else "*"
    period_norm = period.strip().lower() if period else "*"

    data = ledger if ledger is not None else load_polymarket_ledger()
    for rule in data.get("fee_rules", ()):
        rule_cats = {rule["category"].lower(), *(a.lower() for a in rule.get("aliases", ()))}
        if cat_norm not in rule_cats:
            continue
        assets = [a.upper() for a in rule.get("assets", ["*"])]
        if "*" not in assets and asset_norm not in assets:
            continue
        periods = [p.lower() for p in rule.get("periods", ["*"])]
        if "*" not in periods and period_norm not in periods:
            continue
        start_s = parse_utc_timestamp_s(rule["effective_from"])
        end_raw = rule.get("effective_to")
        end_s = parse_utc_timestamp_s(end_raw) if end_raw else None
        if ts_s >= start_s and (end_s is None or ts_s < end_s):
            return rule
    return None


def check_fee(
    *,
    shares: str | int | Decimal,
    price: str | int | Decimal,
    claimed_fee: str | int | Decimal,
    trade_time: str | int,
    category: str = "crypto_updown_short",
    asset: str | None = "BTC",
    period: str | None = "5m",
    is_maker: bool = False,
    explicit_rate: str | int | Decimal | None = None,
    raw_clob_base_fee: int | None = None,
    tolerance: Decimal = FEE_QUANT,
) -> CheckResult:
    """Verify a backtest's claimed fee against the historically active Polymarket fee rule."""
    claimed = parse_decimal(claimed_fee, "claimed_fee").quantize(FEE_QUANT, rounding=ROUND_HALF_UP)

    if raw_clob_base_fee == 1000:
        # CLOB /fee-rate returns 1000 on fee-enabled markets purely as a legacy boolean flag.
        rule = lookup_fee_rule(trade_time, category, asset=asset, period=period)
        exp_rate = Decimal(rule["rate"]) if rule else Decimal("0.05")
        exp_fee = calc_taker_fee(shares, price, exp_rate, is_maker=is_maker)
        return CheckResult(
            status="FAIL",
            code="LEGACY_FEE_RATE_FLAG_MISUSE",
            summary="CLOB /fee-rate base_fee=1000 is a deprecated boolean flag, not an executable fee rate.",
            details={
                "expected_rate": f"{exp_rate:.2f}",
                "expected_fee": f"{exp_fee:.5f}",
                "claimed_fee": f"{claimed:.5f}",
            },
        )

    if is_maker:
        if claimed != ZERO_FEE:
            return CheckResult(
                status="FAIL",
                code="MAKER_CHARGED_TAKER_FEE",
                summary=f"Maker fill charged {claimed:.5f} USDC; Polymarket charges 0 platform fee to makers.",
                details={
                    "expected_rate": "0.00",
                    "expected_fee": "0.00000",
                    "claimed_fee": f"{claimed:.5f}",
                },
            )
        return CheckResult(
            status="PASS",
            code="FEE_OK",
            summary="Maker fill correctly charged 0.00000 USDC.",
            details={"expected_rate": "0.00", "expected_fee": "0.00000", "claimed_fee": "0.00000"},
        )

    exponent = 1
    rule_id = "explicit_rate"
    if explicit_rate is not None:
        exp_rate = parse_decimal(explicit_rate, "explicit_rate")
    else:
        rule = lookup_fee_rule(trade_time, category, asset=asset, period=period)
        if rule is None:
            return CheckResult(
                status="UNKNOWN",
                code="UNMODELED_FEE_ERA",
                summary=f"No verified historical fee rule covers ({category}, {asset}, {period}) at {trade_time}.",
                details={"expected_rate": None, "expected_fee": None, "claimed_fee": f"{claimed:.5f}"},
            )
        exp_rate = Decimal(rule["rate"])
        exponent = int(rule.get("exponent", 1))
        rule_id = str(rule["id"])

    exp_fee = calc_taker_fee(shares, price, exp_rate, exponent=exponent, is_maker=False)
    diff = claimed - exp_fee
    if abs(diff) > tolerance:
        pct = (
            f"{(diff / exp_fee * Decimal(100)):+.1f}%"
            if exp_fee > ZERO_FEE
            else "n/a"
        )
        return CheckResult(
            status="FAIL",
            code="HISTORICAL_FEE_MISMATCH",
            summary=(
                f"Claimed fee ${claimed:.5f} disagrees with historical rule {rule_id} "
                f"(rate={exp_rate:.2f} -> expected ${exp_fee:.5f}, delta {diff:+.5f} USDC / {pct})."
            ),
            details={
                "rule_id": rule_id,
                "expected_rate": f"{exp_rate:.2f}",
                "expected_fee": f"{exp_fee:.5f}",
                "claimed_fee": f"{claimed:.5f}",
                "diff_usdc": f"{diff:+.5f}",
            },
        )

    return CheckResult(
        status="PASS",
        code="FEE_OK",
        summary=f"Fee ${claimed:.5f} matches rule {rule_id} (rate={exp_rate:.2f}).",
        details={
            "rule_id": rule_id,
            "expected_rate": f"{exp_rate:.2f}",
            "expected_fee": f"{exp_fee:.5f}",
            "claimed_fee": f"{claimed:.5f}",
        },
    )
