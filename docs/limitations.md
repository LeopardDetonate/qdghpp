# Scope & Limitations (`docs/limitations.md`)

`polymarket-checks` is a deterministic verification library and audit CLI. Knowing what it **cannot** prove is just as important as knowing what it catches.

1. **Counterfactual Market Impact Cannot Be Observed**
   - Replaying historical L2 `book_deltas` with counterfactual self-depletion prevents your simulated strategy from double-spending the same resting liquidity across consecutive orders.
   - It cannot tell you how competing market makers would have repriced or cancelled resting quotes had your live order actually hit the matching engine.

2. **Missing L2 Depth Produces `UNKNOWN`, Not an Estimated Slippage Number**
   - When your input rows only contain trade prices or `1s` mid-prices without L2 ask/bid ladders at `decision_ts_ns + latency_ns`, `polymarket-checks` marks execution verification as `UNKNOWN`.
   - Binary option depth near `$0.50` vs `$0.92` and `T-240s` vs `T-10s` varies by orders of magnitude; no constant bps rule is valid.

3. **Markout Is Not Realized Round-Trip PnL**
   - The bundled `demo` reports `+10s` mid-price markout across `21` paired signals in `3` BTC 5m markets (`2,110,904` L2 events on `2026-12-18 UTC`) to isolate **execution drag** (`+2.24¢ -> -0.86¢/share` at `205ms`).
   - Three markets (`n = 21`) do not establish long-horizon strategy profitability or statistical alpha, and mid-price markout does not pay the exit spread if you actively close before settlement.

4. **Passive Maker Queue Fill Probability Is Out of Scope in v0.1**
   - Auditing passive Maker strategies requires queue-position modeling against subsequent aggressive trades, cancel arrivals, and adverse selection (`P(win | filled)`). `polymarket-checks` v0.1 verifies Maker fee rules (`0 USDC`) and clock causality, not passive queue fill probability.

5. **Public `/v2/activity` Cannot Reconstruct All Historical Maker Roles**
   - On fee-free markets (politics, macro), Taker fills also carry `0 USDC` fee residual. Public API cashflow residuals can corroborate Taker rates on fee-bearing markets, not universally classify Maker vs Taker across all markets.


---

[📡 free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
