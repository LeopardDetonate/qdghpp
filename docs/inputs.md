# Input Formats & Column Mapping (`docs/inputs.md`)

`polymarket-checks` works directly on your existing backtest logs, trade exports, or Python `list[dict]` records without requiring you to subclass a framework or rewrite strategy code.

## Supported Input Formats

1. **CSV** (`.csv`, UTF-8 header row)
2. **JSON Lines** (`.jsonl` / `.ndjson`, one JSON object per row) or JSON array (`.json`)
3. **Standard Input** (`cat trades.csv | polymarket-checks check -`)
4. **Parquet** (`.parquet` when optional `pip install 'polymarket-checks[parquet]'` is installed)
5. **Python `list[Mapping[str, Any]]`** via `polymarket_checks.check_trades(rows)`

## Built-In Field Aliases (Zero Config Needed if Names Match)

| Canonical Field | Purpose | Recognized Aliases (automatic) |
|---|---|---|
| `trade_id` | Row identifier in audit output | `trade_id`, `order_id`, `id` |
| `trade_time` | Trade or market open UTC timestamp (ISO-8601 or epoch seconds) | `trade_time`, `trade_ts`, `timestamp`, `signal_time`, `open_time`, `executed_at`, `ts` |
| `category` | Fee schedule category (`crypto_updown_short`, `crypto_other`, `sports`, `standard_005`, `standard_001`, `geopolitics`) | `category`, `domain` |
| `asset` | Underlying symbol (`BTC`, `ETH`, `SOL`, …) | `asset`, `coin`, `symbol` |
| `period` | Market duration (`5m`, `15m`, `1h`, `4h`, `1d`) | `period`, `timeframe` |
| `side` | `BUY` or `SELL` | `side`, `taker_side`, `direction` |
| `shares` | Order / fill quantity in outcome shares | `shares`, `size`, `quantity_shares` |
| `price` | Claimed or limit price strictly in `(0, 1)` | `price`, `fill_price`, `claimed_fill_price` |
| `claimed_fee` | Fee deducted by your backtest (`USDC`) | `claimed_fee`, `claimed_fee_usdc`, `fee`, `fee_usdc`, `taker_fee_usdc` |
| `is_maker` | Boolean (`true` / `false`) | `is_maker` |
| `raw_clob_base_fee` | Optional raw value read from `/fee-rate` (flags `1000` misuse) | `raw_clob_base_fee`, `raw_base_fee` |
| `version` | Gamma protocol version (`v1` or `v2`) | `version`, `protocol_version` |
| `outcomes` | JSON list string or array (`["Down", "Up"]`) | `outcomes` |
| `clob_token_ids` | V1 token IDs JSON string or list | `clob_token_ids`, `clobTokenIds` |
| `position_ids` | V2 position IDs list | `position_ids`, `positionIds` |
| `target_outcome` | Desired outcome label (`Up`, `Down`, `Yes`, `No`) | `target_outcome`, `outcome` |
| `token_id` | Claimed or executed asset ID | `token_id`, `asset_id` |
| `decision_ts_ns` | Strategy decision timestamp (`ns`) | `decision_ts_ns`, `signal_ts_ns` |
| `recv_ts_ns` | Physical receipt timestamp (`ns`) | `recv_ts_ns`, `book_recv_ts_ns` |
| `exchange_ts_ms` | Matched book event timestamp (`ms`) | `exchange_ts_ms`, `book_exchange_ts_ms` |
| `bucket_start_ns` / `bucket_width_ns` | Bar / `1s` snapshot bucket bounds (`ns`) | `bucket_start_ns`, `bucket_width_ns` |
| `price_to_beat` | Opening strike / anchor price | `price_to_beat`, `strike` |
| `close_spot` | Instantaneous 1s spot price at `close_ts` | `close_spot`, `spot_close` |
| `official_settlement_price` | Official Chainlink settlement value (`30s` or `60s` TWAP) | `official_settlement_price`, `settlement_price`, `official_twap`, `twap_close` |
| `claimed_winner` | Outcome your backtest settled as winner (`Up` / `Down`) | `claimed_winner` |

Rows do **not** need every column. `polymarket-checks` evaluates every check whose evidence columns are present, and emits an explicit `UNKNOWN` (`MISSING_MILLISECOND_L2_BOOK`) when sub-second L2 book events (`--book-events`) are absent.

## Custom Column Mapping (`--map columns.toml`)

Map custom column headers via a TOML file (`canonical_field = "your_csv_column"`):

```toml
[columns]
trade_id = "my_id"
trade_time = "exec_utc"
shares = "contracts"
price = "entry_px"
claimed_fee = "commission_usd"
```

```bash
polymarket-checks check my_backtest.csv --map columns.toml
```
