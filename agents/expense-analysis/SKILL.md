---
name: expense-analysis
description: Expense and vendor spend analysis. Compares each cost line with its recent average, finds the vendors behind each movement in GL detail, separates one-offs from run-rate changes, lists contract renewals near their notice date, and ranks what needs a decision. Use for cost reviews, spend trends, vendor or software spend questions, or upcoming contract renewals.
---

# Expense Agent

Answers: **Which costs are trending up, and which ones need my attention?**

Compares every cost line with its recent average, finds the vendors behind each movement in GL detail, separates one-offs from run-rate changes, checks contract notice dates coming up, and ranks the result by what needs a decision, not by size.

The numbers come from `scripts/expenses.py`, a deterministic Python script. Your job is to get the data into shape,
run the script, and write commentary from its output. Never calculate or adjust a figure yourself: if a number needs
to change, change an input and run the script again.

## Inputs

| Flag | Required | What it is |
| --- | --- | --- |
| `--detail` | Yes | GL detail lines: `period, account, amount` (+ `account_name`, `category`, `vendor`, `memo`). A `date` column can stand in for `period`. Needs the month and at least one month before it |
| `--contracts` | No | Vendor contracts: `vendor, renewal_date` (+ `monthly_amount`, `notice_days`, `note`) |

Column names are matched without regard to case, spacing or punctuation. `period` is a month (`2026-10`, `Oct 2026`
or any date in the month). `category` is one of revenue, cogs, opex or other (aliases such as "cost of sales" and
"operating expenses" are understood). Amounts are positive for revenue and for costs. CSV and Excel (first sheet)
both work.

Options:

- `--period`: Month to review (default: the latest month in the detail)
- `--lookback`: Months in the comparison average (default 6, or as many as the file covers)
- `--pct`, `--abs`: Thresholds. A line moves when it differs from its average by at least both (default 10 and 5000)
- `--decision-threshold`: Annualised run-rate change that needs a decision (default 50000)
- `--renewal-window`: Days ahead to look for contract notice dates (default 60)

## Workflow

1. Find out what the user has. If a file does not match the layout above, write a short pandas step that maps its
   columns into it, save the result as CSV, and show the user the mapping before you use it. Ask when an account's
   category or a column's meaning is unclear; do not guess.
2. Check that Python has `pandas` and `openpyxl` (`pip install pandas openpyxl` if not).
3. Run the script from this skill's folder with the inputs you have:
   ```
   python scripts/expenses.py --detail <file> --out <output folder>
   ```
   `python scripts/expenses.py --help` lists every flag. If the script stops with "Input problem", fix the input it
   names and run it again.
4. Read `report.md` in the output folder, then:
   1. For each decision, write the question for its owner in one line, with the annual amount at stake.
   2. Ask owners to confirm that one-offs really are one-off.
   3. Present with the review gate.

## Outputs

- `report.md`: Ranked movements, notice dates coming up, all cost lines
- `movements.csv`: Lines that moved, with drivers, one-off and run-rate split, annualised impact
- `cost_lines.csv`: Every cost line against its average
- `renewals.csv`: Contracts with a notice date in the window (only when there are any)

## Rules

- Every figure you write must appear in the report or the output CSVs. Quote, do not recompute.
- Keep the review gate at the end of the report: nothing is final until the CFO has reviewed it.
- Say plainly what the data could not answer, and which extra input would answer it.
- One-offs are recognised from memo words: one-off, one-time, non-recurring, annual, setup, migration. If the user says an entry is one-off, add one of those words to its memo in the mapped file and rerun.
- Without a `category` column every account in the file is treated as a cost line, so keep revenue accounts out.
- "Need a decision" counts run-rate changes over the threshold plus contracts near their notice date.
