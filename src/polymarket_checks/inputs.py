# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Flexible trade/signal row loaders (CSV, JSONL, JSON, Python rows, optional DuckDB Parquet)."""

from __future__ import annotations

import csv
import io
import json
import sys
import tomllib
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

# Conservative unambiguous default column aliases; ambiguous columns must be mapped explicitly.
DEFAULT_ALIASES: dict[str, tuple[str, ...]] = {
    "trade_id": ("trade_id", "order_id", "id"),
    "trade_time": ("trade_time", "trade_ts", "timestamp", "signal_time", "open_time", "executed_at", "ts"),
    "decision_ts_ns": ("decision_ts_ns", "signal_ts_ns"),
    "recv_ts_ns": ("recv_ts_ns", "book_recv_ts_ns"),
    "available_ts_ns": ("available_ts_ns",),
    "exchange_ts_ms": ("exchange_ts_ms", "book_exchange_ts_ms"),
    "bucket_start_ns": ("bucket_start_ns",),
    "bucket_width_ns": ("bucket_width_ns",),
    "close_ts_ms": ("close_ts_ms", "market_close_ts_ms"),
    "resolved_ts_ms": ("resolved_ts_ms", "market_resolved_ts_ms"),
    "uses_settlement_label": ("uses_settlement_label",),
    "is_post_resolution_snapshot": ("is_post_resolution_snapshot",),
    "clock_source": ("clock_source",),
    "category": ("category", "domain"),
    "asset": ("asset", "coin", "symbol"),
    "period": ("period", "timeframe"),
    "token_id": ("token_id", "asset_id"),
    "side": ("side", "taker_side", "direction"),
    "shares": ("shares", "size", "quantity_shares"),
    "price": ("price", "fill_price", "claimed_fill_price"),
    "claimed_fee": ("claimed_fee", "claimed_fee_usdc", "fee", "fee_usdc", "taker_fee_usdc"),
    "raw_clob_base_fee": ("raw_clob_base_fee", "raw_base_fee"),
    "is_maker": ("is_maker",),
    "version": ("version", "protocol_version"),
    "outcomes": ("outcomes",),
    "clob_token_ids": ("clob_token_ids", "clobTokenIds"),
    "position_ids": ("position_ids", "positionIds"),
    "target_outcome": ("target_outcome", "outcome"),
    "price_to_beat": ("price_to_beat", "strike"),
    "close_spot": ("close_spot", "spot_close"),
    "official_settlement_price": ("official_settlement_price", "settlement_price", "official_twap", "twap_close"),
    "claimed_winner": ("claimed_winner",),
    "claimed_formula": ("claimed_formula",),
    "claimed_window_seconds": ("claimed_window_seconds", "twap_window_sec"),
}


def load_column_map(map_path: str | Path | None) -> dict[str, str]:
    """Load an optional TOML mapping `{canonical_field = "user_column_name"}`."""
    if map_path is None:
        return {}
    raw = Path(map_path).read_bytes()
    parsed = tomllib.loads(raw.decode("utf-8"))
    section = parsed.get("columns", parsed)
    return {str(k): str(v) for k, v in section.items() if isinstance(v, str)}


def normalize_row(row: Mapping[str, Any], user_map: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Map a user dictionary/CSV row into canonical field names without fabricating missing values."""
    umap = user_map or {}
    out: dict[str, Any] = {}
    for canonical, aliases in DEFAULT_ALIASES.items():
        if canonical in umap:
            src_col = umap[canonical]
            if src_col in row and row[src_col] not in ("", None):
                out[canonical] = row[src_col]
            continue
        for cand in aliases:
            if cand in row and row[cand] not in ("", None):
                out[canonical] = row[cand]
                break
    return out


def load_rows(
    source: str | Path | Iterable[Mapping[str, Any]],
    *,
    column_map: str | Path | Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Read rows from CSV, JSONL, JSON, Parquet (optional duckdb), or an in-memory iterable."""
    if isinstance(column_map, (str, Path)):
        umap: Mapping[str, str] = load_column_map(column_map)
    else:
        umap = column_map or {}

    if not isinstance(source, (str, Path)):
        return [normalize_row(r, umap) for r in source]

    if str(source) == "-":
        stdin_text = sys.stdin.read()
        first = next((ln.lstrip() for ln in stdin_text.splitlines() if ln.strip()), "")
        if first.startswith("{"):
            raw_rows = [json.loads(ln) for ln in stdin_text.splitlines() if ln.strip()]
        elif first.startswith("["):
            raw_rows = list(json.loads(stdin_text))
        else:
            raw_rows = list(csv.DictReader(io.StringIO(stdin_text)))
        return [normalize_row(r, umap) for r in raw_rows]

    path = Path(source)
    if not path.is_file():
        raise FileNotFoundError(f"Input file not found: {path}")

    suffix = path.suffix.lower()
    raw_rows: list[Mapping[str, Any]]
    if suffix == ".csv":
        with path.open("r", encoding="utf-8", newline="") as fh:
            raw_rows = list(csv.DictReader(fh))
    elif suffix in {".jsonl", ".ndjson"}:
        raw_rows = [
            json.loads(line)
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
    elif suffix == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict) and "rows" in payload:
            raw_rows = list(payload["rows"])
        elif isinstance(payload, list):
            raw_rows = payload
        else:
            raise ValueError("JSON input must be a list of objects or {'rows': [...]}")
    elif suffix == ".parquet":
        try:
            import duckdb  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "Reading .parquet files requires optional DuckDB support: "
                "pip install 'polymarket-checks[parquet]'"
            ) from exc
        con = duckdb.connect()
        try:
            rel = con.execute("SELECT * FROM read_parquet(?)", [str(path)])
            cols = [d[0] for d in rel.description]
            raw_rows = [dict(zip(cols, tup, strict=True)) for tup in rel.fetchall()]
        finally:
            con.close()
    else:
        raise ValueError(f"Unsupported input extension {suffix!r}; expected .csv, .jsonl, .json, or .parquet")

    return [normalize_row(r, umap) for r in raw_rows]
