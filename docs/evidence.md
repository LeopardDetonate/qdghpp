# Empirical Evidence & Reproduction (`docs/evidence.md`)

Every rule and default diagnostic in `polymarket-checks` is backed by verifiable public market responses, official Polymarket changelog timestamps, or deterministic test vectors in [`cases/`](../cases/).

## 1. Retroactive Gamma `feeSchedule` Drift (`85.7%` Understatement)

- **Target Market**: `btc-updown-5m-1786665600` (`2026-08-14 00:00–00:05 UTC`, `condition_id = 0x184a2caec5c86b813a4eaa0f58546630673da8ca0baebefc8908f5b448351e6c`).
- **What Gamma returns today**: Querying `GET https://gamma-api.polymarket.com/markets/slug/btc-updown-5m-1786665600` returns `feeSchedule: {"rate": 0.01, "exponent": 1, "takerOnly": true}`.
- **What traders actually paid on 2026-08-14**: Querying confirmed taker fills on `GET https://data-api.polymarket.com/v2/trades?condition_id=0x184a...&taker_only=true` and cross-checking `GET /v2/activity` USDC cashflows (`usdc_size - shares * price` for BUY fills):
  - Example fill: `20.0 shares @ $0.25` -> principal `$5.00000`, actual `usdc_size = $5.26250` -> fee `$0.26250`.
  - Solving `20 * rate * 0.25 * 0.75 = 0.26250` yields **`rate = 0.07000`** across `122 / 122` sampled mid-book taker fills across two August BTC 5m rounds.
- **Impact**: On `100 shares @ $0.50`, today's Gamma metadata computes `$0.25000` instead of `$1.75000` (**understating fees by `$1.50` / `85.7%`**).

## 2. The `+998ms` 1-Second Snapshot Clock Trap

- **Dataset**: Full-day BTC 5m public sample (`2026-12-18 UTC`, `288` markets, `172,800` rows in `book_snapshots_1s`, cross-checked against `1,800` exact `(market_id, token_id, exchange_ts_ms, best_bid, best_ask)` joins in millisecond `book_deltas`).
- **Observation**:
  - `172,800 / 172,800` snapshot rows carry `recv_ts_ns == ts_s * 1_000_000_000` (the `1s` grid open label).
  - `172,682 / 172,800` snapshot rows have `exchange_ts_ms > ts_s * 1000`, with median offset **`+998ms`** (and median physical delta receipt **`+1,001.96ms`** relative to `ts_s`).
- **Impact**: Joining a signal at `ts_s + 4ms` to `book_snapshots_1s[ts_s]` leaks `+994ms` of future order-book updates into entry price selection and execution simulation.

## 3. Spot Close vs Chainlink `60s TWAP` Flips (`8.01%` Overall, `31.7%` Close Calls)

- **Dataset**: `287` aligned BTC 5m rounds on `2026-12-18 UTC` (`1` round had no closing 1s tick at exact boundary).
- **Observation**:
  - Official settlement matched final Chainlink `twap_60s >= price_to_beat` in **`287 / 287` (`100%`)** rounds.
  - Instantaneous 1s Chainlink spot at `close_ts` disagreed with the official `60s TWAP` winner in **`23 / 287` (`8.01%`)** rounds (`37 / 287 = 12.89%` vs Binance `open_spot` baseline).
  - Among the `63` tight rounds where closing spot finished within `<= 5 bps` of `price_to_beat`, **`20 / 63` (`31.7%`)** settled in the opposite direction under `60s TWAP`.

## 4. Paired Millisecond L2 Execution Drag (`n = 21` Paired Signals, `2,110,904` Deltas)

- **Dataset**: `3` contiguous high-activity BTC 5m markets on `2026-12-18 UTC` (`2,110,904` event-level `book_deltas`), simple public `1s` CEX momentum trigger (`>= +3.0 bps`), `$500` notional FAK BUY order, `rate = 0.05` (`Fee Structure V2`), integer `PRICE_SCALE = 1_000_000`, per-level `ROUND_HALF_UP` fees, sequence-gap checks, and counterfactual self-depletion.
- **Denominator accounting**: `37` raw signals triggered -> `22` had a last-trade benchmark -> **`21` paired signals** had valid causal L2 book state across all latency scenarios (`0..1000ms`), `16` excluded (no post-signal trade benchmark or ask above `0.85` cap).
- **Paired `+10s` mid-price markout (`¢ / share`, identical `n = 21`)**:

| Execution Scenario | `+10s` Mean Markout (`¢/sh`) | Notes |
|---|---:|---|
| Last trade price, zero fees | `+2.24¢` | Naive trade-tape backtest baseline |
| `0ms` L2 sweep (`$500`) + taker fee | `-0.12¢` | Spread + `$500` depth walk + `0.05 * p(1-p)` fee |
| `100ms` L2 sweep (`$500`) + taker fee | `-0.64¢` | Current target crypto taker speed bump |
| `150ms` L2 sweep (`$500`) + taker fee | `-0.88¢` | Pre-Dec-18 taker speed bump |
| `205ms` L2 sweep (`$500`) + taker fee | `-0.86¢` | Measured EU->London signed order arrival |
| `500ms` L2 sweep (`$500`) + taker fee | `-1.36¢` | Cross-region / congested arrival |
| `1000ms` L2 sweep (`$500`) + taker fee | `-1.65¢` | 1-second polling bot arrival |


---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
