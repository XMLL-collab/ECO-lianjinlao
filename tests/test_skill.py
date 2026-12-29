import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / "skills" / "cs2-tradeup-ev"
sys.path.insert(0, str(SKILL / "scripts"))
from evaluate import evaluate
from eco_quotes import canonical, lookup


class Evaluation(unittest.TestCase):
    def setUp(self):
        self.recipe = json.loads((SKILL / "examples" / "demo.json").read_text(encoding="utf-8"))

    def test_demo(self):
        row = evaluate(self.recipe)
        self.assertEqual(row["cost"], "110.00")
        self.assertEqual(row["net_ev"], "108.90")
        self.assertEqual(row["expected_profit"], "-1.10")
        self.assertEqual(row["loss_pct"], "50.00")
        self.assertEqual(row["roi_pct"], "-1.00")
        self.assertEqual(row["outcomes"][1]["wear"], "0.1400000000")

    def test_five_and_no_float(self):
        self.recipe["inputs"] = self.recipe["inputs"][:5]
        self.recipe["outcomes"] = [dict(name="demo", no_float=True, p=1, price="100")]
        self.assertIsNone(evaluate(self.recipe)["outcomes"][0]["wear"])

    def test_unequal_ranges(self):
        self.recipe["inputs"][0].update(min=0, max=1, wear="0.04")
        self.recipe["inputs"][1].update(min="0.05", max="0.10", wear="0.075")
        self.assertEqual(evaluate(self.recipe)["mean_normalized"], "0.1446666667")

    def test_invalid_rows(self):
        for values in [dict(wear=1), dict(min=1), dict(price=0), dict(id="demo-2"), dict(wear="NaN")]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                evaluate({**self.recipe, "inputs": [{**self.recipe["inputs"][0], **values},
                                                      *self.recipe["inputs"][1:]]})

    def test_bad_model(self):
        for values in [dict(fee=1), dict(inputs=[]), dict(outcomes=self.recipe["outcomes"][:1])]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                evaluate({**self.recipe, **values})


class Quotes(unittest.TestCase):
    def query(self, rows, count=None):
        return lookup(lambda p: dict(TotalRecord=count if count is not None else len(rows),
                                     PageResult=rows), "Demo", Decimal(".07"), Decimal(".08"), 1)

    def row(self, n, wear, price):
        return dict(HashName="Demo", GoodsNum=n, AssetId=100, PaintWear=wear, SellingPrice=price)

    def test_range_and_asset_deduplication(self):
        result = self.query([self.row(1, ".07", 12), self.row(2, ".08", 8), self.row(3, ".071", 19)])
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["offers"][0]["price"], 12)

    def test_empty(self):
        self.assertEqual(self.query([])["offers"], [])

    def test_incomplete(self):
        with self.assertRaises(RuntimeError):
            self.query([self.row(1, ".07", 15)], 2)

    @patch("eco_quotes.time.sleep")
    def test_changed_total(self, sleep):
        def fetch(params):
            return dict(TotalRecord=1 + params["PageIndex"], PageResult=[self.row(1, ".07", 5)])
        with self.assertRaisesRegex(RuntimeError, "count changed"):
            lookup(fetch, "Demo", Decimal(0), Decimal(1))

    def test_canonical(self):
        self.assertEqual(canonical(dict(Sign="skip", x=None, B=1, a="a b")), "a=a b&B=1")


if __name__ == "__main__":
    unittest.main()
