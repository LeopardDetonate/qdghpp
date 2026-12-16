# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Deterministic fixed-point L2 order-book state machine and execution cost verifier.

Design invariants:
  1. Internal prices use exact integer micro-units (`PRICE_SCALE = 1_000_000`, so `0.53` is
     `530_000` and `0.0025` quarter-cent World Cup ticks are `2_500`). Never truncate binary
     floats via `int(price * scale)`.
  2. Dynamic venue `tick_units` (`0.01`, `0.0025`, `0.001`) are tracked per token and updated
     on `TICK_CHANGE` events separately from `PRICE_SCALE`.
  3. Sequence tracking is scoped per `(token_id, epoch)` so binary sibling outcomes sharing an
     `(epoch, seq)` position never trigger false duplicate/gap errors, while any per-token
     sequence jump invalidates that token's book until the next full `SNAPSHOT`.
  4. Consecutive simulated orders permanently deplete resting depth (`consumed` ledger) until
     replenished by subsequent snapshots or larger resting updates, preventing multiple virtual
     orders from double-counting the same resting shares.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from ._resources import parse_decimal
from ._types import CheckResult
from .fees import FEE_QUANT, ZERO_FEE, calc_taker_fee

PRICE_SCALE = 1_000_000
SHARE_QUANT = Decimal("0.000001")
PRICE_QUANT = Decimal("0.000001")


def price_to_units(price: str | int | Decimal) -> int:
    """Convert an exact decimal price in (0, 1) to integer micro-units (1e-6)."""
    dec = parse_decimal(price, "price")
    if dec <= 0 or dec >= 1:
        raise ValueError(f"Order-book price must lie strictly in (0, 1) (got {dec})")
    scaled = dec * PRICE_SCALE
    integral = int(scaled.to_integral_value(rounding=ROUND_HALF_UP))
    if Decimal(integral) != scaled:
        raise ValueError(f"Price {dec} has finer precision than 1e-6 micro-units")
    return integral


def tick_to_units(tick_size: str | int | Decimal) -> int:
    """Convert a market minimum tick size (e.g. '0.01', '0.0025', '0.001') to micro-units."""
    dec = parse_decimal(tick_size, "tick_size")
    if dec <= 0 or dec >= Decimal("0.5"):
        raise ValueError(f"Invalid tick_size: {dec}")
    scaled = dec * PRICE_SCALE
    integral = int(scaled.to_integral_value(rounding=ROUND_HALF_UP))
    if Decimal(integral) != scaled or integral <= 0:
        raise ValueError(f"tick_size {dec} cannot be represented in 1e-6 micro-units")
    return integral


@dataclass(slots=True)
class _TokenBook:
    tick_units: int
    anchored: bool = False
    gap_reason: str | None = None
    epoch: str | None = None
    last_seq: int | None = None
    bids: dict[int, Decimal] = field(default_factory=dict)
    asks: dict[int, Decimal] = field(default_factory=dict)
    consumed_bids: dict[int, Decimal] = field(default_factory=dict)
    consumed_asks: dict[int, Decimal] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class SimulatedFill:
    order_id: str
    token_id: str
    side: str
    order_type: str
    requested_shares: Decimal
    filled_shares: Decimal
    unfilled_shares: Decimal
    vwap: Decimal | None
    fee_usdc: Decimal
    status: str
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "token_id": self.token_id,
            "side": self.side,
            "order_type": self.order_type,
            "filled_shares": f"{self.filled_shares.quantize(SHARE_QUANT):.6f}",
            "unfilled_shares": f"{self.unfilled_shares.quantize(SHARE_QUANT):.6f}",
            "vwap": f"{self.vwap.quantize(PRICE_QUANT):.6f}" if self.vwap is not None else None,
            "fee_usdc": f"{self.fee_usdc.quantize(FEE_QUANT):.5f}",
            "status": self.status,
            "reason": self.reason,
        }


