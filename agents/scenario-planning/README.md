# Scenario Agent

> **What happens to cash and covenants if the biggest assumptions go the wrong way?**

Runs a base case and any number of named scenarios on the same driver model as the Rolling Forecast Agent, then rolls each one into cash, net leverage and covenant headroom month by month, and finds the tightest month in each case.

Part of the free, open-source [Vantage Rock finance agents](../../README.md). It runs on CSV or Excel exports from
any accounting system, on your own machine. Nothing is sent anywhere unless you use it inside Claude.

## Sample run

On the fictional sample company in [`sample-data/acme`](../../sample-data/acme):

**Scenarios:** 4 · **Lowest headroom:** 1.5x (2026-12) · **Cash floor breached:** No · **Covenant breached:** No

Full output: [`examples/scenarios/report.md`](examples/scenarios/report.md).

## Quick start

From the repository root, with Python 3.10+ and `pip install -r requirements.txt`:

```bash
python agents/scenario-planning/scripts/scenario.py --actuals sample-data/acme/gl_balances.csv --drivers sample-data/acme/drivers.csv --pipeline sample-data/acme/pipeline.csv --scenarios sample-data/acme/scenarios.csv --terms sample-data/acme/financing_terms.csv --out out/scenarios
```

Then open `report.md` in the output folder.

## Inputs

| Flag | Required | What it is | Sample file |
| --- | --- | --- | --- |
| `--actuals` | Yes | Monthly P&L balances: `period, account, category, amount` (+ `account_name`). Twelve months or more, so leverage can be tested from the first forecast month | `gl_balances.csv` |
| `--terms` | Yes | Cash and debt terms: `term, value` (opening cash, debt, debt service, capex, covenant, cash floor) | `financing_terms.csv` |
| `--drivers` | No | Base-case drivers, as for the Rolling Forecast Agent: `driver, value` | `drivers.csv` |
| `--pipeline` | No | Open deals: `acv, expected_close` (+ `deal`, `probability`) | `pipeline.csv` |
| `--scenarios` | No | Overrides: `scenario, driver, value` (+ `note`). Without it only the base case runs | `scenarios.csv` |
| `--new-hire-cost` | No | Monthly cost of planned hires: `period, cost`, as written by the Headcount Planning Agent | `new_hire_cost.csv` |

The exact layouts, with examples, are in [docs/data-formats.md](../../docs/data-formats.md). Add `--quiet` to stop
the report printing to the terminal; without `--out` nothing is written to disk.

## Scenario drivers

A row in the scenarios file can override any forecast driver except `horizon_months`, or use one of `slip_largest_deals` (with `slip_months`), `drop_deals`, `revenue_haircut_pct` and `opex_change_pct`. The financing terms are listed in [docs/data-formats.md](../../docs/data-formats.md).

## Outputs

- `report.md`: Side-by-side summary, what each scenario changes, month-end cash
- `summary.csv`: One row per scenario
- `scenario_<name>.csv`: Monthly revenue, EBITDA, cash, debt, net leverage and headroom for each scenario

Every report ends with a **review gate** that names who has to review it before it is used: here, the CFO.

## Use it in Claude

This folder is a Claude skill (`SKILL.md` plus `scripts/`).

- **Claude apps (claude.ai, desktop):** zip this folder, or download `scenario-planning.zip` from the
  [latest release](../../../../releases/latest), and add it under Settings > Capabilities > Skills. Then attach your
  exports and ask, for example, "What happens to cash and covenants if the biggest assumptions go the wrong way?"
- **Claude Code:** copy this folder into `~/.claude/skills/` or your project's `.claude/skills/`.

Claude maps your columns, runs the script, and writes the commentary from the script's numbers:

1. For each downside, say which lever leadership would pull and by when: the month before the cash floor or covenant gets tight.
2. For a new what-if question, add rows to the scenarios file and rerun. Do not estimate by hand.
3. Present the cases with the review gate.

## Limits

- Cash is EBITDA less capex, debt service and a working-capital tie-up on revenue growth. Taxes, interest income and one-off items are not modelled; add them as opex or capex if they matter.
- Leverage is net debt over the last twelve months' EBITDA, mixing actuals and forecast. Check the definition in your credit agreement.
- With fewer than eleven months of actuals, the covenant is not tested until actuals plus forecast cover twelve months. The report says so.
- Every scenario uses the base case's horizon.

## Want this running on your own numbers every month?

The agent is free. Connecting it to your ERP, bank and billing systems, setting it up on your chart of accounts,
and running it with a finance lead who reviews every output is what
[Vantage Rock Financial](https://www.vantagerockfinancial.com) does.
[Book a short call](https://www.vantagerockfinancial.com/#book).
