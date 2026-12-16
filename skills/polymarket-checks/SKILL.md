---
name: polymarket-checks
description: Audit Polymarket backtests, trade logs, and bots for Gamma fee drift, V1/V2 token inversions, TWAP flips, 1s bucket look-ahead, and L2 depth drag.
---

# Polymarket Backtest Checks

Audit trade files locally before trusting Polymarket PnL (`--map` for custom columns, `--book-events` for L2 replay):

```bash
uvx polymarket-checks check <trades.csv> --json
```

## Five Rules

1. **Fees**: Taker fee is `round(shares * rate * p * (1 - p), 5)` (ROUND_HALF_UP); Makers pay 0. Ignore `/fee-rate` (1000 is a flag) and never apply current Gamma `feeSchedule.rate` to past trades (Aug 2026 BTC 5m shows 0.01 today vs 0.07 actual). See `references/market-rules.md`.
2. **V1/V2 Pairing**: Zip `outcomes` with `positionIds` (`version == "v2"`) or `clobTokenIds` (`v1`). Never hardcode index 0 as Yes/Up. See `references/api-gotchas.md`.
3. **Settlement**: Crypto 5m used Chainlink spot through 2026-08-06, 30s TWAP on 08-07..08-13, and 60s TWAP from 2026-08-14 00:00 UTC (15m/4h from 08-07; `final >= strike` wins UP). Check `resolutionSource` on 1h/1d/strike.
4. **Clocks**: Require `available_ts_ns <= decision_ts_ns`. Joining `decision_ts` to a 1s snapshot keyed by `ts_s` leaks +998ms of future book state. Recycle capital only at `resolved_ts_ms`. See `references/data-quality.md`.
5. **L2 & UNKNOWN**: Use integer micro-units (`1_000_000` = 1 USDC, supporting `0.0025` ticks), per-slice fees, latency (100-250ms+), and self-depletion. Without L2 books, report executable PnL as `UNKNOWN`, never fixed-bps slippage.


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
