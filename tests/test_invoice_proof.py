import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from invoice_proof import graduated, reconcile


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "october.json"


class Audit(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(EXAMPLE.read_text(encoding="utf-8"))

    def rows(self):
        return {(r["account"], r["meter"]):r for r in reconcile(self.data)["lines"]}

    def test_graduated_boundaries(self):
        t = [(5,0),(10,3),(None,2)]
        self.assertEqual([graduated(q,t) for q in (0,5,6,10,11)], [0,0,3,15,17])

    def test_period_and_duplicates(self):
        r = reconcile(self.data)
        self.assertEqual(r["duplicate_events_ignored"], 1)
        self.assertEqual(r["unique_events_outside_window"], 1)
        self.assertEqual(self.rows()["studio","render"]["expected_units"], 15)

    def test_exclusive_end(self):
        self.data["end"] = "2026-10-31"
        self.assertEqual(self.rows()["studio","render"]["expected_units"], 8)

    def test_missing_extra_and_unknown_price(self):
        r = self.rows()
        self.assertIsNone(r["seasonal","analytics"]["estimated_cents"])
        self.assertEqual(r["seasonal","analytics"]["findings"], ["MISSING_PRICE_SCHEDULE"])
        self.assertIn("NO_METERED_USAGE", r["closed","storage"]["findings"])
        self.assertIn("MISSING_INVOICE_LINE", r["studio","storage"]["findings"])

    def test_overcharge(self):
        r = self.rows()["studio","render"]
        self.assertEqual(r["findings"], ["OVERCHARGE"])
        self.assertEqual(r["estimated_cents"], 40)
        self.assertEqual(r["billed_minus_estimate_cents"], 5)

    def test_undercharge_and_units_mismatch(self):
        self.data["invoice"][0].update(cents=30,units=14)
        self.assertEqual(self.rows()["studio","render"]["findings"], ["BILLED_UNITS_MISMATCH","UNDERCHARGE"])

    def test_conflicting_duplicate(self):
        self.data["events"][1]["units"] = 17
        with self.assertRaisesRegex(ValueError, "conflicting duplicate"):
            reconcile(self.data)

    def test_duplicate_invoice_line(self):
        self.data["invoice"].append(copy.deepcopy(self.data["invoice"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate invoice"):
            reconcile(self.data)

    def test_invalid_non_increasing_tier(self):
        self.data["prices"][0]["tiers"].insert(1,{"up_to":9,"cents_per_unit":1})
        with self.assertRaises(ValueError):
            reconcile(self.data)

    def test_input_order_does_not_matter(self):
        before = reconcile(self.data)
        for key in ("events", "prices", "invoice"):
            self.data[key].reverse()
        self.assertEqual(reconcile(self.data), before)

    def test_cli_demo_strict_writes_report(self):
        args = [sys.executable, str(ROOT / "invoice_proof.py"), str(EXAMPLE)]
        ok = subprocess.run(args, capture_output=True, text=True, check=False)
        strict = subprocess.run([*args, "--strict"], capture_output=True, text=True, check=False)
        self.assertEqual((ok.returncode, strict.returncode), (0,1))
        self.assertEqual(strict.stdout, ok.stdout)
        self.assertEqual(json.loads(strict.stdout)["lines_with_findings"], 4)
