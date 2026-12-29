"""Generate five-red or ten-pink contracts from a market snapshot."""

import argparse
import json
import math
import sys
import struct
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from itertools import combinations, combinations_with_replacement, product
from pathlib import Path

from evaluate import bounds, evaluate, number, price

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
GLOVES = ("死手", "二代", "三代")
SIZES = {"gold": 5, "pink": 10}
EXACT_LIMIT = 2000
FRONT_LIMIT = 180


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), parse_float=Decimal)


def catalog(mode):
    return read(ROOT / "catalog.json")[mode]


def tick(value):
    return min(99, int(value * 100))


def f32(value):
    return struct.unpack("f", struct.pack("f", float(value)))[0]


def inventory(rows, pools):
    skins = {s["name"]: (k, s) for k, p in pools.items() for s in p["inputs"]}
    result = {}
    for row in rows:
        key = row["id"]
        if not isinstance(key, str) or not key.strip() or key.strip() != key or key in result:
            raise ValueError("Every asset needs a unique nonempty ID")
        if row["name"] not in skins:
            raise ValueError("Unknown material for this mode")
        k, skin = skins[row["name"]]
        lo, hi = bounds(skin)
        wear = number(row["wear"])
        amount = price(row) * 100
        if not lo <= wear <= hi or amount.denominator != 1:
            raise ValueError("Invalid input wear or fractional cents")
        normalized = (Fraction(wear) - Fraction(lo)) / (Fraction(hi) - Fraction(lo))
        result[key] = dict(
            skin,
            id=key,
            pool=k,
            wear=wear,
            price=number(row["price"]),
            norm=normalized,
            cents=int(amount),
        )
    return result


def index_quotes(quotes, pools):
    skins = {s["name"]: s for pool in pools.values() for s in pool["outcomes"]}
    table = {}
    for row in quotes:
        name, band = row["name"], row["band"]
        skin = skins[name]
        if skin.get("no_float"):
            if band is not None:
                raise ValueError("Expected null band on a plain knife")
        elif type(band) is not int or not 0 <= band <= 99:
            raise ValueError("Expected a band number from 0 to 99")
        key = name, band
        if key in table:
            raise ValueError("Use one price per skin and band")
        price(row)
        table[key] = number(row["price"])
    return table


