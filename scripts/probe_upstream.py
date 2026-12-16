#!/usr/bin/env python3
"""Optional read-only upstream contract probe for Polymarket public APIs.

Never invoked during offline unit tests or normal CLI usage. Intended for manual
diagnostics or weekly scheduled CI checks to detect upstream schema/endpoint drift.
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from typing import Any

USER_AGENT = "polymarket-checks-contract-probe/0.1 (+https://github.com/millibook/polymarket-checks)"


def _http_get(url: str, timeout: float = 10.0) -> tuple[int, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8")
            return resp.status, json.loads(body) if body else None
    except urllib.error.HTTPError as exc:
        return exc.code, None


def main() -> int:
    failures: list[str] = []

    # 1. Gamma keyset schema check
    status, payload = _http_get("https://gamma-api.polymarket.com/markets/keyset?limit=5")
    if status != 200 or not isinstance(payload, dict) or not isinstance(payload.get("markets"), list):
        failures.append(f"Gamma /markets/keyset unexpected response: HTTP {status}")
    else:
        for m in payload["markets"]:
            if not m.get("enableOrderBook"):
                continue
            version = str(m.get("version") or "v1").lower()
            if "outcomes" not in m:
                failures.append("Gamma market missing 'outcomes'")
                break
            if version == "v2" and "positionIds" not in m:
                failures.append("Gamma v2 market missing 'positionIds'")
                break
            if version != "v2" and "clobTokenIds" not in m:
                failures.append("Gamma v1 market missing 'clobTokenIds'")
                break

    # 2. Data API v1 retirement (expect HTTP 410) & v2 cursor envelope (expect HTTP 200 {"data": [...]})
    v1_status, _ = _http_get("https://data-api.polymarket.com/trades?limit=1")
    if v1_status != 410:
        failures.append(f"Expected Data API v1 /trades HTTP 410, got HTTP {v1_status}")

    v2_status, v2_payload = _http_get("https://data-api.polymarket.com/v2/trades?limit=1")
    v2_rows = v2_payload.get("data") if isinstance(v2_payload, dict) else v2_payload
    if v2_status != 200 or not isinstance(v2_rows, list):
        failures.append(f"Data API v2 /v2/trades unexpected response: HTTP {v2_status}")

    # 3. Historical August 14, 2026 BTC 5m feeSchedule drift monitor
    aug_status, aug_market = _http_get(
        "https://gamma-api.polymarket.com/markets/slug/btc-updown-5m-1786665600"
    )
    if aug_status != 200 or not isinstance(aug_market, dict):
        failures.append(f"Gamma historical slug check failed: HTTP {aug_status}")
    else:
        rate = (aug_market.get("feeSchedule") or {}).get("rate")
        print(f"Observed Gamma feeSchedule.rate for 2026-08-14 BTC 5m slug: {rate!r} (historical actual=0.07)")

    if failures:
        print("Upstream contract probe FAILED:", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1

    print("Upstream contract probe passed (Gamma keyset + Data API v2 + historical slug reachable).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
