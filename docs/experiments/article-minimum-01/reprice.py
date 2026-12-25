"""Reprice recorded token totals locally. Writes only to standard output."""

import csv
import sys
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent


def price(row, rate):
    total = Decimal(0)
    for direction in ("input", "output"):
        unit = Decimal(rate[f"usd_per_million_{direction}"])
        if not unit.is_finite() or unit < 0:
            raise ValueError("Rates must be finite and nonnegative")
        total += int(row[f"{direction}_tokens"]) * unit
    return total / 1_000_000


def main():
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "rates.csv"
    rates = {}
    with path.open(encoding="utf-8-sig") as source:
        for rate in csv.DictReader(source):
            name = rate["deployment"]
            if name in rates or not all(rate[k] for k in ("sku", "source_date", "source")):
                raise ValueError(f"Duplicate or undocumented rate for {name}")
            rates[name] = rate
    totals = defaultdict(Decimal)
    with (HERE / "usage.csv").open() as source:
        for row in csv.DictReader(source):
            deployment = row["deployment"]
            cost = price(row, rates[deployment])
            scope, experiment, mode = (row[k] for k in ("scope", "experiment", "mode"))
            totals[scope, experiment, mode, deployment] += cost
            totals[scope, experiment, mode, "ALL"] += cost
            totals[scope, "ALL", "ALL", deployment] += cost
            totals[scope, "ALL", "ALL", "ALL"] += cost
            totals["combined", "ALL", "ALL", "ALL"] += cost
    writer = csv.writer(sys.stdout)
    writer.writerow(["scope", "experiment", "mode", "deployment", "estimated_usd"])
    for key, value in totals.items():
        writer.writerow([*key, format(value, "f")])


if __name__ == "__main__":
    main()
