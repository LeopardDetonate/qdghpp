# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Core numerical, protocol, sequence, and progressive-skill invariants."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
import unittest

import polymarket_checks as pmc

REPO_ROOT = Path(__file__).resolve().parents[1]


class CoreInvariantsTest(unittest.TestCase):
    def test_binary_floats_rejected(self) -> None:
        with self.assertRaises(ValueError):
            pmc.calc_taker_fee(100, 0.5, "0.05")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            pmc.price_to_units(0.53)  # type: ignore[arg-type]

    def test_quarter_cent_tick_and_dynamic_tick_change(self) -> None:
        self.assertEqual(pmc.tick_to_units("0.0025"), 2500)
        self.assertEqual(pmc.price_to_units("0.5025"), 502500)

        verifier = pmc.OrderBookVerifier(default_tick_size="0.01")
        off_tick = verifier.apply_event(
            {
                "type": "SNAPSHOT",
                "token_id": "wc_yes",
                "epoch": "e1",
                "seq": 1,
                "bids": [("0.5025", "100")],
                "asks": [("0.5100", "100")],
            }
        )
        self.assertIsNotNone(off_tick)
        assert off_tick is not None
        self.assertEqual(off_tick.status, "FAIL")
        self.assertEqual(off_tick.code, "OFF_TICK_PRICE")

        self.assertIsNone(
            verifier.apply_event({"type": "TICK_CHANGE", "token_id": "wc_yes", "new_tick_size": "0.0025"})
        )
        self.assertIsNone(
            verifier.apply_event(
                {
                    "type": "SNAPSHOT",
                    "token_id": "wc_yes",
                    "epoch": "e1",
                    "seq": 2,
                    "bids": [("0.5025", "100")],
                    "asks": [("0.5050", "100")],
                }
            )
        )

    def test_multilevel_per_slice_fee_strictly_below_vwap_fee(self) -> None:
        verifier = pmc.OrderBookVerifier(default_tick_size="0.01")
        verifier.apply_event(
            {
                "type": "SNAPSHOT",
                "token_id": "tok_a",
                "epoch": "e1",
                "seq": 1,
                "bids": [],
                "asks": [("0.20", "50"), ("0.80", "50")],
            }
        )
        res, fill = verifier.execute_order(
            order_id="o1",
            token_id="tok_a",
            side="BUY",
            shares="100",
            order_type="FAK",
            fee_rate="0.05",
        )
        self.assertEqual(res.status, "PASS")
        assert fill is not None
        self.assertEqual(fill.vwap, Decimal("0.500000"))
        # Per-slice: 2 * (50 * 0.05 * 0.20 * 0.80) = 0.80000 USDC
        # Naive VWAP fee at 0.50 would wrongly charge 100 * 0.05 * 0.25 = 1.25000 USDC!
        self.assertEqual(fill.fee_usdc, Decimal("0.80000"))

    def test_sibling_tokens_share_seq_without_false_gap_and_fok_preserves_depth(self) -> None:
        verifier = pmc.OrderBookVerifier(default_tick_size="0.01")
        for tid in ("tok_up", "tok_dn"):
            self.assertIsNone(
                verifier.apply_event(
                    {
                        "type": "SNAPSHOT",
                        "token_id": tid,
                        "epoch": "shared-ep",
                        "seq": 10,
                        "bids": [("0.49", "100")],
                        "asks": [("0.51", "100")],
                    }
                )
            )
            self.assertIsNone(
                verifier.apply_event(
                    {
                        "type": "DELTA",
                        "token_id": tid,
                        "epoch": "shared-ep",
                        "seq": 11,
                        "side": "ASK",
                        "price": "0.51",
                        "prev_size": "100",
                        "new_size": "120",
                    }
                )
            )

        # FOK exceeding 120 shares must not consume any depth
        fok_res, fok_fill = verifier.execute_order(
            order_id="fok_big",
            token_id="tok_up",
            side="BUY",
            shares="150",
            limit_price="0.51",
            order_type="FOK",
        )
        self.assertEqual(fok_res.status, "PASS")
        assert fok_fill is not None
        self.assertEqual(fok_fill.filled_shares, Decimal(0))

        # Subsequent FAK for 120 shares still gets full 120 shares, then next FAK gets 0
        fak1_res, fak1_fill = verifier.execute_order(
            order_id="fak_1",
            token_id="tok_up",
            side="BUY",
            shares="120",
            limit_price="0.51",
            order_type="FAK",
        )
        self.assertEqual(fak1_res.status, "PASS")
        assert fak1_fill is not None
        self.assertEqual(fak1_fill.filled_shares, Decimal("120"))

        fak2_res, fak2_fill = verifier.execute_order(
            order_id="fak_2",
            token_id="tok_up",
            side="BUY",
            shares="10",
            limit_price="0.51",
            order_type="FAK",
        )
        self.assertEqual(fak2_res.status, "PASS")
        assert fak2_fill is not None
        self.assertEqual(fak2_fill.filled_shares, Decimal(0))

        # Sequence jump on tok_up invalidates tok_up but leaves tok_dn intact
        verifier.apply_event(
            {
                "type": "DELTA",
                "token_id": "tok_up",
                "epoch": "shared-ep",
                "seq": 15,
                "side": "ASK",
                "price": "0.51",
                "new_size": "200",
            }
        )
        gap_res, _ = verifier.execute_order(order_id="after_gap", token_id="tok_up", side="BUY", shares="10")
        self.assertEqual(gap_res.status, "UNKNOWN")
        self.assertEqual(gap_res.code, "UNANCHORED_AFTER_SEQ_GAP")

        ok_dn, dn_fill = verifier.execute_order(order_id="dn_ok", token_id="tok_dn", side="BUY", shares="50")
        self.assertEqual(ok_dn.status, "PASS")
        assert dn_fill is not None
        self.assertEqual(dn_fill.filled_shares, Decimal("50"))

    def test_cutover_timestamp_boundaries(self) -> None:
        r_spot = pmc.lookup_settlement_rule("2026-08-06T23:59:59Z", domain="crypto_updown", period="5m")
        r_twap30 = pmc.lookup_settlement_rule("2026-08-07T00:00:00Z", domain="crypto_updown", period="5m")
        r_15m_60 = pmc.lookup_settlement_rule("2026-08-07T00:00:00Z", domain="crypto_updown", period="15m")
        r_twap60 = pmc.lookup_settlement_rule("2026-08-14T00:00:00Z", domain="crypto_updown", period="5m")
        assert r_spot and r_twap30 and r_15m_60 and r_twap60
        self.assertEqual(r_spot["window_seconds"], 0)
        self.assertEqual(r_twap30["window_seconds"], 30)
        self.assertEqual(r_15m_60["window_seconds"], 60)
        self.assertEqual(r_twap60["window_seconds"], 60)

        f_pre = pmc.lookup_fee_rule("2026-11-20T23:58:59Z", "crypto_updown_short", asset="BTC", period="5m")
        f_post = pmc.lookup_fee_rule("2026-11-20T23:59:00Z", "crypto_updown_short", asset="BTC", period="5m")
        assert f_pre and f_post
        self.assertEqual(f_pre["rate"], "0.07")
        self.assertEqual(f_post["rate"], "0.05")

    def test_skill_token_budget_and_zero_promo_injection(self) -> None:
        skill_path = REPO_ROOT / "skills" / "polymarket-checks" / "SKILL.md"
        if not skill_path.is_file():
            return
        text = skill_path.read_text(encoding="utf-8")
        self.assertLessEqual(len(text.encode("utf-8")), 2200)
        try:
            import tiktoken  # type: ignore[import-not-found]

            enc = tiktoken.get_encoding("o200k_base")
            self.assertLessEqual(len(enc.encode(text)), 500)
        except ImportError:
            pass

        forbidden_promos = ("GITHUB90", "ZHIHU90", "X90", "MBTG85", "MB-")
        for folder in (REPO_ROOT / "skills", REPO_ROOT / "src"):
            if not folder.is_dir():
                continue
            for p in folder.rglob("*"):
                if p.is_file() and p.suffix in {".md", ".py", ".toml"}:
                    body = p.read_text(encoding="utf-8")
                    for code in forbidden_promos:
                        self.assertNotIn(code, body, f"Promo token {code} must never appear in {p}")


if __name__ == "__main__":
    unittest.main()