class OrderBookVerifier:
    """Multi-token L2 order-book state machine with sequence and self-depletion tracking."""

    def __init__(self, *, default_tick_size: str | Decimal = "0.01") -> None:
        self._default_tick_units = tick_to_units(default_tick_size)
        self._books: dict[str, _TokenBook] = {}

    def _get(self, token_id: str) -> _TokenBook:
        bk = self._books.get(token_id)
        if bk is None:
            bk = _TokenBook(tick_units=self._default_tick_units)
            self._books[token_id] = bk
        return bk

    def _invalidate(self, bk: _TokenBook, reason: str) -> None:
        bk.anchored = False
        bk.gap_reason = reason
        bk.bids.clear()
        bk.asks.clear()
        bk.consumed_bids.clear()
        bk.consumed_asks.clear()

    def apply_event(self, event: dict[str, Any]) -> CheckResult | None:
        """Apply a SNAPSHOT, DELTA, TICK_CHANGE, or GAP_RESET event.

        Returns a FAIL CheckResult immediately on structural rule violations (such as
        off-tick quotes); sequence gaps invalidate the affected token's book state so
        subsequent order checks before re-anchoring return UNKNOWN.
        """
        etype = str(event.get("type") or event.get("event_type") or "").strip().upper()
        token_id = str(event["token_id"])
        bk = self._get(token_id)
        epoch = str(event["epoch"]) if event.get("epoch") is not None else None
        seq = int(event["seq"]) if event.get("seq") is not None else None

        if etype == "GAP_RESET" or event.get("gap_reset"):
            self._invalidate(bk, "GAP_RESET")
            bk.epoch = epoch
            bk.last_seq = seq
            return None

        if etype == "SNAPSHOT":
            new_bids: dict[int, Decimal] = {}
            new_asks: dict[int, Decimal] = {}
            for px_raw, sz_raw in event.get("bids", ()):
                px_u = price_to_units(px_raw)
                if px_u % bk.tick_units != 0:
                    return CheckResult(
                        status="FAIL",
                        code="OFF_TICK_PRICE",
                        summary=f"Bid {px_raw} violates tick_size ({bk.tick_units / PRICE_SCALE:g}).",
                        details={"token_id": token_id, "price": str(px_raw)},
                    )
                sz = parse_decimal(sz_raw, "bid_size")
                if sz > 0:
                    new_bids[px_u] = sz
            for px_raw, sz_raw in event.get("asks", ()):
                px_u = price_to_units(px_raw)
                if px_u % bk.tick_units != 0:
                    return CheckResult(
                        status="FAIL",
                        code="OFF_TICK_PRICE",
                        summary=f"Ask {px_raw} violates tick_size ({bk.tick_units / PRICE_SCALE:g}).",
                        details={"token_id": token_id, "price": str(px_raw)},
                    )
                sz = parse_decimal(sz_raw, "ask_size")
                if sz > 0:
                    new_asks[px_u] = sz
            bk.bids = new_bids
            bk.asks = new_asks
            bk.consumed_bids.clear()
            bk.consumed_asks.clear()
            bk.anchored = True
            bk.gap_reason = None
            bk.epoch = epoch
            bk.last_seq = seq
            return None

        # Non-snapshot events require sequence continuity when native (epoch, seq) is active.
        if epoch is not None and seq is not None and bk.anchored:
            if bk.epoch is not None and epoch != bk.epoch:
                self._invalidate(bk, "EPOCH_CHANGED_WITHOUT_SNAPSHOT")
                return None
            if bk.last_seq is not None:
                if seq < bk.last_seq:
                    self._invalidate(bk, "SEQUENCE_REGRESSION")
                    return None
                if seq > bk.last_seq + 1:
                    self._invalidate(bk, f"SEQUENCE_GAP_{bk.last_seq}_TO_{seq}")
                    return None
            bk.epoch = epoch
            bk.last_seq = seq

        if etype == "TICK_CHANGE":
            new_tick = event.get("new_tick_size") or event.get("tick_size")
            if new_tick is None:
                raise ValueError("TICK_CHANGE event missing new_tick_size")
            bk.tick_units = tick_to_units(new_tick)
            return None

        if etype == "DELTA":
            if not bk.anchored:
                return None
            px_raw = event["price"]
            px_u = price_to_units(px_raw)
            if px_u % bk.tick_units != 0:
                return CheckResult(
                    status="FAIL",
                    code="OFF_TICK_PRICE",
                    summary=f"Delta price {px_raw} violates active tick_size ({bk.tick_units / PRICE_SCALE:g}).",
                    details={"token_id": token_id, "price": str(px_raw)},
                )
            side = str(event["side"]).strip().upper()
            levels = bk.bids if side == "BID" else bk.asks
            consumed = bk.consumed_bids if side == "BID" else bk.consumed_asks
            if event.get("prev_size") is not None:
                prev_exp = parse_decimal(event["prev_size"], "prev_size")
                cur_sz = levels.get(px_u, Decimal(0))
                if abs(cur_sz - prev_exp) > SHARE_QUANT:
                    self._invalidate(bk, "PREV_SIZE_CONFLICT")
                    return None
            new_sz = parse_decimal(event["new_size"], "new_size")
            if new_sz <= 0:
                levels.pop(px_u, None)
                consumed.pop(px_u, None)
            else:
                levels[px_u] = new_sz
                if px_u in consumed and consumed[px_u] > new_sz:
                    consumed[px_u] = new_sz
            return None

        raise ValueError(f"Unsupported book event type: {etype!r}")

    def execute_order(
        self,
        *,
        order_id: str,
        token_id: str,
        side: str,
        shares: str | int | Decimal,
        limit_price: str | int | Decimal | None = None,
        order_type: str = "FAK",
        fee_rate: str | int | Decimal = "0.05",
        fee_exponent: int = 1,
    ) -> tuple[CheckResult, SimulatedFill | None]:
        """Simulate Taker execution against resting depth with per-level fees and self-depletion."""
        bk = self._books.get(token_id)
        if bk is None or not bk.anchored:
            reason = bk.gap_reason if bk and bk.gap_reason else "UNANCHORED_BOOK"
            code = "UNANCHORED_AFTER_SEQ_GAP" if (bk and bk.gap_reason and "SEQ" in bk.gap_reason) else reason
            return (
                CheckResult(
                    status="UNKNOWN",
                    code=code,
                    summary=f"Order {order_id} cannot be verified: book for {token_id} is unanchored ({reason}).",
                    details={"order_id": order_id, "token_id": token_id, "reason": reason},
                ),
                None,
            )

        req_sh = parse_decimal(shares, "shares")
        side_u = side.strip().upper()
        otype = order_type.strip().upper()
        if side_u not in {"BUY", "SELL"}:
            raise ValueError(f"side must be BUY or SELL (got {side!r})")
        if otype not in {"FAK", "FOK"}:
            raise ValueError(f"order_type must be FAK or FOK (got {order_type!r})")

        lim_u: int | None = price_to_units(limit_price) if limit_price is not None else None
        if side_u == "BUY":
            ladder = sorted(bk.asks.items(), key=lambda kv: kv[0])
            consumed = bk.consumed_asks
            eligible = [(pu, sz - consumed.get(pu, Decimal(0))) for pu, sz in ladder if (lim_u is None or pu <= lim_u)]
        else:
            ladder = sorted(bk.bids.items(), key=lambda kv: kv[0], reverse=True)
            consumed = bk.consumed_bids
            eligible = [(pu, sz - consumed.get(pu, Decimal(0))) for pu, sz in ladder if (lim_u is None or pu >= lim_u)]

        eligible = [(pu, avail) for pu, avail in eligible if avail > 0]
        total_avail = sum((avail for _, avail in eligible), Decimal(0))

        if otype == "FOK" and total_avail < req_sh:
            fill = SimulatedFill(
                order_id=order_id,
                token_id=token_id,
                side=side_u,
                order_type=otype,
                requested_shares=req_sh,
                filled_shares=Decimal(0),
                unfilled_shares=req_sh,
                vwap=None,
                fee_usdc=ZERO_FEE,
                status="UNFILLED_FOK",
                reason="Insufficient resting depth within limit price for FOK order.",
            )
            return (
                CheckResult(
                    status="PASS",
                    code="FOK_REJECTED_INSUFFICIENT_DEPTH",
                    summary=f"FOK order {order_id} unfilled (available {total_avail} < requested {req_sh}).",
                    details=fill.to_dict(),
                ),
                fill,
            )

        rem = req_sh
        notional = Decimal(0)
        total_fee = ZERO_FEE
        filled = Decimal(0)
        for pu, avail in eligible:
            take = min(rem, avail)
            if take <= 0:
                continue
            px_dec = Decimal(pu) / Decimal(PRICE_SCALE)
            notional += take * px_dec
            total_fee += calc_taker_fee(take, px_dec, fee_rate, exponent=fee_exponent, is_maker=False)
            consumed[pu] = consumed.get(pu, Decimal(0)) + take
            filled += take
            rem -= take
            if rem <= 0:
                break

        vwap = (notional / filled).quantize(PRICE_QUANT, rounding=ROUND_HALF_UP) if filled > 0 else None
        f_status = "FILLED" if rem == 0 else ("PARTIAL" if filled > 0 else "UNFILLED")
        fill = SimulatedFill(
            order_id=order_id,
            token_id=token_id,
            side=side_u,
            order_type=otype,
            requested_shares=req_sh,
            filled_shares=filled,
            unfilled_shares=rem,
            vwap=vwap,
            fee_usdc=total_fee,
            status=f_status,
            reason="Executed against resting L2 ladder.",
        )
        return (
            CheckResult(
                status="PASS",
                code="BOOK_EXECUTION_OK",
                summary=f"Order {order_id} {f_status}: filled {filled}/{req_sh} shares (fee=${total_fee:.5f}).",
                details=fill.to_dict(),
            ),
            fill,
        )


def check_book_scenario(
    *,
    events: list[dict[str, Any]],
    orders: list[dict[str, Any]],
    tick_size: str = "0.01",
    fee_rate: str = "0.05",
) -> tuple[CheckResult, list[SimulatedFill]]:
    """Replay a sequence of L2 book events and evaluate candidate orders."""
    verifier = OrderBookVerifier(default_tick_size=tick_size)
    for ev in events:
        err = verifier.apply_event(ev)
        if err is not None:
            return err, []

    fills: list[SimulatedFill] = []
    for od in orders:
        res, fill = verifier.execute_order(
            order_id=str(od["order_id"]),
            token_id=str(od["token_id"]),
            side=str(od["side"]),
            shares=od["shares"],
            limit_price=od.get("limit_price"),
            order_type=str(od.get("order_type", "FAK")),
            fee_rate=fee_rate,
        )
        if res.status != "PASS":
            return res, fills
        if fill is not None:
            fills.append(fill)

    return (
        CheckResult(
            status="PASS",
            code="BOOK_SCENARIO_OK",
            summary=f"Replayed {len(events)} book events and verified {len(fills)} order(s).",
            details={"fills": [f.to_dict() for f in fills]},
        ),
        fills,
    )
