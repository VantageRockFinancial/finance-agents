---
name: budget-reallocation
description: Budget reallocation review for operating expenses. Projects each budget line to the end of the period from commitments and recent run-rate, finds budget unlikely to be spent, lines heading over budget and spend returning above plan, and proposes spend-neutral moves with the trade-off for each. Use for mid-year or Q4 budget reviews, questions about unspent budget, or where to move budget for a better return.
---

# Budget Reallocation Agent

Answers: **Where is budget sitting unused, and where would it earn more?**

Projects each operating expense line to the end of the period from commitments and recent run-rate, finds budget that will not be spent, finds lines returning well above plan, and proposes moves between them with the trade-off written out. It moves nothing: the output is a proposal for a decision.

The numbers come from `scripts/reallocate.py`, a deterministic Python script. Your job is to get the data into shape,
run the script, and write commentary from its output. Never calculate or adjust a figure yourself: if a number needs
to change, change an input and run the script again.

## Inputs

| Flag | Required | What it is |
| --- | --- | --- |
| `--actuals` | Yes | Monthly P&L balances: `period, account, category, amount` (+ `account_name`, `department`) |
| `--budget` | Yes | Budget in the same layout, through the end of the window |
| `--commitments` | No | Committed spend not yet in actuals: `account, committed_remaining` (+ `department`) |
| `--performance` | No | Return per line: `account, plan_return, actual_return` (+ `department`, `metric`, `max_additional_spend`). Needed to get moves |

Column names are matched without regard to case, spacing or punctuation. `period` is a month (`2026-10`, `Oct 2026`
or any date in the month). `category` is one of revenue, cogs, opex or other (aliases such as "cost of sales" and
"operating expenses" are understood). Amounts are positive for revenue and for costs. CSV and Excel (first sheet)
both work.

Options:

- `--start`, `--through`: Budget window, YYYY-MM (default: January to December of the latest actual month's year)
- `--min-unused`: Smallest unused amount, or overrun, worth listing (default 10000)
- `--min-uplift`: A receiving line must return at least this multiple of plan (default 1.5)

## Workflow

1. Find out what the user has. If a file does not match the layout above, write a short pandas step that maps its
   columns into it, save the result as CSV, and show the user the mapping before you use it. Ask when an account's
   category or a column's meaning is unclear; do not guess.
2. Check that Python has `pandas` and `openpyxl` (`pip install pandas openpyxl` if not).
3. Run the script from this skill's folder with the inputs you have:
   ```
   python scripts/reallocate.py --actuals <file> --out <output folder>
   ```
   `python scripts/reallocate.py --help` lists every flag. If the script stops with "Input problem", fix the input it
   names and run it again.
4. Read `report.md` in the output folder, then:
   1. Check each donor line with its owner: nothing contracted, nothing planned that is not in the books.
   2. Present the moves as a decision for the budget holder, with the trade-off, and with the alternative of releasing the budget to EBITDA.
   3. Repeat any caution in the trade-off, for example a receiving line that is already heading over its own budget.
   4. Never describe a move as done.

## Outputs

- `report.md`: Unused budget, lines heading over budget, returns, proposed moves
- `proposed_moves.csv`: One row per move with its trade-off
- `lines.csv`: Every line with its projection

## Rules

- Every figure you write must appear in the report or the output CSVs. Quote, do not recompute.
- Keep the review gate at the end of the report: nothing is final until the CFO has reviewed it.
- Say plainly what the data could not answer, and which extra input would answer it.
- A line receives budget only if the performance file gives it `max_additional_spend` above zero and a return of at least `--min-uplift` times plan. Returns come from the user; do not estimate them.
- If a commitment or performance row has no `department` and its account is budgeted in more than one, the script asks for the department. Ask the user; do not pick one.
- Payroll lines often look unused because of open roles. Check with the hiring plan before proposing them as donors.
