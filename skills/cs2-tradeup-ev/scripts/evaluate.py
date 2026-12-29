"""Offline CS2 trade-up arithmetic. The caller supplies the full outcome model."""
import argparse
import json
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
from pathlib import Path


def number(value):
    result = Decimal(str(value))
    if not result.is_finite():
        raise ValueError("Expected a finite decimal")
    return result


def bounds(row):
    low, high = number(row["min"]), number(row["max"])
    if not 0 <= low < high <= 1:
        raise ValueError("Expected 0 <= min < max <= 1")
    return low, high


def price(row):
    value = number(row["price"])
    if value <= 0:
        raise ValueError("Each input and outcome needs a positive quoted price")
    return Fraction(value)


def display(value, places=2):
    with localcontext() as ctx:
        ctx.prec = 40
        return format(Decimal(value.numerator) / Decimal(value.denominator), f".{places}f")


def evaluate(data):
    rows, outcomes = data["inputs"], data["outcomes"]
    if not isinstance(rows, list) or len(rows) not in (5, 10):
        raise ValueError("Provide 5 or 10 individual inputs")
    if not isinstance(outcomes, list) or not outcomes:
        raise ValueError("Provide all possible outcomes")
    fee = Fraction(number(data.get("fee", 0)))
    if not 0 <= fee < 1:
        raise ValueError("fee must be in [0, 1)")
    seen = set()
    cost = normalized = Fraction(0)
    for item in rows:
        identifier = item["id"]
        if not isinstance(identifier, str) or not identifier.strip() or identifier.strip() in seen:
            raise ValueError("Use distinct nonempty input id strings")
        seen.add(identifier.strip())
        low, high = bounds(item)
        wear = number(item["wear"])
        if not low <= wear <= high:
            raise ValueError("Input wear outside skin range")
        normalized += (Fraction(wear) - Fraction(low)) / (Fraction(high) - Fraction(low))
        cost += price(item)
    avg = normalized / len(rows)
    mass = gross = loss = Fraction(0)
    details = []
    for item in outcomes:
        probability = Fraction(str(item["p"]))
        if not 0 < probability <= 1:
            raise ValueError("Each probability must be in (0, 1]")
        mass += probability
        if item.get("no_float") is True:
            wear = None
        else:
            low, high = map(Fraction, bounds(item))
            wear = display(low + avg * (high - low), 10)
        value = price(item)
        gross += probability * value
        if value * (1 - fee) < cost:
            loss += probability
        details.append(dict(name=item["name"], p=str(probability), wear=wear,
                            price=display(value), net=display(value * (1 - fee))))
    if mass != 1:
        raise ValueError("Probabilities must sum to exactly 1. Use fractions such as 1/3")
    net = gross * (1 - fee)
    return dict(cost=display(cost), mean_normalized=display(avg, 10),
                gross_ev=display(gross), net_ev=display(net),
                expected_profit=display(net - cost), roi_pct=display(100 * (net / cost - 1)),
                loss_pct=display(100 * loss), outcomes=details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recipe", type=Path)
    args = parser.parse_args()
    try:
        payload = json.loads(args.recipe.read_text(encoding="utf-8-sig"), parse_float=Decimal)
        print(json.dumps(evaluate(payload), ensure_ascii=False, indent=2))
    except (ValueError, KeyError, TypeError, InvalidOperation, ZeroDivisionError, OSError) as exc:
        parser.error(str(exc))
