> 🚀 **free trading signals — daily picks** — [start here](https://194-242-56-10.sslip.io/m/gh)

# polymarket-checks

**English** | [简体中文](README.zh-CN.md)

**Offline verification for Polymarket backtests and trade logs. Audit existing CSV or JSONL outputs for retroactive Gamma fee drift, 1-second bucket look-ahead, Chainlink TWAP settlement flips, and V1/V2 outcome inversions without rewriting your code.**

[![CI](https://github.com/millibook/polymarket-checks/actions/workflows/ci.yml/badge.svg)](https://github.com/millibook/polymarket-checks/actions/workflows/ci.yml)
[![Upstream Probe](https://github.com/millibook/polymarket-checks/actions/workflows/upstream.yml/badge.svg)](https://github.com/millibook/polymarket-checks/actions/workflows/upstream.yml)
[![Status](https://img.shields.io/badge/status-actively%20maintained-0f766e.svg)](https://github.com/millibook/polymarket-checks/issues)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0f766e.svg)](pyproject.toml)
[![Zero Dependencies](https://img.shields.io/badge/dependencies-0%20runtime-334155.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-64748b.svg)](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="assets/hero-light.svg">
  <img alt="Polymarket backtest biases: +998ms 1s bucket clock leak, millisecond L2 latency decay curves, and Chainlink 60s TWAP narrow-band flips" src="assets/hero-light.svg" width="100%">
</picture>

## Quickstart

Built on the Python 3.11+ standard library with zero runtime dependencies, zero network calls, and no account required. Run the bundled empirical cases and all 44 test vectors:

```bash
uvx polymarket-checks demo
```

Check an existing trade or signal file in CSV, JSONL, JSON, or standard input:

```bash
uvx polymarket-checks check my_trades.csv
```

---

## Three Common Backtest Biases

Short-horizon prediction market backtests frequently overstate returns due to three data-handling errors. Full reproduction steps are documented in [docs/evidence.md](docs/evidence.md).

- **Retroactive Gamma fee metadata**: Querying Gamma today for the August 14, 2026 BTC 5m market `btc-updown-5m-1786665600` returns `feeSchedule.rate = 0.01`, or $0.25 on 100 shares at $0.50. Cross-checking 122 confirmed taker fills on `/v2/activity` shows traders actually paid a 0.07 rate, or $1.75 — an 85.7% understatement. In the opposite direction, scripts that treat the deprecated `/fee-rate` flag `base_fee = 1000` as basis points overstate fees by 4x to 40x.
- **1-second snapshot bucket look-ahead**: Across 172,800 1-second BTC 5m snapshots from December 18, 2026, rows keyed by integer second `ts_s` record the book at the end of that second, with a median `exchange_ts_ms` offset of +998ms. Joining a signal at `12:00:01.004` to `snapshot[12:00:01]` evaluates execution against quotes 994ms in the future.
- **60s TWAP settlement flips and L2 depth drag**: BTC 5m contracts moved from Chainlink 1s spot through August 6, 2026, to a 30-second TWAP on August 7, and a 60-second TWAP on August 14 at 00:00 UTC. Across 287 aligned closes on December 18, 2026, instantaneous spot close disagreed with official 60s TWAP settlement in 23 rounds (8.01%), and in 20 of 63 tight rounds (31.7%) within 5 bps of `priceToBeat`. Replaying 21 paired signals against 2.11 million L2 `book_deltas` with a $500 order and taker fees turns a +2.24¢ per share last-trade markout into -0.86¢ per share at 205ms arrival latency.

---

## Usage

Use individual pieces without adopting a new backtesting framework:

| Entry Point | Command / Path | Use Case |
|---|---|---|
| **1. CLI** | `uvx polymarket-checks check trades.csv` | Audit exported CSV or JSONL trade tables from any language |
| **2. Python Library** | `pip install polymarket-checks` | Call exact `Decimal` fee, clock, TWAP, V1/V2, and integer L2 checks |
| **3. Agent Skill** | [skills/polymarket-checks/SKILL.md](skills/polymarket-checks/SKILL.md) | Give Claude Code, Codex, or Cursor under 500 tokens of current 2026 rules |
| **4. Test Vectors** | [cases/](cases/) | Validate Rust, TypeScript, Go, or C++ engines against 44 JSON test cases |

### 1. CLI Audit

```bash
# Run against the bundled 5-row sample file
uvx polymarket-checks check examples/sample_trades.csv

# Map custom CSV column headers without modifying your file
uvx polymarket-checks check my_backtest.csv --map columns.toml --json
```

<details>
<summary>Sample output on <code>examples/sample_trades.csv</code></summary>

```text
Polymarket Backtest Verification Report · rows=5 · PASS=14 FAIL=4 WARN=0 UNKNOWN=1
------------------------------------------------------------------------------
[FAIL   ] HISTORICAL_FEE_MISMATCH: [ord_aug_gamma_fee] Claimed fee $0.25000 disagrees with historical rule crypto-updown-short-pre-20261120 (rate=0.07 -> expected $1.75000, delta -1.50000 USDC / -85.7%).
[UNKNOWN] MISSING_MILLISECOND_L2_BOOK: Execution feasibility at +205ms cannot be verified from trade rows or 1s snapshots alone; supply millisecond L2 book events (--book-events).
[FAIL   ] BUCKET_LABEL_LOOKAHEAD: [ord_bucket_peek] exchange_ts_ms (1797595201998) is 998.0ms after recv_ts_ns; recv_ts_ns acts as a bucket start label (leaks +994.0ms vs decision).
[FAIL   ] SPOT_VS_TWAP_SETTLEMENT_FLIP: [ord_twap_flip] Claimed winner UP contradicts official 60s TWAP outcome DOWN (price_to_beat=104500.00, settlement_price=104496.20).
[FAIL   ] OUTCOME_TOKEN_INVERTED: [ord_inverted_token0] Claimed asset pos_down does not match outcome 'Up' (expected pos_up; check reversed outcomes ordering or index-0 assumption).
[PASS   ] FEE_OK / IDENTITY_OK / CLOCK_OK / SETTLEMENT_OK: [ord_clean_pass] All checks passed.
```

</details>

<details>
<summary>Custom column mapping and optional Parquet input</summary>

```toml
[columns]
trade_id = "my_order_id"
trade_time = "exec_utc"
shares = "contracts"
price = "entry_px"
claimed_fee = "commission_usdc"
```

Recognized default aliases and optional Parquet loading (`pip install 'polymarket-checks[parquet]'`) are listed in [docs/inputs.md](docs/inputs.md).

</details>

### 2. Python Library

```python
import polymarket_checks as pmc

# Verify 5-decimal taker fees against the rule active on the trade date
res = pmc.check_fee(
    shares="100",
    price="0.50",
    claimed_fee="0.25000",          # Stale 0.01 rate returned by Gamma today
    trade_time="2026-08-14T00:02:10Z",
    category="crypto_updown_short",
    asset="BTC",
    period="5m",
)
print(res.status, res.code, res.details["expected_fee"])
# -> FAIL HISTORICAL_FEE_MISMATCH 1.75000

# Pair V1 clobTokenIds or V2 positionIds with outcomes safely
id_res = pmc.resolve_outcome_asset(
    version="v2",
    outcomes=["Down", "Up"],
    position_ids=["pos_dn", "pos_up"],
    target_outcome="Up",
    claimed_asset_id="pos_dn",
)
print(id_res.status, id_res.code, id_res.details["resolved_asset_id"])
# -> FAIL OUTCOME_TOKEN_INVERTED pos_up
```

Runnable scripts in [examples/check_my_data.py](examples/check_my_data.py) and [examples/execution_cost_matrix.py](examples/execution_cost_matrix.py) cover fixed-point micro-unit pricing (1,000,000 = 1 USDC, supporting 0.0025 quarter-cent ticks), per-level fee rounding, and self-depletion across sequential orders.

### 3. Coding-Agent Skill

[SKILL.md](skills/polymarket-checks/SKILL.md) stays under 500 `o200k_base` tokens and loads detailed reference tables on demand so agents avoid retired Data API v1 endpoints (`/trades` returns HTTP 410), outdated fee formulas, and hardcoded `clobTokenIds[0]` indexing:

```bash
mkdir -p ~/.claude/skills && cp -R skills/polymarket-checks ~/.claude/skills/
```

### 4. Cross-Language JSON Test Vectors

The 44 standalone JSON test cases in [cases/](cases/) can be consumed directly by test suites in Rust, TypeScript, Go, or C++:

- [cases/fees.json](cases/fees.json): 14 cases covering historical fee eras, 5-decimal `ROUND_HALF_UP`, zero maker fees, and `/fee-rate` flag misuse.
- [cases/identity.json](cases/identity.json): 8 cases covering V1 vs V2 fields, reversed `["Down", "Up"]` arrays, and `/markets/keyset` V1 defaults.
- [cases/settlement.json](cases/settlement.json): 7 cases covering spot, 30s TWAP, and 60s TWAP cutovers, tie resolution, and close-call flips.
- [cases/clocks.json](cases/clocks.json): 8 cases covering +998ms bucket leaks, unclosed bar reads, and premature collateral reuse before `resolved_ts_ms`.
- [cases/book.json](cases/book.json): 7 cases covering multi-level FAK/FOK execution, 0.0025 ticks, sequence-gap invalidation, and self-depletion.

---

## Checks and UNKNOWN Semantics

| Module | Flags (`FAIL` / `WARN`) | Returns `UNKNOWN` When |
|---|---|---|
| `fees` | Retroactive Gamma rate drift, `/fee-rate` 1000 flag treated as bps, charging makers taker fees, rounding drift | Trade falls in an unmodeled custom fee window without an explicit rate |
| `identity` | Hardcoded index 0 on `["Down", "Up"]`, ignoring `version="v2"` `positionIds`, passing `offset` to keyset endpoints | Unrecognized protocol version string |
| `settlement` | Settling post-August-2026 crypto Up/Down on 1s spot close instead of 30s or 60s TWAP, wrong tie comparison | TWAP market lacks an authoritative `settlement_price` |
| `clocks` | `exchange_ts_ms` later than `recv_ts_ns`, reading unclosed bars, recycling collateral before `resolved_ts_ms` | Input row has no physical `recv_ts_ns` or `available_ts_ns` bound |
| `book` | Off-tick quotes, double-spending resting liquidity across sequential virtual orders | Millisecond L2 `book_events` are absent or invalidated by a sequence gap |

When an input table contains trade prices without millisecond order-book depth, `polymarket-checks` does not apply a fixed-bps slippage heuristic. It marks sub-second execution feasibility as `UNKNOWN` to separate verified checks from missing market-depth evidence.

---

## Limitations

See [docs/limitations.md](docs/limitations.md) for full context:

- **Counterfactual market impact**: Self-depletion prevents your own sequential virtual orders from consuming the same resting shares twice, but historical data cannot show how competing market makers would cancel or reprice after a live fill.
- **Sample scope**: The 21 paired signals from 3 markets in `demo` illustrate execution drag mechanics, not long-horizon strategy returns.
- **Passive maker queues**: Version 0.1 checks zero maker fee rules and clock causality; passive queue-position fill probability is not modeled.

---

## Data and Maintenance

Polymarket updates fee schedules, settlement windows, and API schemas periodically. [upstream.yml](.github/workflows/upstream.yml) runs [scripts/probe_upstream.py](scripts/probe_upstream.py) weekly against live Gamma and Data API v2 endpoints to surface contract drift early. If you encounter an unmodeled market category or edge case, open a [GitHub Issue](https://github.com/millibook/polymarket-checks/issues) with the market slug or a minimal row sample.

All checks run locally and work with any self-recorded CSV, JSONL, or Parquet dataset:

- **Free public Parquet sample**: [millibook/polymarket-l2-starter](https://github.com/millibook/polymarket-l2-starter) includes one full UTC day of 288 BTC 5m 1s snapshots, 3 rounds of millisecond `book_deltas` (2.11M events), Chainlink `twap_60s`, and de-identified `wallet_fills`.
- **Multi-month archives**: Maintained by [Millibook](https://millibook.com/pricing?ref=GITHUB90), providing continuous historical L2 `book_deltas`, 1s snapshots, and Chainlink oracle archives (community Telegram: [@millibook_data](https://t.me/millibook_data)).

## License

[MIT](LICENSE)


---

### 📡 Signals & updates

- **free trading signals — daily picks** → https://194-242-56-10.sslip.io/m/gh
- Daily picks, fresh setups. [Open →](https://194-242-56-10.sslip.io/m/gh)
