---
name: rolling-forecast
description: Driver-based rolling forecast. Rebuilds a monthly revenue, gross profit, opex and EBITDA forecast (18 months by default) from the latest actuals, sales pipeline and a drivers file, logs every driver with its source, and bridges EBITDA from the previous forecast version step by step. Use when someone asks to update, refresh or roll the forecast, to reforecast, or to explain what changed since the last forecast.
---

# Rolling Forecast Agent

Answers: **Is the forecast built on this week's numbers, and what moved since the last version?**

Rebuilds a driver-based forecast (18 months by default) from the latest actuals and pipeline, logs every driver with where its value came from, and bridges EBITDA from the previous version to the new one, one change at a time, so the steps add up exactly.

The numbers come from `scripts/forecast.py`, a deterministic Python script. Your job is to get the data into shape,
run the script, and write commentary from its output. Never calculate or adjust a figure yourself: if a number needs
to change, change an input and run the script again.

## Inputs

| Flag | Required | What it is |
| --- | --- | --- |
| `--actuals` | Yes | Monthly P&L balances: `period, account, category, amount` (+ `account_name`) |
| `--drivers` | No | Drivers: `driver, value` (+ `note`). Drivers left out use a default or are calculated from actuals |
| `--pipeline` | No | Open deals: `acv, expected_close` (+ `deal`, `probability`) |
| `--new-hire-cost` | No | Monthly cost of planned hires: `period, cost`, as written by the Headcount Planning Agent |
| `--prior` | No | Output folder of the previous run, to get the version-to-version bridge |

Column names are matched without regard to case, spacing or punctuation. `period` is a month (`2026-10`, `Oct 2026`
or any date in the month). `category` is one of revenue, cogs, opex or other (aliases such as "cost of sales" and
"operating expenses" are understood). Amounts are positive for revenue and for costs. CSV and Excel (first sheet)
both work.

Options:

- `--actuals-through`: Ignore actuals after this month (YYYY-MM), for example to rebuild last month's version

## Drivers

`horizon_months` (default 18), `recurring_revenue_accounts` (account codes separated by `;`; default: revenue accounts
whose name contains subscription, recurring, SaaS, ARR or MRR), `expansion_rate_monthly` (0.01), `churn_rate_monthly`
(0.01), `win_rate` (0.25), `use_pipeline_probability` (0), `ramp_months` (1), `new_mrr_monthly` (0),
`price_increase_pct` (0), `price_increase_period`, `services_revenue_monthly` (auto), `services_growth_monthly` (0),
`gross_margin_pct` (auto), `opex_monthly` (auto), `opex_growth_monthly` (0).

Rates are decimals per month (0.012 = 1.2%). `auto` means calculated from the last three months of actuals. An
unknown driver name stops the script, so a typo cannot fall back to a default unnoticed.

## Workflow

1. Find out what the user has. If a file does not match the layout above, write a short pandas step that maps its
   columns into it, save the result as CSV, and show the user the mapping before you use it. Ask when an account's
   category or a column's meaning is unclear; do not guess.
2. Check that Python has `pandas` and `openpyxl` (`pip install pandas openpyxl` if not).
3. Run the script from this skill's folder with the inputs you have:
   ```
   python scripts/forecast.py --actuals <file> --out <output folder>
   ```
   `python scripts/forecast.py --help` lists every flag. If the script stops with "Input problem", fix the input it
   names and run it again.
4. Read `report.md` in the output folder, then:
   1. Explain the bridge in plain words: which steps matter, and why each driver changed (the `note` column of the drivers file usually says).
   2. Point out drivers that used a default, and drivers calculated from recent actuals that may carry a one-off.
   3. Pass on any notes under the forecast table (deals left out because their close date has passed, new-hire cost carried forward).
   4. Present the forecast with the review gate. To change a number, change a driver and rerun.

## Outputs

- `report.md`: Bridge from the last version, monthly forecast, driver log
- `forecast.csv`: The forecast by month
- `drivers_used.csv`: Every driver with its value, source and meaning. Keep it: the next run reads it through `--prior`
- `pipeline_used.csv`: The pipeline as used (only with `--pipeline`)
- `bridge.csv`: The version-to-version bridge (only with `--prior`)

## Rules

- Every figure you write must appear in the report or the output CSVs. Quote, do not recompute.
- Keep the review gate at the end of the report: nothing is final until the FP&A lead has reviewed it.
- Say plainly what the data could not answer, and which extra input would answer it.
- Keep the output folder. It is the `--prior` for the next version.
- Deals whose expected close plus `ramp_months` falls on or before the last actual month are left out. The report lists them; ask whether they closed or slipped.
