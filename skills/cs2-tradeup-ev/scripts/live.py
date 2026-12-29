"""Read-only, bounded ECO collection and final listing verification."""

import sys
import time
from datetime import datetime, timezone
from decimal import Decimal as D
from collections import defaultdict

from auto_recipe import GLOVES, candidates, catalog, inventory, solve, tick
from eco_quotes import lookup

GRADES = ("Factory New", "Minimal Wear", "Field-Tested", "Well-Worn", "Battle-Scarred")
LIMITS = tuple(map(D, ("0", ".07", ".15", ".38", ".45", "1")))


def requests_for(skin, lo, hi):
    if skin.get("no_float"):
        yield skin["name"], None, None
        return
    for level, start, end in zip(GRADES, LIMITS, LIMITS[1:]):
        low = max(start, lo, skin["min"])
        high = min(end, hi, skin["max"])
        if low < high:
            yield f"{skin['name']} ({level})", low, high


def batch(fetch, tasks, label, notify=None):
    failures = []
    for j, (skin, market, low, high) in enumerate(tasks, 1):
        if notify:
            notify(label, j, len(tasks), market)
        elif sys.stderr:
            print(f"{label} {j}/{len(tasks)} {market}", file=sys.stderr, flush=True)
        if j > 1:
            time.sleep(0.35)
        try:
            book = lookup(fetch, market, low, high, 30, include_ids=True)
        except RuntimeError as exc:
            failures.append((market, str(exc)))
            if notify:
                notify("skip", j, len(tasks), market)
            elif sys.stderr:
                print(f"Skipped {market} ({exc})", file=sys.stderr)
            if len(failures) == j == 3:
                raise RuntimeError("First three markets failed. Check access and connection") from exc
            continue
        for row in book["offers"]:
            if not skin.get("no_float") and str(row["paint_index"]) != str(skin["paint"]):
                continue
            if skin.get("no_float") and row["paint_index"] not in (None, 0, "0"):
                continue
            yield skin, market, row, book["as_of_utc"]
    if failures and not notify and sys.stderr:
        print(f"{len(failures)} incomplete market(s) excluded", file=sys.stderr)


def interval_tasks(skins, needed):
    tasks = []
    for name, bands in sorted(needed.items()):
        skin = skins[name]
        if skin.get("no_float"):
            tasks.append((skin, name, None, None))
            continue
        # Split disjoint groups of bands so irrelevant prices cannot fill any gap.
        remaining = sorted(bands)
        while remaining:
            first = last = remaining.pop(0)
            while remaining and remaining[0] == last + 1:
                last = remaining.pop(0)
            tasks.extend((skin, *t) for t in requests_for(skin, D(first) / 100, D(last + 1) / 100))
    return tasks


def input_record(skin, market, row, stamp):
    return dict(
        id=row["asset_id"],
        listing=row["listing_id"],
        market=market,
        name=skin["name"],
        price=row["price"],
        wear=row["wear"],
        utc=stamp,
    )


def verify(fetch, groups, source, skins, notify=None):
    wanted = {i["id"] for x in groups for i in x["inputs"]}
    bands = defaultdict(set)
    for key in wanted:
        item = source[key]
        bands[item["name"]].add(tick(item["wear"]))
    confirmed = {}
    for skin, market, row, stamp in batch(fetch, interval_tasks(skins, bands), "verify", notify):
        key = row["asset_id"]
        if key not in wanted:
            continue
        actual = input_record(skin, market, row, stamp)
        if all(actual[k] == source[key][k] for k in ("name", "listing", "market", "wear", "price")):
            confirmed[key] = stamp
    return confirmed, wanted - confirmed.keys()


