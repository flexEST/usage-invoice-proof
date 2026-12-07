"""Compare synthetic metered service events with local invoice exports."""
import argparse
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re


def fields(row, names):
    if not isinstance(row, dict) or set(row) != set(names.split()):
        raise ValueError(f"expected object fields: {names}")


def code(v):
    if not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", v):
        raise ValueError("invalid identifier")
    return v


def day(v):
    if not isinstance(v, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", v):
        raise ValueError("expected YYYY-MM-DD")
    return date.fromisoformat(v)


def integer(v, low=0, high=10**12):
    if type(v) is not int or not low <= v <= high:
        raise ValueError(f"expected integer from {low} through {high}")
    return v


def array(v):
    if not isinstance(v, list):
        raise ValueError("expected an array")
    return v


def graduated(quantity, tiers):
    cents = previous = 0
    for cutoff, price in tiers:
        end = min(cutoff, quantity) if cutoff is not None else quantity
        cents += (end - previous) * price
        if end == quantity:
            break
        previous = end
    return cents


def parse_tiers(dataset):
    schedules = {}
    for row in array(dataset):
        fields(row, "meter tiers")
        meter = code(row["meter"])
        if meter in schedules:
            raise ValueError(f"duplicate price schedule for {meter}")
        rows = array(row["tiers"])
        if not rows:
            raise ValueError(f"{meter}: needs tiers")
        previous, tiers = 0, []
        for i, tier in enumerate(rows):
            fields(tier, "up_to cents_per_unit")
            limit = tier["up_to"]
            if i == len(rows) - 1:
                if limit is not None:
                    raise ValueError(f"{meter}: last tier must be unbounded (null)")
            else:
                limit = integer(limit, previous + 1)
                previous = limit
            tiers.append((limit, integer(tier["cents_per_unit"])))
        schedules[meter] = tiers
    return schedules


def reconcile(data):
    fields(data, "start end prices events invoice")
    start, end = day(data["start"]), day(data["end"])
    if start >= end:
        raise ValueError("end must be after start")
    schedules = parse_tiers(data["prices"])
    seen, totals, billed = {}, defaultdict(int), {}
    duplicates = outside = 0
    for event in array(data["events"]):
        fields(event, "id account meter occurred units")
        eid = code(event["id"])
        account, meter = code(event["account"]), code(event["meter"])
        occurred, units = day(event["occurred"]), integer(event["units"], 1)
        key = (account, meter)
        value = (key, occurred, units)
        if eid in seen:
            if seen[eid] != value:
                raise ValueError(f"conflicting duplicate event {eid}")
            duplicates += 1
            continue
        seen[eid] = value
        if not start <= occurred < end:
            outside += 1
        else:
            totals[key] += units
    for row in array(data["invoice"]):
        fields(row, "account meter units cents")
        key = (code(row["account"]), code(row["meter"]))
        if key in billed:
            raise ValueError(f"duplicate invoice line for {key[0]}/{key[1]}")
        billed[key] = (integer(row["units"]), integer(row["cents"], 0, 10**30))

    output, mismatches = [], 0
    for account, meter in sorted(totals.keys() | billed.keys()):
        key = (account, meter)
        qty = totals.get(key, 0)
        got_qty, got_cents = billed.get(key, (None, None))
        rate = schedules.get(meter)
        expected_cents = graduated(qty, rate) if rate is not None else None
        problems = []
        if rate is None:
            problems.append("MISSING_PRICE_SCHEDULE")
        if key not in billed:
            problems.append("MISSING_INVOICE_LINE")
        elif key not in totals:
            problems.append("NO_METERED_USAGE")
        if got_qty is not None and got_qty != qty:
            problems.append("BILLED_UNITS_MISMATCH")
        difference = got_cents - expected_cents if got_cents is not None and expected_cents is not None else None
        if difference is not None and difference != 0:
            problems.append("OVERCHARGE" if difference > 0 else "UNDERCHARGE")
        mismatches += bool(problems)
        output.append({"account": account, "meter": meter, "expected_units": qty, "billed_units": got_qty,
                       "estimated_cents": expected_cents, "billed_cents": got_cents,
                       "billed_minus_estimate_cents": difference, "findings": problems})
    return {"start":start.isoformat(), "end_exclusive":end.isoformat(),
            "duplicate_events_ignored":duplicates, "unique_events_outside_window":outside,
            "lines_with_findings":mismatches, "lines":output}


def no_duplicates(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError(f"duplicate JSON key {k}")
        result[k] = v
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("dataset", type=Path)
    p.add_argument("--strict", action="store_true", help="exit 1 when any line has findings")
    args = p.parse_args()
    try:
        result = reconcile(json.loads(args.dataset.read_text(encoding="utf-8"), object_pairs_hook=no_duplicates))
    except (OSError, ValueError, RecursionError) as exc:
        p.exit(2, f"error: {exc}\n")
    print(json.dumps(result, indent=2))
    return int(args.strict and result["lines_with_findings"] > 0)


if __name__ == "__main__":
    raise SystemExit(main())
