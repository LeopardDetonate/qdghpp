# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""CLI integration tests: demo, selftest, stdin, JSONL, L2 replay, and external third-party CSVs."""

from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from polymarket_checks.cli import main

REPO_ROOT = Path(__file__).resolve().parents[1]


class CliIntegrationTest(unittest.TestCase):
    def _run_cli(self, argv: list[str], stdin_data: str | None = None) -> tuple[int, str]:
        buf = io.StringIO()
        old_stdin = io.StringIO(stdin_data) if stdin_data is not None else None
        with contextlib.redirect_stdout(buf):
            if old_stdin is not None:
                import sys

                prev = sys.stdin
                sys.stdin = old_stdin
                try:
                    rc = main(argv)
                finally:
                    sys.stdin = prev
            else:
                rc = main(argv)
        return rc, buf.getvalue()

    def test_demo_and_selftest_json(self) -> None:
        rc_demo, out_demo = self._run_cli(["demo", "--json"])
        self.assertEqual(rc_demo, 0)
        payload = json.loads(out_demo)
        self.assertEqual(payload["vector_suite"]["total"], 44)
        self.assertEqual(payload["vector_suite"]["counts"]["FAIL"], 0)

        rc_self, out_self = self._run_cli(["selftest", "--json"])
        self.assertEqual(rc_self, 0)
        s_payload = json.loads(out_self)
        self.assertEqual(s_payload["counts"]["PASS"], 44)

    def test_external_third_party_csv_with_custom_toml_map(self) -> None:
        """Verify non-Millibook external bot export with custom headers and zero Millibook schema fields."""
        external_csv = (
            "ext_tx,exec_iso,mkt_group,ticker,window_str,order_dir,contracts,fill_px,commission_usd\n"
            "bot_001,2026-07-05T18:00:00Z,sports,NBA,match,BUY,200,0.40,1.44000\n"
            "bot_002,2026-07-12T18:00:00Z,sports,NBA,match,BUY,200,0.40,1.44000\n"
        )
        mapping_toml = (
            "[columns]\n"
            'trade_id = "ext_tx"\n'
            'trade_time = "exec_iso"\n'
            'category = "mkt_group"\n'
            'asset = "ticker"\n'
            'period = "window_str"\n'
            'side = "order_dir"\n'
            'shares = "contracts"\n'
            'price = "fill_px"\n'
            'claimed_fee = "commission_usd"\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            csv_p = tdir / "third_party_bot.csv"
            map_p = tdir / "columns.toml"
            csv_p.write_text(external_csv, encoding="utf-8")
            map_p.write_text(mapping_toml, encoding="utf-8")

            rc, out = self._run_cli(["check", str(csv_p), "--map", str(map_p), "--latency-ms", "-1", "--json"])
            # bot_001 (2026-07-05 sports rate=0.03 -> 200*0.03*0.24 = 1.44000) PASS
            # bot_002 (2026-07-12 sports rate=0.05 -> 200*0.05*0.24 = 2.40000 != 1.44000) FAIL
            self.assertEqual(rc, 1)
            rep = json.loads(out)
            self.assertEqual(rep["counts"]["PASS"], 1)
            self.assertEqual(rep["counts"]["FAIL"], 1)
            codes = [r["code"] for r in rep["results"]]
            self.assertEqual(codes, ["FEE_OK", "HISTORICAL_FEE_MISMATCH"])

    def test_stdin_jsonl_and_l2_book_events_replay(self) -> None:
        book_events = [
            {
                "type": "SNAPSHOT",
                "token_id": "tok_yes",
                "epoch": "e1",
                "seq": 1,
                "bids": [["0.48", "200"]],
                "asks": [["0.50", "150"]],
            }
        ]
        jsonl_rows = (
            json.dumps(
                {
                    "trade_id": "stdin_1",
                    "trade_time": "2026-12-18T10:00:00Z",
                    "category": "crypto_updown_short",
                    "asset": "BTC",
                    "period": "5m",
                    "token_id": "tok_yes",
                    "side": "BUY",
                    "shares": "100",
                    "price": "0.50",
                    "claimed_fee": "1.25000",
                }
            )
            + "\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            book_p = Path(tmp) / "l2.json"
            book_p.write_text(json.dumps(book_events), encoding="utf-8")
            rc, out = self._run_cli(
                ["check", "-", "--book-events", str(book_p), "--json"],
                stdin_data=jsonl_rows,
            )
            self.assertEqual(rc, 0)
            rep = json.loads(out)
            self.assertEqual(rep["counts"]["FAIL"], 0)
            self.assertEqual(rep["counts"]["UNKNOWN"], 0)
            self.assertEqual(rep["counts"]["PASS"], 2)


if __name__ == "__main__":
    unittest.main()
