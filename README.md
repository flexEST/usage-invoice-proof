# Usage Invoice Proof

Reconcile a metered SaaS invoice against its underlying events before sending it or opening a billing investigation. This offline Python CLI deduplicates retries, computes graduated pricing in integer cents, and reports differences by account and meter. It reads one local JSON file and performs no billing or account changes.

## Run the demo

Python 3.9+, standard library only.

```sh
python3 invoice_proof.py examples/october.json
python3 -B -m unittest discover -s tests -v
```

In the synthetic October export, two unique render events total 15 units. The first 10 cost 3 cents each; the next 5 cost 2 cents each. The estimate is 40 cents versus 45 billed. The report also shows a missing invoice line, an invoice line without metered usage, and a meter without a price schedule. One replayed event and one event belonging to the following month are counted separately.

Use `--strict` to exit **1** if any comparison has findings, without suppressing the report. Normal completion exits **0**; invalid arguments or data exit **2**.

## Data contract

- `start`, `end`: exact dates in YYYY-MM-DD. The compare period is inclusive at start, exclusive at end, with UTC dates supplied by the export.
- `prices`: unique meter and a nonempty tier array. Each tier has cumulative `up_to` and nonnegative integer `cents_per_unit`. Boundaries strictly increase; the last tier has `up_to:null`. An event contributes to the cumulative volume of its own **account and meter** over the period, not to a per-event tier.
- `events`: each has `id`, `account`, `meter`, `occurred`, and positive integer `units`. Identical repeats of a global event ID count once; changing any of the four other fields for the same ID rejects the input. Out-of-window counts are deduplicated too.
- `invoice`: one row per `account` and `meter`, with nonnegative integer `units` and `cents`. The invoice must cover the supplied period. Zero-unit extra lines are still reported as unmatched.

Output is stable, ordered JSON. Missing prices yield a null estimate, never a zero-cost assumption; absent billed lines have null billed values. The amount difference is billed minus estimated, with positive differences labeled `OVERCHARGE` and negative differences labeled `UNDERCHARGE` under this model.

This model supports one currency, whole units, and graduated per-period prices. It excludes taxes, credits, fixed fees, currencies, partial units, discounts, and other adjustments. Give it comparable, pre-tax line exports and review findings before making billing decisions.

MIT licensed.
