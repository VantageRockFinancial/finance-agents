# Headcount Planning Agent

> **What does the hiring plan really cost, and what if start dates slip?**

Ties the roster to payroll in the GL, costs every planned hire fully loaded from its start date, compares the plan with recruiting's latest dates, runs what-if shifts, and works out payback for revenue roles. Writes a monthly new-hire cost file the Rolling Forecast and Scenario agents read.

Part of the free, open-source [Vantage Rock finance agents](../../README.md). It runs on CSV or Excel exports from
any accounting system, on your own machine. Nothing is sent anywhere unless you use it inside Claude.

## Sample run

On the fictional sample company in [`sample-data/acme`](../../sample-data/acme):

**Open roles:** 9 · **Slipped:** 4 · **Slip impact on 2026 spend:** -$45K · **What-if impact on 2026 spend:** +$31K · **Payback (revenue roles):** 6 months

Full output: [`examples/headcount/report.md`](examples/headcount/report.md).

## Quick start

From the repository root, with Python 3.10+ and `pip install -r requirements.txt`:

```bash
python agents/headcount-planning/scripts/headcount.py --hiring-plan sample-data/acme/hiring_plan.csv --loading sample-data/acme/loading.csv --roster sample-data/acme/roster.csv --actuals sample-data/acme/gl_balances.csv --role-economics sample-data/acme/role_economics.csv --shift-department Sales=-4 --out out/headcount
```

Then open `report.md` in the output folder.

## Inputs

| Flag | Required | What it is | Sample file |
| --- | --- | --- | --- |
| `--hiring-plan` | Yes | Open roles: `req_id, role, department, planned_start, base_salary` (+ `status`, `expected_start`). Rows with status `hired` are left out | `hiring_plan.csv` |
| `--loading` | No | Cost loading by department, or `*` for all: `department` (+ `payroll_tax_pct`, `benefits_monthly`, `tools_monthly`, `one_time_equipment`). Without it, cost is salary only | `loading.csv` |
| `--roster` | No | Current employees: `department, annual_salary` | `roster.csv` |
| `--actuals` | No | Monthly P&L balances with `department`, for the payroll tie-out (used with `--roster`) | `gl_balances.csv` |
| `--role-economics` | No | Revenue roles: `role, ramp_months, new_mrr_per_month_at_full, gross_margin_pct` | `role_economics.csv` |

The exact layouts, with examples, are in [docs/data-formats.md](../../docs/data-formats.md). Add `--quiet` to stop
the report printing to the terminal; without `--out` nothing is written to disk.

## Options

- `--shift REQ=WEEKS`: What-if: move one role by a number of weeks from its expected date (negative = earlier). Repeatable
- `--shift-department DEPT=WEEKS`: What-if: move every open role in a department. Repeatable
- `--salary-accounts`: GL salary account(s) for the tie-out, separated by `;` (default 6000)
- `--tolerance`: Payroll gap per department per month to ignore (default 1000)
- `--fiscal-year`: Calendar year to total (default: the year of the first start date)
- `--as-of`: First month of the cost schedule, YYYY-MM

## Outputs

- `report.md`: Roles and dates, loaded cost by department, what-if, payback, roster vs payroll
- `new_hire_cost.csv`: Monthly cost of the open roles, for the forecast: on expected dates, or on what-if dates when a shift is given
- `schedule.csv`: Cost by role, month and case (plan, expected, whatif)
- `roster_vs_payroll.csv`: The tie-out (only with `--roster`)

Every report ends with a **review gate** that names who has to review it before it is used: here, the CFO.

## Use it in Claude

This folder is a Claude skill (`SKILL.md` plus `scripts/`).

- **Claude apps (claude.ai, desktop):** zip this folder, or download `headcount-planning.zip` from the
  [latest release](../../../../releases/latest), and add it under Settings > Capabilities > Skills. Then attach your
  exports and ask, for example, "What does the hiring plan really cost, and what if start dates slip?"
- **Claude Code:** copy this folder into `~/.claude/skills/` or your project's `.claude/skills/`.

Claude maps your columns, runs the script, and writes the commentary from the script's numbers:

1. Name any roster-to-payroll gap first: the plan is not reliable until it is explained.
2. Summarise the cost of slips and of any what-if, and the payback on revenue roles.
3. Offer to pass `new_hire_cost.csv` to the Rolling Forecast Agent (`--new-hire-cost`), saying whether it holds expected or what-if dates.
4. Present with the review gate.

## Limits

- Salaries are flat; raises and bonuses belong in the loading or a separate line.
- The year is a calendar year (January to December).
- Payback assumes the new recurring revenue a rep closes stays. Adjust the role economics for churn if it is material.
- The tie-out compares the current roster with the latest GL month, so hires and leavers during that month show up as a gap.

## Want this running on your own numbers every month?

The agent is free. Connecting it to your ERP, bank and billing systems, setting it up on your chart of accounts,
and running it with a finance lead who reviews every output is what
[Vantage Rock Financial](https://www.vantagerockfinancial.com) does.
[Book a short call](https://www.vantagerockfinancial.com/#book).