def collect(fetch, mode, keys, config, *, notify=None, check=None):
    pools = catalog(mode)
    if not keys or set(keys) - pools.keys():
        raise ValueError("Unknown pool. Check --list")
    if mode == "gold" and (
        not set(GLOVES) <= set(keys) or not any(pools[k]["kind"] == "knife" for k in keys)
    ):
        raise ValueError("Gold needs 死手,二代,三代 and at least one knife pool")
    if mode == "gold" and "一代" in keys:
        raise ValueError("The three-generation preset does not use 一代")
    if mode == "pink" and len(keys) > 8:
        raise ValueError("Use up to eight pink collections per live run")
    start = time.monotonic()
    opened = datetime.now(timezone.utc).isoformat()
    tasks = []
    skins = {}
    for k in keys:
        for s in pools[k]["inputs"]:
            skins[s["name"]] = s
            cap = D(".18") if k in GLOVES and mode == "gold" else D(".11")
            if mode == "pink":
                cap = max(D(".23"), s["min"] + D(".11"))
            tasks.extend((s, *t) for t in requests_for(s, D(0), cap))
    source = {}
    for s, market, row, stamp in batch(fetch, tasks, "inputs", notify):
        key = row["asset_id"]
        if key == "0":
            continue
        if key in source:
            raise ValueError("Duplicate input across markets. Refresh the snapshot")
        source[key] = input_record(s, market, row, stamp)
    outputs = {x["name"]: x for k in keys for x in pools[k]["outcomes"]}
    quotes = {}
    attempted = defaultdict(set)
    removed = 0
    for turn in range(3):
        remaining = dict(source)
        plan = []
        tally = defaultdict(int)
        alternatives = []
        for slot in range(config["count"]):
            if notify:
                notify("search", slot + 1, config["count"], "")
            ent = inventory(remaining.values(), pools)
            needed = defaultdict(set)
            for _, _, branches in candidates(
                mode, ent, pools, config["budget"], config["mix"], config["max_glove"], check=check
            ):
                for o in branches:
                    if o["band"] not in attempted[o["name"]]:
                        needed[o["name"]].add(o["band"])
            tasks = interval_tasks(outputs, needed)
            for s, _, row, stamp in batch(fetch, tasks, "outcomes", notify):
                band = None if s.get("no_float") else tick(row["wear"])
                key = s["name"], band
                if key not in quotes or row["price"] < quotes[key]["price"]:
                    quotes[key] = dict(name=s["name"], band=band, price=row["price"], utc=stamp)
            for k, bands in needed.items():
                attempted[k].update(bands)
            if notify:
                notify("rank", slot + 1, config["count"], "")
            result = solve(
                mode, remaining.values(), quotes.values(), check=check, **dict(config, count=1)
            )
            for key, v in result["stats"].items():
                tally[key] += v
            if slot == 0:
                alternatives = result["alternatives"]
            if not result["plan"]:
                break
            choice = result["plan"][0]
            plan.append(choice)
            for i in choice["inputs"]:
                del remaining[i["id"]]
        report = dict(
            mode=mode,
            budget=config["budget"],
            sort=config["sort"],
            stats=dict(tally),
            plan=plan,
            alternatives=alternatives,
        )
        groups = report["plan"] + report["alternatives"]
        confirmed, bad = verify(fetch, groups, source, skins, notify)
        if not bad:
            break
        if notify:
            notify("changed", len(bad), turn + 1, "")
        removed += len(bad)
        for key in bad:
            del source[key]
        if turn == 2:
            for key in ("plan", "alternatives"):
                report[key] = [r for r in report[key] if not any(i["id"] in bad for i in r["inputs"])]
    if time.monotonic() - start >= 1800:
        raise RuntimeError("Snapshot exceeded 30 minutes. Reduce the pool list and retry")
    for r in report["plan"] + report["alternatives"]:
        for i in r["inputs"]:
            i.update(verified_utc=confirmed[i["id"]], listing=source[i["id"]]["listing"])
        for o in r["outcomes"]:
            o["quoted_utc"] = quotes[o["name"], o["band"]]["utc"]
    report.update(
        source="ECO asks",
        started_utc=opened,
        finished_utc=datetime.now(timezone.utc).isoformat(),
        removed=removed,
        pools=keys,
    )
    return report
