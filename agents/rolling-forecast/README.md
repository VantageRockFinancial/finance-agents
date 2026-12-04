# Rolling Forecast Agent

> **Is the forecast built on this week's numbers, and what moved since the last version?**

Rebuilds a driver-based forecast (18 months by default) from the latest actuals and pipeline, logs every driver with where its value came from, and bridges EBITDA from the previous version to the new one, one change at a time, so the steps add up exactly.

Part of the free, open-source [Vantage Rock finance agents](../../README.md). It runs on CSV or Excel exports from
any accounting system, on your own machine. Nothing is sent anywhere unless you use it inside Claude.

## Sample run

On the fictional sample company in [`sample-data/acme`](../../sample-data/acme):

**Next 12 months revenue:** $10.3M · **Next 12 months EBITDA:** $1.3M · **Drivers logged:** 15 / 15 · **EBITDA vs. last version:** -$146K · **Input drivers changed:** 5

Full output: [`examples/forecast-oct/report.md`](examples/forecast-oct/report.md).

## Quick start

From the repository root, with Python 3.10+ and `pip install -r requirements.txt`:

```bash
python agents/rolling-forecast/scripts/forecast.py --actuals sample-data/acme/gl_balances.csv --drivers sample-data/acme/drivers_prior.csv --pipeline sample-data/acme/pipeline_prior.csv --actuals-through 2026-09 --out out/forecast-sep --quiet
python agents/rolling-forecast/scripts/forecast.py --actuals sample-data/acme/gl_balances.csv --drivers sample-data/acme/drivers.csv --pipeline sample-data/acme/pipeline.csv --prior out/forecast-sep --out out/forecast-oct
```

Then open `report.md` in the output folder. The first command rebuilds last month's version; the second builds this month's and bridges from it.

## Inputs

| Flag | Required | What it is | Sample file |
| --- | --- | --- | --- |
| `--actuals` | Yes | Monthly P&L balances: `period, account, category, amount` (+ `account_name`) | `gl_balances.csv` |
| `--drivers` | No | Drivers: `driver, value` (+ `note`). Drivers left out use a default or are calculated from actuals | `drivers.csv` |
| `--pipeline` | No | Open deals: `acv, expected_close` (+ `deal`, `probability`) | `pipeline.csv` |
| `--new-hire-cost` | No | Monthly cost of planned hires: `period, cost`, as written by the Headcount Planning Agent | `new_hire_cost.csv` |
| `--prior` | No | Output folder of the previous run, to get the version-to-version bridge | `out/forecast-sep` |

The exact layouts, with examples, are in [docs/data-formats.md](../../docs/data-formats.md). Add `--quiet` to stop
the report printing to the terminal; without `--out` nothing is written to disk.

## Options

- `--actuals-through`: Ignore actuals after this month (YYYY-MM), for example to rebuild last month's version

## Outputs

- `report.md`: Bridge from the last version, monthly forecast, driver log
- `forecast.csv`: The forecast by month
- `drivers_used.csv`: Every driver with its value, source and meaning. Keep it: the next run reads it through `--prior`
- `pipeline_used.csv`: The pipeline as used (only with `--pipeline`)
- `bridge.csv`: The version-to-version bridge (only with `--prior`)

Every report ends with a **review gate** that names who has to review it before it is used: here, the FP&A lead.

## Use it in Claude

This folder is a Claude skill (`SKILL.md` plus `scripts/`).

- **Claude apps (claude.ai, desktop):** zip this folder, or download `rolling-forecast.zip` from the
  [latest release](../../../../releases/latest), and add it under Settings > Capabilities > Skills. Then attach your
  exports and ask, for example, "Is the forecast built on this week's numbers, and what moved since the last version?"
- **Claude Code:** copy this folder into `~/.claude/skills/` or your project's `.claude/skills/`.

Claude maps your columns, runs the script, and writes the commentary from the script's numbers:

1. Explain the bridge in plain words: which steps matter, and why each driver changed (the `note` column of the drivers file usually says).
2. Point out drivers that used a default, and drivers calculated from recent actuals that may carry a one-off.
3. Pass on any notes under the forecast table (deals left out because their close date has passed, new-hire cost carried forward).
4. Present the forecast with the review gate. To change a number, change a driver and rerun.

## Limits

- The model is deliberately simple: one recurring revenue stream, one non-recurring stream, one gross margin, and an opex base that grows. That covers most SaaS and services companies. Anything more specific needs its own driver.
- Drivers calculated from actuals use the last three months, so a one-off in that window flows into every forecast month. The report says which drivers were calculated; set them by hand when that happens.
- A deal adds ACV / 12 x win rate to recurring revenue from the month it goes live. Deals whose go-live month is already in the actuals are left out and listed in the report.
- New-hire cost is added on top of the opex run-rate. Months after the new-hire cost file ends repeat its last month.

## Want this running on your own numbers every month?

The agent is free. Connecting it to your ERP, bank and billing systems, setting it up on your chart of accounts,
and running it with a finance lead who reviews every output is what
[Vantage Rock Financial](https://www.vantagerockfinancial.com) does.
[Book a short call](https://www.vantagerockfinancial.com/#book).
