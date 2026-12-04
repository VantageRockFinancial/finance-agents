---
name: headcount-planning
description: Headcount planning. Costs every open role fully loaded (salary, payroll tax, benefits, tools, equipment) from its start date, compares planned with expected start dates, runs what-if shifts for a role or a department, works out payback for revenue roles, and ties the roster to payroll in the GL. Use for hiring plans, headcount budgets, the cost of hiring slips, or whether to hire sooner.
---

# Headcount Planning Agent

Answers: **What does the hiring plan really cost, and what if start dates slip?**

Ties the roster to payroll in the GL, costs every planned hire fully loaded from its start date, compares the plan with recruiting's latest dates, runs what-if shifts, and works out payback for revenue roles. Writes a monthly new-hire cost file the Rolling Forecast and Scenario agents read.

The numbers come from `scripts/headcount.py`, a deterministic Python script. Your job is to get the data into shape,
run the script, and write commentary from its output. Never calculate or adjust a figure yourself: if a number needs
to change, change an input and run the script again.

## Inputs

| Flag | Required | What it is |
| --- | --- | --- |
| `--hiring-plan` | Yes | Open roles: `req_id, role, department, planned_start, base_salary` (+ `status`, `expected_start`). Rows with status `hired` are left out |
| `--loading` | No | Cost loading by department, or `*` for all: `department` (+ `payroll_tax_pct`, `benefits_monthly`, `tools_monthly`, `one_time_equipment`). Without it, cost is salary only |
| `--roster` | No | Current employees: `department, annual_salary` |
| `--actuals` | No | Monthly P&L balances with `department`, for the payroll tie-out (used with `--roster`) |
| `--role-economics` | No | Revenue roles: `role, ramp_months, new_mrr_per_month_at_full, gross_margin_pct` |

Column names are matched without regard to case, spacing or punctuation. `period` is a month (`2026-10`, `Oct 2026`
or any date in the month). `category` is one of revenue, cogs, opex or other (aliases such as "cost of sales" and
"operating expenses" are understood). Amounts are positive for revenue and for costs. CSV and Excel (first sheet)
both work.

Options:

- `--shift REQ=WEEKS`: What-if: move one role by a number of weeks from its expected date (negative = earlier). Repeatable
- `--shift-department DEPT=WEEKS`: What-if: move every open role in a department. Repeatable
- `--salary-accounts`: GL salary account(s) for the tie-out, separated by `;` (default 6000)
- `--tolerance`: Payroll gap per department per month to ignore (default 1000)
- `--fiscal-year`: Calendar year to total (default: the year of the first start date)
- `--as-of`: First month of the cost schedule, YYYY-MM

## Workflow

1. Find out what the user has. If a file does not match the layout above, write a short pandas step that maps its
   columns into it, save the result as CSV, and show the user the mapping before you use it. Ask when an account's
   category or a column's meaning is unclear; do not guess.
2. Check that Python has `pandas` and `openpyxl` (`pip install pandas openpyxl` if not).
3. Run the script from this skill's folder with the inputs you have:
   ```
   python scripts/headcount.py --hiring-plan <file> --out <output folder>
   ```
   `python scripts/headcount.py --help` lists every flag. If the script stops with "Input problem", fix the input it
   names and run it again.
4. Read `report.md` in the output folder, then:
   1. Name any roster-to-payroll gap first: the plan is not reliable until it is explained.
   2. Summarise the cost of slips and of any what-if, and the payback on revenue roles.
   3. Offer to pass `new_hire_cost.csv` to the Rolling Forecast Agent (`--new-hire-cost`), saying whether it holds expected or what-if dates.
   4. Present with the review gate.

## Outputs

- `report.md`: Roles and dates, loaded cost by department, what-if, payback, roster vs payroll
- `new_hire_cost.csv`: Monthly cost of the open roles, for the forecast: on expected dates, or on what-if dates when a shift is given
- `schedule.csv`: Cost by role, month and case (plan, expected, whatif)
- `roster_vs_payroll.csv`: The tie-out (only with `--roster`)

## Rules

- Every figure you write must appear in the report or the output CSVs. Quote, do not recompute.
- Keep the review gate at the end of the report: nothing is final until the CFO has reviewed it.
- Say plainly what the data could not answer, and which extra input would answer it.
- `payroll_tax_pct` and `gross_margin_pct` are decimals (0.22, 0.78). Dates are full dates (2026-11-15).
- A run with `--shift` or `--shift-department` writes what-if dates to `new_hire_cost.csv`. Rerun without them before passing the file to a forecast that should use expected dates.
