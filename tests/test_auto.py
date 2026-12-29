"""Network-free regression tests for both search modes and the ECO pipeline."""

import io
import sys
import unittest
from contextlib import redirect_stderr
from decimal import Decimal as D
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1] / "skills" / "cs2-tradeup-ev"
sys.path.insert(0, str(SKILL / "scripts"))
import auto_recipe as app
import live
from eco_quotes import lookup
from report import page


def demo(mode, **options):
    data = app.read(SKILL / "examples" / (mode + ".json"))
    return app.solve(mode, data["inputs"], data["quotes"], **options)


class Auto(unittest.TestCase):
    def test_pools(self):
        for mode in ("gold", "pink"):
            seen = set()
            for pool in app.catalog(mode).values():
                self.assertTrue(pool["inputs"] and pool["outcomes"])
                for item in pool["inputs"]:
                    self.assertNotIn(item["name"], seen)
                    seen.add(item["name"])
                for item in pool["outcomes"] + pool["inputs"]:
                    if not item.get("no_float"):
                        app.bounds(item)
                    self.assertNotIn("Doppler", item["name"])

    def test_plans(self):
        for mode, size in app.SIZES.items():
            r = demo(mode, count=2)
            self.assertEqual(len(r["plan"]), 2)
            used = set()
            for row in r["plan"]:
                ids = {i["id"] for i in row["inputs"]}
                self.assertEqual(len(ids), size)
                self.assertFalse(used & ids)
                used.update(ids)
                self.assertEqual(sum(Fraction(o["p"]) for o in row["outcomes"]), 1)
                self.assertEqual(sum(x["price"] for x in row["inputs"]), D(row["cost"]))
                if mode == "gold":
                    self.assertTrue(set(app.GLOVES) < set(row["counts"]))
                    for o in row["outcomes"]:
                        if o["pool"] in app.GLOVES:
                            self.assertTrue(D(".07") <= D(o["wear"]) <= D(".14999"))
            if mode == "pink":
                self.assertGreater(r["stats"]["pruned_allocations"], 0)
                self.assertEqual(r["plan"][0]["counts"], {"蛇噬": 6, "反冲": 4})

    def test_triple(self):
        pools = app.catalog("pink")
        inputs = []
        quotes = []
        for i, (pool, n) in enumerate([("蛇噬", 4), ("反冲", 3), ("阿努比斯", 3)]):
            material = pools[pool]["inputs"][0]
            for j in range(n):
                inputs.append(
                    dict(
                        name=material["name"],
                        id=f"{i}-{j}",
                        wear=material["min"] + (material["max"] - material["min"]) * D(".125"),
                        price=20,
                    )
                )
            for o in pools[pool]["outcomes"]:
                quotes.append(
                    dict(
                        name=o["name"],
                        band=app.tick(o["min"] + (o["max"] - o["min"]) * D(".125")),
                        price=205,
                    )
                )
        self.assertEqual(app.solve("pink", inputs, quotes, mix=2)["plan"], [])
        row = app.solve("pink", inputs, quotes, mix=3, budget=200)["plan"][0]
        self.assertEqual(row["cost"], "200.00")
        self.assertEqual(
            sorted(Fraction(x["p"]) for x in row["outcomes"]),
            sorted(map(Fraction, ["1/5", "1/5", "3/20", "3/20", "3/10"])),
        )
        self.assertFalse(app.solve("pink", inputs, quotes[:-1], mix=3)["plan"])
        self.assertFalse(app.solve("pink", inputs, quotes, mix=3, budget="199.99")["plan"])

    def test_fee_and_sort(self):
        base = demo("pink", mix=1, sort="cost")
        paid = demo("pink", mix=1, sort="cost", fee=".05")
        self.assertLess(D(paid["plan"][0]["net_ev"]), D(base["plan"][0]["net_ev"]))
        self.assertEqual(base["plan"][0]["inputs"], paid["plan"][0]["inputs"])
        self.assertTrue(all(len(x["counts"]) == 1 for x in base["plan"] + base["alternatives"]))

    def test_reject_duplicate(self):
        row = app.read(SKILL / "examples/pink.json")["inputs"][0]
        with self.assertRaises(ValueError):
            app.inventory([row, row], app.catalog("pink"))

    def test_missing_market_and_low_budget(self):
        data = app.read(SKILL / "examples/gold.json")
        r = app.solve("gold", data["inputs"], [])
        self.assertFalse(r["plan"])
        self.assertGreater(r["stats"]["unpriced"], 0)
        self.assertFalse(demo("gold", budget=99)["plan"])

    def test_html_escaped(self):
        r = demo("pink", mix=1)
        r["source"] = "<script>bad</script>"
        text = page(r)
        self.assertIn("&lt;script&gt;", text)
        self.assertNotIn("<script>", text)
        self.assertIn(r["plan"][0]["inputs"][0]["id"], text)

    def test_plain_market(self):
        def plain(params):
            self.assertNotIn("EndPaintWear", params)
            return dict(
                TotalRecord=1,
                PageResult=[
                    dict(HashName="plain", GoodsNum="G", AssetId=3, SellingPrice="700", PaintIndex=0)
                ],
            )

        self.assertIsNone(lookup(plain, "plain", None, None)["offers"][0]["wear"])

    @patch("time.sleep")
    def test_live_replacement(self, unused):
        pool = app.catalog("pink")["蛇噬"]
        material = pool["inputs"][0]
        visits = 0

        def fake(params):
            nonlocal visits
            market = params["HashName"]
            rows = []
            if market == material["name"] + " (Minimal Wear)":
                visits += 1
                for j in range(11):
                    if j == 0 and visits > 1:
                        continue
                    rows.append(
                        dict(
                            HashName=market,
                            GoodsNum=j + 11,
                            AssetId=j + 101,
                            PaintWear=".104",
                            SellingPrice=20 + j,
                            PaintIndex=material["paint"],
                        )
                    )
            for j, o in enumerate(pool["outcomes"]):
                if market.startswith(o["name"] + " ("):
                    rows.append(
                        dict(
                            HashName=market,
                            GoodsNum=501 + j,
                            AssetId=701 + j,
                            PaintWear=o["max"] * D(".104"),
                            SellingPrice=270,
                            PaintIndex=o["paint"],
                        )
                    )
            return dict(TotalRecord=len(rows), PageResult=rows)

        config = dict(budget=2000, mix=1, max_glove=".14999", fee=0, sort="roi", top=1, count=1)
        with redirect_stderr(io.StringIO()):
            r = live.collect(fake, "pink", ["蛇噬"], config)
        self.assertEqual(r["removed"], 1)
        self.assertEqual(len(r["plan"]), 1)
        self.assertTrue(all(i["verified_utc"] and i["id"] != "101" for i in r["plan"][0]["inputs"]))


if __name__ == "__main__":
    unittest.main()
