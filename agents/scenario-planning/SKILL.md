---
name: scenario-planning
description: Scenario and what-if analysis on a driver-based forecast. Runs a base case plus named downside, upside and custom cases, rolls each into month-end cash, net leverage and covenant headroom, and reports any cash-floor or covenant breach. Use when someone asks about downside cases, stress tests, covenant headroom, cash runway under different assumptions, or a what-if question from leadership or a lender.
---

# Scenario Agent

Answers: **What happens to cash and covenants if the biggest assumptions go the wrong way?**

Runs a base case and any number of named scenarios on the same driver model as the Rolling Forecast Agent, then rolls each one into cash, net leverage and covenant headroom month by month, and finds the tightest month in each case.

The numbers come from `scripts/scenario.py`, a deterministic Python script. Your job is to get the data into shape,
run the script, and write commentary from its output. Never calculate or adjust a figure yourself: if a number needs
to change, change an input and run the script again.

## Inputs

| Flag | Required | What it is |
| --- | --- | --- |
| `--actuals` | Yes | Monthly P&L balances: `period, account, category, amount` (+ `account_name`). Twelve months or more, so leverage can be tested from the first forecast month |
| `--terms` | Yes | Cash and debt terms: `term, value` (opening cash, debt, debt service, capex, covenant, cash floor) |
| `--drivers` | No | Base-case drivers, as for the Rolling Forecast Agent: `driver, value` |
| `--pipeline` | No | Open deals: `acv, expected_close` (+ `deal`, `probability`) |
| `--scenarios` | No | Overrides: `scenario, driver, value` (+ `note`). Without it only the base case runs |
| `--new-hire-cost` | No | Monthly cost of planned hires: `period, cost`, as written by the Headcount Planning Agent |

Column names are matched without regard to case, spacing or punctuation. `period` is a month (`2026-10`, `Oct 2026`
or any date in the month). `category` is one of revenue, cogs, opex or other (aliases such as "cost of sales" and
"operating expenses" are understood). Amounts are positive for revenue and for costs. CSV and Excel (first sheet)
both work.

## Terms and scenario drivers

Terms: `opening_cash` (required; cash at the end of the last actual month), `debt_balance`, `debt_service_monthly`
(principal and interest), `debt_amortization_monthly` (the principal part), `capex_monthly`,
`working_capital_pct_of_revenue_change`, `max_net_leverage` (the covenant; leave out if there is none), `min_cash`.

A scenario row can override any of these forecast drivers: `expansion_rate_monthly`, `churn_rate_monthly`,
`win_rate`, `use_pipeline_probability`, `ramp_months`, `new_mrr_monthly`, `price_increase_pct`,
`price_increase_period`, `services_revenue_monthly`, `services_growth_monthly`, `gross_margin_pct`, `opex_monthly`,
`opex_growth_monthly`, `recurring_revenue_accounts`. `horizon_months` is set once, in the drivers file. A row can
also use one of these:

- `slip_largest_deals`: number of largest deals (by ACV) to push out, with `slip_months` (default 3)
- `drop_deals`: deal ids to remove, separated by `;`
- `revenue_haircut_pct`: cut every forecast month's revenue by this share (0.1 = 10%)
- `opex_change_pct`: change every forecast month's opex by this share (-0.05 = 5% lower)

Rates are decimals. Headroom in the report is the covenant divided by net leverage: 1.0x is at the limit.

## Workflow

1. Find out what the user has. If a file does not match the layout above, write a short pandas step that maps its
   columns into it, save the result as CSV, and show the user the mapping before you use it. Ask when an account's
   category or a column's meaning is unclear; do not guess.
2. Check that Python has `pandas` and `openpyxl` (`pip install pandas openpyxl` if not).
3. Run the script from this skill's folder with the inputs you have:
   ```
   python scripts/scenario.py --actuals <file> --out <output folder>
   ```
   `python scripts/scenario.py --help` lists every flag. If the script stops with "Input problem", fix the input it
   names and run it again.
4. Read `report.md` in the output folder, then:
   1. For each downside, say which lever leadership would pull and by when: the month before the cash floor or covenant gets tight.
   2. For a new what-if question, add rows to the scenarios file and rerun. Do not estimate by hand.
   3. Present the cases with the review gate.

## Outputs

- `report.md`: Side-by-side summary, what each scenario changes, month-end cash
- `summary.csv`: One row per scenario
- `scenario_<name>.csv`: Monthly revenue, EBITDA, cash, debt, net leverage and headroom for each scenario

## Rules

- Every figure you write must appear in the report or the output CSVs. Quote, do not recompute.
- Keep the review gate at the end of the report: nothing is final until the CFO has reviewed it.
- Say plainly what the data could not answer, and which extra input would answer it.
- State the covenant definition the script uses (net debt / last-twelve-months EBITDA) and ask the user to check it against the credit agreement.
- If the report says leverage is not tested in the first months, ask for more history; do not fill the gap yourself.
