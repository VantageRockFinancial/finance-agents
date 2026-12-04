---
name: plan-vs-actual
description: Budget vs actual (plan vs actual) review. Compares year-to-date actuals with budget line by line, splits each variance into timing, volume, price and cost, and updates the full-year outlook. Use for budget reviews, BvA or PvA reports, variance notes for department heads, or questions about why the company is off plan and where the year will land.
---

# Plan vs. Actual Agent

Answers: **Where did we miss plan, and was it timing, volume, price or cost?**

Compares year-to-date actuals with the budget line by line, splits each miss into timing (items you expect to land later), volume and price (where you give volumes) and cost or rate, and updates the full-year outlook from that split.

The numbers come from `scripts/plan_vs_actual.py`, a deterministic Python script. Your job is to get the data into shape,
run the script, and write commentary from its output. Never calculate or adjust a figure yourself: if a number needs
to change, change an input and run the script again.

## Inputs

| Flag | Required | What it is |
| --- | --- | --- |
| `--actuals` | Yes | Monthly P&L balances: `period, account, category, amount` (+ `account_name`) |
| `--budget` | Yes | Budget in the same layout, for the whole fiscal year |
| `--volumes` | No | Operating volumes: `period, account, plan_volume, actual_volume` (+ `metric`) |
| `--timing` | No | Known timing items: `account, item` (+ `ytd_amount`, `monthly_amount`, `expected_period`) |

Column names are matched without regard to case, spacing or punctuation. `period` is a month (`2026-10`, `Oct 2026`
or any date in the month). `category` is one of revenue, cogs, opex or other (aliases such as "cost of sales" and
"operating expenses" are understood). Amounts are positive for revenue and for costs. CSV and Excel (first sheet)
both work.

Options:

- `--through`: Last month to include (default: the latest actual month)
- `--fy-start`: First month of the fiscal year, YYYY-MM (default: January of that year)
- `--min`: Smallest variance to list as material (default 10000)

## Workflow

1. Find out what the user has. If a file does not match the layout above, write a short pandas step that maps its
   columns into it, save the result as CSV, and show the user the mapping before you use it. Ask when an account's
   category or a column's meaning is unclear; do not guess.
2. Check that Python has `pandas` and `openpyxl` (`pip install pandas openpyxl` if not).
3. Run the script from this skill's folder with the inputs you have:
   ```
   python scripts/plan_vs_actual.py --actuals <file> --out <output folder>
   ```
   `python scripts/plan_vs_actual.py --help` lists every flag. If the script stops with "Input problem", fix the input it
   names and run it again.
4. Read `report.md` in the output folder, then:
   1. Turn the material lines into a short note for each department head: what missed, which cause, and what they could do about it.
   2. Ask owners to confirm timing items. Anything unexplained needs volume data or an owner's answer; do not invent a cause.
   3. Present with the review gate.

## Outputs

- `report.md`: Year-to-date summary, EBITDA effect by cause, material lines, full-year outlook
- `lines.csv`: Every line with its split and outlook

## Rules

- Every figure you write must appear in the report or the output CSVs. Quote, do not recompute.
- Keep the review gate at the end of the report: nothing is final until the FP&A lead has reviewed it.
- Say plainly what the data could not answer, and which extra input would answer it.
- Variances are actual less plan, so a cost line above plan is a positive, unfavourable number. The report labels each material line favourable or unfavourable; use its wording.
- A timing item is a revenue shortfall or cost overspend the owner expects to reverse: `ytd_amount` is how much of the year-to-date miss it explains (positive), `monthly_amount` its monthly size, `expected_period` the month it lands.
- Timing only counts what is in the timing file. Do not label a miss as timing yourself.