def pareto(rows):
    """Increasing normalized wear, decreasing cost. Bound large frontiers."""
    result = []
    for row in sorted(rows):
        if not result or row[1] < result[-1][1]:
            result.append(row)
    if len(result) > FRONT_LIMIT:
        return [result[i * (len(result) - 1) // (FRONT_LIMIT - 1)] for i in range(FRONT_LIMIT)]
    return result


def pool_dp(items, slots, budget):
    dp = [[(0.0, 0, ())]] + [[] for _ in range(slots)]
    cheapest = []
    for norm, cents, key in sorted((float(x["norm"]), x["cents"], x["id"]) for x in items):
        if len(cheapest) == slots and cheapest[-1] <= cents:
            continue
        cheapest = sorted(cheapest + [cents])[:slots]
        # Descending counts prevent the same listing being spent twice.
        for n in range(len(cheapest), 0, -1):
            dp[n] = pareto(
                dp[n]
                + [(v + norm, c + cents, ids + (key,)) for v, c, ids in dp[n - 1] if c + cents <= budget]
            )
    return dp


def compositions(n, count):
    for cuts in combinations(range(1, n), count - 1):
        yield tuple(b - a for a, b in zip((0,) + cuts, cuts + (n,)))


def allocations(mode, groups, pools, mix):
    keys = sorted(groups)
    if mode == "gold":
        if not set(GLOVES).issubset(keys):
            return
        knives = [k for k in keys if pools[k]["kind"] == "knife"]
        for pair in combinations_with_replacement(sorted([*GLOVES, *knives]), 2):
            if any(k in knives for k in pair):
                yield dict(Counter(GLOVES + pair))
    else:
        for count in range(1, min(mix, len(keys)) + 1):
            for pools_used in combinations(keys, count):
                for parts in compositions(10, count):
                    yield dict(zip(pools_used, parts))


def front_rows(groups, counts, budget, cache, slots):
    parts = []
    for k, n in counts.items():
        if k not in cache:
            cache[k] = pool_dp(groups[k], slots, budget)
        parts.append(cache[k][n])
    parts.sort(key=len)
    left = parts[0]
    for right in parts[1:]:
        left = pareto((v + w, c + d, a + b) for v, c, a in left for w, d, b in right if c + d <= budget)
    for _, _, ids in left:
        yield ids


def predict(items, counts, pools):
    """Use exact normalized fractions and check the same order at binary32 precision."""
    size = len(items)
    avg = sum(x["norm"] for x in items) / size
    total = 0
    for x in items:
        lo = f32(x["min"])
        total = f32(total + f32(f32(f32(x["wear"]) - lo) / f32(f32(x["max"]) - lo)))
    branches = []
    by_range = {}
    for k, n in counts.items():
        outcomes = pools[k]["outcomes"]
        p = str(Fraction(n, size * len(outcomes)))
        for s in outcomes:
            band = None
            if not s.get("no_float"):
                span = (s["min"], s["max"])
                if span in by_range:
                    branches.append(dict(s, pool=k, band=by_range[span], p=p))
                    continue
                lo, hi = map(Fraction, span)
                y = lo + (hi - lo) * avg
                band = tick(y)
                for a in (f32(total / size), f32(avg)):
                    estimate = f32(f32(lo) + f32(a * f32(f32(hi) - f32(lo))))
                    if tick(estimate) != band:
                        return None
                by_range[span] = band
            branches.append(dict(s, pool=k, band=band, p=p))
    return avg, branches


def candidates(mode, ent, pools, budget=2000, mix=2, max_glove="0.14999", stats=None, check=None):
    budget = number(budget) * 100
    limit = Fraction(number(max_glove))
    if (
        budget <= 0
        or budget != int(budget)
        or not 1 <= mix <= 3
        or not Fraction("0.07") <= limit < Fraction("0.15")
    ):
        raise ValueError("Check budget, mix or max_glove")
    budget = int(budget)
    groups = defaultdict(list)
    for x in ent.values():
        if x["cents"] > budget:
            continue
        if mode == "gold":
            cap = Decimal(".18" if pools[x["pool"]]["kind"] == "glove" else ".11")
            if x["wear"] >= cap:
                continue
        groups[x["pool"]].append(x)
    cache = {}
    if stats is None:
        stats = Counter()
    for counts in allocations(mode, groups, pools, mix):
        if check:
            check()
        ways = math.prod(math.comb(len(groups[k]), n) for k, n in counts.items())
        if not ways:
            continue
        if ways <= EXACT_LIMIT:
            stats["exact_allocations"] += 1
            parts = [combinations([x["id"] for x in groups[k]], n) for k, n in counts.items()]
            options = (sum(segments, ()) for segments in product(*parts))
        else:
            stats["pruned_allocations"] += 1
            options = front_rows(groups, counts, budget, cache, SIZES[mode])
        best = {}
        for ids in options:
            stats["examined"] += 1
            items = [ent[key] for key in ids]
            cents = sum(x["cents"] for x in items)
            if cents > budget:
                continue
            if mode == "gold":
                glove = Fraction(".06") + Fraction(".74") * sum(x["norm"] for x in items) / 5
                if not Fraction(".07") <= glove <= limit:
                    continue
            result = predict(items, counts, pools)
            if result is None:
                stats["unstable"] += 1
                continue
            avg, branches = result
            key = tuple(x["band"] for x in branches)
            if key not in best or (cents, avg) < best[key][:2]:
                best[key] = (cents, avg, ids, branches)
        for _, _, ids, branches in best.values():
            yield counts, ids, branches


def rank(rows, ent, table, fee, sort, stats):
    best = {}
    fee = number(fee)
    if not 0 <= fee < 1 or sort not in ("roi", "profit", "risk", "cost"):
        raise ValueError("Check fee and sort order")
    for counts, ids, branches in rows:
        stats["candidate_bands"] += 1
        if any((x["name"], x["band"]) not in table for x in branches):
            stats["unpriced"] += 1
            continue
        stats["priced"] += 1
        result = [dict(x, price=table[x["name"], x["band"]]) for x in branches]
        items = [{k: v for k, v in ent[key].items() if k not in ("norm", "cents")} for key in ids]
        cost = sum(price(i) for i in items)
        net = [(Fraction(x["p"]), price(x) * (1 - Fraction(fee))) for x in result]
        delta = sum(p * v for p, v in net) - cost
        risk = sum(p for p, v in net if v < cost)
        metrics = dict(roi=delta / cost, profit=delta, risk=-risk, cost=-cost)
        key = tuple(counts.items())
        score = (metrics[sort], delta / cost, -risk, -cost)
        if key in best and best[key][0] >= score:
            continue
        recipe = dict(inputs=items, outcomes=result, fee=fee)
        summary = evaluate(recipe)
        for o, x in zip(summary["outcomes"], result):
            o.update(pool=x["pool"], band=x["band"], zh=x["zh"])
        summary.update(counts=counts, inputs=items, fee=fee)
        best[key] = (score, summary)
    return [s for _, s in sorted(best.values(), key=lambda pair: pair[0], reverse=True)]


def solve(
    mode,
    inputs,
    quotes,
    *,
    budget=2000,
    mix=2,
    max_glove=".14999",
    fee=0,
    sort="roi",
    top=5,
    count=1,
    check=None,
):
    if not 1 <= count <= 20 or not 1 <= top <= 30:
        raise ValueError("Use count 1-20 and top 1-30")
    pools = catalog(mode)
    ent = inventory(inputs, pools)
    table = index_quotes(quotes, pools)
    source = Counter()
    plan = []
    alternatives = []
    for turn in range(count):
        rows = candidates(mode, ent, pools, budget, mix, max_glove, source, check)
        ordered = rank(rows, ent, table, fee, sort, source)
        if not ordered:
            break
        if turn == 0:
            alternatives = ordered[1:top]
        plan.append(ordered[0])
        for x in ordered[0]["inputs"]:
            del ent[x["id"]]
    return dict(
        mode=mode, budget=budget, sort=sort, stats=dict(source), plan=plan, alternatives=alternatives
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=SIZES)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Run the bundled synthetic scenario")
    source.add_argument("--snapshot", type=Path, help="Read user supplied input and outcome quotes")
    source.add_argument("--live", action="store_true", help="Query ECO with your own credentials")
    source.add_argument("--list", action="store_true", help="Show pool names and input skins")
    parser.add_argument("--pools", help="Comma-separated pool names for live quotes")
    parser.add_argument("--budget", type=number, default=2000)
    parser.add_argument("--fee", type=number, default=0)
    parser.add_argument("--max-glove", type=number, default=Decimal(".14999"))
    parser.add_argument("--mix", type=int, choices=[1, 2, 3], default=2, help="Max collections for pink")
    parser.add_argument("--count", type=int, default=1, help="Greedy disjoint plan length")
    parser.add_argument(
        "--top", type=int, default=5, help="First-round choices including the plan leader"
    )
    parser.add_argument("--sort", choices=["roi", "profit", "risk", "cost"], default="roi")
    parser.add_argument("--out", type=Path, help="Write a new .html or .json report")
    a = parser.parse_args(argv)
    config = {k: getattr(a, k) for k in ("budget", "mix", "max_glove", "fee", "sort", "top", "count")}
    if a.pools and not a.live:
        parser.error("--pools only applies to --live")
    if a.list:
        for k, pool in catalog(a.mode).items():
            print(k, " / ".join(s["zh"] for s in pool["inputs"]))
        return
    if a.out and a.out.suffix.lower() not in (".html", ".json"):
        parser.error("--out must end in .json or .html")
    if a.out and a.out.exists():
        parser.error("Choose a new report path")
    if a.live:
        from live import collect
        from eco_quotes import make_client

        if not a.pools:
            parser.error("Choose --pools explicitly. Use --list to see names")
        keys = list(dict.fromkeys(k.strip() for k in a.pools.replace("，", ",").split(",")))
        solve(a.mode, [], [], **config)
        report = collect(make_client(), a.mode, keys, config)
    else:
        path = ROOT / "examples" / (a.mode + ".json") if a.demo else a.snapshot
        doc = read(path)
        if doc["mode"] != a.mode:
            raise ValueError("Snapshot mode mismatch")
        report = solve(a.mode, doc["inputs"], doc["quotes"], **config)
        report["source"] = "synthetic demo" if a.demo else "offline snapshot, unverified"
    text = json.dumps(report, default=str, ensure_ascii=False, indent=2)
    if a.out:
        if a.out.suffix.lower() == ".html":
            from report import page

            text = page(report)
        with a.out.open("x", encoding="utf-8") as f:
            f.write(text + "\n")
        print(a.out, report["source"], "plan", len(report["plan"]))
        for row in report["plan"]:
            print(row["counts"], "cost", row["cost"], "ROI %", row["roi_pct"], "loss %", row["loss_pct"])
    else:
        print(text)
    if not report["plan"]:
        print(
            "No fully priced contract. Check pool coverage, budget, bands and filters.", file=sys.stderr
        )


if __name__ == "__main__":
    try:
        main()
    except ImportError:
        sys.exit("Check the skill directory and install requirements.txt for live mode")
    except KeyError as e:
        sys.exit(f"Missing field, skin or environment setting: {e}")
    except (TypeError, ValueError, InvalidOperation, OSError, RuntimeError, AttributeError) as e:
        sys.exit(f"Cannot generate recipes: {e}")
