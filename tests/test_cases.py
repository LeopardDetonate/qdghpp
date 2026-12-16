# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Verify all 44 bundled cross-language JSON test vectors and offline demo artifacts."""

from __future__ import annotations

import unittest

import polymarket_checks as pmc


class BundledCaseVectorsTest(unittest.TestCase):
    def test_all_44_vectors_pass(self) -> None:
        report = pmc.run_builtin_cases()
        self.assertFalse(report.has_failures, msg=str([r for r in report.results if r.status != "PASS"]))
        self.assertEqual(len(report.results), 44)
        self.assertEqual(report.counts["PASS"], 44)
        self.assertEqual(report.counts["FAIL"], 0)

    def test_individual_suite_counts(self) -> None:
        expected_counts = {
            "fees": 14,
            "identity": 8,
            "settlement": 7,
            "clocks": 8,
            "book": 7,
        }
        for name, expected in expected_counts.items():
            suite = pmc.load_case_suite(name)
            self.assertEqual(len(suite["cases"]), expected, f"Unexpected vector count in {name}.json")

    def test_demo_summary_consistency(self) -> None:
        demo = pmc.load_case_suite("demo_summary")
        self.assertEqual(demo["fee_case"]["historical_fee_usdc"], "1.75000")
        self.assertEqual(demo["fee_case"]["current_metadata_fee_usdc"], "0.25000")
        self.assertEqual(demo["execution_case"]["paired_comparable_signals"], 21)
        self.assertEqual(demo["settlement_case"]["spot_vs_twap60_flips"], 23)
        self.assertEqual(demo["settlement_case"]["comparable_rounds"], 287)


if __name__ == "__main__":
    unittest.main()
