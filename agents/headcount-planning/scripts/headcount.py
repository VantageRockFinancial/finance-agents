#!/usr/bin/env python3
"""Headcount Planning Agent: what does the hiring plan really cost, and what if start dates slip?

Ties the roster to payroll in the GL, costs every planned hire fully loaded (salary,
payroll tax, benefits, tools, equipment) from its start date, compares the plan with
recruiting's latest expected dates, runs what-if shifts, and works out payback for
revenue roles. Writes a monthly new-hire cost file the Rolling Forecast Agent reads.

    python headcount.py --roster roster.csv --hiring-plan hiring_plan.csv \
        --loading loading.csv --actuals gl_balances.csv --role-economics role_economics.csv \
        --shift-department Sales=-4
"""
from __future__ import annotations

import calendar
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from vrfa_common import (InputError, Report, add_months, base_parser, emit, load_table,  # noqa: E402
                         money, period_range, run_cli, to_dates, to_number, to_period)

AGENT = "Headcount Planning Agent"


def loading_for(loading: pd.DataFrame, dept: str) -> dict:
    row = loading[loading["department"] == dept]
    if row.empty:
        row = loading[loading["department"] == "*"]
    if row.empty:
        return {"payroll_tax_pct": 0.0, "benefits_monthly": 0.0, "tools_monthly": 0.0, "one_time_equipment": 0.0}
    r = row.iloc[0]
    return {k: float(r[k]) if k in r.index and pd.notna(r[k]) else 0.0
            for k in ("payroll_tax_pct", "benefits_monthly", "tools_monthly", "one_time_equipment")}


def monthly_cost(salary: float, start: pd.Timestamp, periods: list[str], load: dict) -> list[float]:
    """Fully loaded cost per period for one hire, prorated by day in the start month."""
    out = []
    sp = f"{start.year:04d}-{start.month:02d}"
    for p in periods:
        if p < sp:
            out.append(0.0)
            continue
        frac = 1.0
        if p == sp:
            days = calendar.monthrange(start.year, start.month)[1]
            frac = (days - start.day + 1) / days
        base = salary / 12 * frac
        cost = base * (1 + load["payroll_tax_pct"]) + (load["benefits_monthly"] + load["tools_monthly"]) * frac
        if p == sp:
            cost += load["one_time_equipment"]
        out.append(cost)
    return out


def parse_shifts(items: list[str] | None) -> dict[str, float]:
    out = {}
    for it in items or []:
        if "=" not in it:
            raise InputError(f"shift {it!r}: use KEY=WEEKS, e.g. R-201=6 or Sales=-4")
        k, v = it.split("=", 1)
        try:
            out[k.strip()] = float(v)
        except ValueError as e:
            raise InputError(f"shift {it!r}: {v!r} is not a number of weeks") from e
    return out


def payback(salary: float, load: dict, econ: pd.Series, horizon: int = 48) -> int | None:
    ramp = max(int(econ["ramp_months"]), 1)
    full = float(econ["new_mrr_per_month_at_full"])
    gm = float(econ["gross_margin_pct"])
    monthly_cost_full = salary / 12 * (1 + load["payroll_tax_pct"]) + load["benefits_monthly"] + load["tools_monthly"]
    cum_cost, cum_gp, mrr = load["one_time_equipment"], 0.0, 0.0
    for k in range(1, horizon + 1):
        cum_cost += monthly_cost_full
        mrr += full * min(k / ramp, 1.0)
        cum_gp += mrr * gm
        if cum_gp >= cum_cost:
            return k
    return None


def build(args) -> Report:
    plan = load_table(args.hiring_plan, ["req_id", "role", "department", "planned_start", "base_salary"],
                      ["status", "expected_start"], name="hiring plan")
    plan["req_id"] = plan["req_id"].astype(str).str.strip()
    plan["base_salary"] = to_number(plan["base_salary"], "hiring plan.base_salary")
    plan["planned_start"] = to_dates(plan["planned_start"], "hiring plan.planned_start")
    if plan["planned_start"].isna().any():
        raise InputError("hiring plan: every role needs a planned_start date")
    if "expected_start" not in plan:
        plan["expected_start"] = pd.NaT
    plan["expected_start"] = to_dates(plan["expected_start"], "hiring plan.expected_start").fillna(plan["planned_start"])
    if "status" not in plan:
        plan["status"] = "open"
    plan["status"] = plan["status"].fillna("open")
    plan = plan[plan["status"].astype(str).str.strip().str.lower() != "hired"].reset_index(drop=True)
    if plan.empty:
        raise InputError("hiring plan: no open roles (every row has status hired)")
    loading = (load_table(args.loading, ["department"], ["payroll_tax_pct", "benefits_monthly", "tools_monthly", "one_time_equipment"], name="loading")
               if args.loading else pd.DataFrame({"department": ["*"]}))
    for c in ("payroll_tax_pct", "benefits_monthly", "tools_monthly", "one_time_equipment"):
        if c in loading.columns:
            loading[c] = to_number(loading[c], f"loading.{c}")
    if "payroll_tax_pct" in loading.columns and (loading["payroll_tax_pct"] > 1).any():
        raise InputError("loading: payroll_tax_pct is a decimal, e.g. 0.22 for 22%")

    shifts = parse_shifts(args.shift)
    dshifts = parse_shifts(args.shift_department)
    unknown = [k for k in shifts if k not in set(plan["req_id"])] + [k for k in dshifts if k not in set(plan["department"])]
    if unknown:
        raise InputError(f"what-if: no open role or department called {', '.join(unknown)}")
    plan["whatif_start"] = plan.apply(
        lambda r: r["expected_start"] + pd.Timedelta(weeks=shifts.get(r["req_id"], dshifts.get(r["department"], 0.0))), axis=1)

    first = min(plan["planned_start"].min(), plan["expected_start"].min(), plan["whatif_start"].min())
    fy = args.fiscal_year or first.year
    fy_periods = period_range(f"{fy}-01", f"{fy}-12")
    start_p = to_period(args.as_of) if args.as_of else f"{first.year:04d}-{first.month:02d}"
    latest = max(plan["planned_start"].max(), plan["expected_start"].max(), plan["whatif_start"].max())
    # Run at least one full month past the last start, so the final month of new_hire_cost.csv is a
    # steady month (no proration, no equipment) that the forecast can safely carry forward.
    end_p = max(add_months(max(start_p, fy_periods[-1]), 12), add_months(f"{latest.year:04d}-{latest.month:02d}", 1))
    periods = period_range(min(start_p, fy_periods[0]), end_p)

    sched = []
    for _, h in plan.iterrows():
        load = loading_for(loading, h["department"])
        for case, col in (("plan", "planned_start"), ("expected", "expected_start"), ("whatif", "whatif_start")):
            for p, c in zip(periods, monthly_cost(h["base_salary"], h[col], periods, load)):
                sched.append({"req_id": h["req_id"], "role": h["role"], "department": h["department"],
                              "case": case, "period": p, "cost": c})
    s = pd.DataFrame(sched)
    fy_cost = s[s["period"].isin(fy_periods)].groupby("case")["cost"].sum()
    slip = fy_cost.get("expected", 0) - fy_cost.get("plan", 0)
    whatif = fy_cost.get("whatif", 0) - fy_cost.get("expected", 0)

    plan["slip_weeks"] = ((plan["expected_start"] - plan["planned_start"]).dt.days / 7).round(1)
    slipped = plan[plan["slip_weeks"] > 0.5]

    r = Report(f"Headcount plan: {len(plan)} open role{'' if len(plan) == 1 else 's'}, fiscal year {fy}", AGENT)
    tiles = {"Open roles": str(len(plan)), "Slipped": f"{len(slipped)}",
             f"Slip impact on {fy} spend": money(slip, short=True, signed=True)}
    if shifts or dshifts:
        tiles[f"What-if impact on {fy} spend"] = money(whatif, short=True, signed=True)

    econ = None
    pb_rows = []
    if args.role_economics:
        econ = load_table(args.role_economics, ["role", "ramp_months", "new_mrr_per_month_at_full", "gross_margin_pct"], name="role economics")
        for c in ("ramp_months", "new_mrr_per_month_at_full", "gross_margin_pct"):
            econ[c] = to_number(econ[c], f"role economics.{c}")
        if (econ["gross_margin_pct"] > 1).any():
            raise InputError("role economics: gross_margin_pct is a decimal, e.g. 0.78 for 78%")
        for _, h in plan.iterrows():
            e = econ[econ["role"] == h["role"]]
            if e.empty:
                continue
            pb = payback(h["base_salary"], loading_for(loading, h["department"]), e.iloc[0])
            pb_rows.append({"req_id": h["req_id"], "role": h["role"], "payback_months": str(pb) if pb else "over 48"})
        if pb_rows:
            tiles["Payback (revenue roles)"] = ", ".join(sorted({f"{x['payback_months']} months" for x in pb_rows}))
    r.tiles(tiles)

    r.h2("Roles and dates")
    show = plan[["req_id", "role", "department", "status", "base_salary", "planned_start", "expected_start", "slip_weeks"]].copy()
    for c in ("planned_start", "expected_start"):
        show[c] = show[c].dt.strftime("%Y-%m-%d")
    r.table(show, {"base_salary": money, "slip_weeks": lambda v: f"{v:g}"},
            labels={"req_id": "Req", "role": "Role", "department": "Department", "status": "Status",
                    "base_salary": "Base salary", "planned_start": "Planned start",
                    "expected_start": "Expected start", "slip_weeks": "Slip (weeks)"})

    r.h2(f"Fully loaded cost in {fy}")
    by = s[s["period"].isin(fy_periods)].pivot_table(index="department", columns="case", values="cost", aggfunc="sum").fillna(0.0)
    by = by.reindex(columns=[c for c in ("plan", "expected", "whatif") if c in by.columns]).reset_index()
    if not (shifts or dshifts) and "whatif" in by:
        by = by.drop(columns="whatif")
    r.table(by, {c: money for c in by.columns if c != "department"},
            labels={"department": "Department", "plan": "Planned dates", "expected": "Expected dates",
                    "whatif": "What-if dates"})
    r.line("")
    r.line(f"Expected dates move {fy} spend by {money(slip, signed=True)} against the plan. Loaded cost = salary x "
           "(1 + payroll tax) + benefits + tools, prorated by day in the start month, plus equipment once. "
           "Roles already marked hired are left out: their cost is in payroll.")
    if shifts or dshifts:
        desc = ", ".join(f"{k} {abs(v):g} week{'' if abs(v) == 1 else 's'} {'earlier' if v < 0 else 'later'}"
                         for k, v in {**dshifts, **shifts}.items())
        r.h2("What-if")
        r.line(f"Moving {desc} than the expected dates changes {fy} spend by {money(whatif, signed=True)}.")
        nxt = period_range(add_months(fy_periods[-1], 1), add_months(fy_periods[-1], 12))
        twelve = s[s["period"].isin(nxt)].groupby("case")["cost"].sum()
        r.line(f"In the following 12 months the difference is {money(twelve.get('whatif', 0) - twelve.get('expected', 0), signed=True)}.")

    if pb_rows:
        r.h2("Payback on revenue roles")
        r.table(pd.DataFrame(pb_rows), labels={"req_id": "Req", "role": "Role", "payback_months": "Payback (months)"})
        r.line("")
        r.line("Payback = months until cumulative gross profit from the hire's new recurring revenue covers their "
               "cumulative loaded cost, using the ramp and productivity in the role economics file.")

    if args.roster:
        roster = load_table(args.roster, ["department", "annual_salary"], ["employee_id", "role", "start_date"], name="roster")
        roster["annual_salary"] = to_number(roster["annual_salary"], "roster.annual_salary")
        r.h2("Roster vs payroll")
        rost = (roster.groupby("department")["annual_salary"].sum() / 12).rename("roster_monthly")
        heads = roster.groupby("department").size().rename("headcount")
        rec = pd.concat([heads, rost], axis=1).reset_index()
        if args.actuals:
            act = load_table(args.actuals, ["period", "account", "amount"], ["department"], name="actuals")
            if "department" not in act.columns:
                raise InputError("actuals: the payroll tie-out needs a department column")
            accts = {a.strip() for a in args.salary_accounts.split(";") if a.strip()}
            last = max(act["period"])
            sal = act[(act["period"] == last) & act["account"].isin(accts)]
            if sal.empty:
                raise InputError(f"actuals: no rows in {last} for salary account(s) {', '.join(sorted(accts))}; "
                                 "set --salary-accounts")
            gl = sal.groupby("department")["amount"].sum().rename(f"gl_{last}")
            rec = rec.merge(gl.reset_index(), on="department", how="outer").fillna(0.0)
            rec["gap"] = rec[f"gl_{last}"] - rec["roster_monthly"]
            gaps = rec[rec["gap"].abs() > args.tolerance]
            r.table(rec, {c: money for c in rec.columns if c not in ("department", "headcount", "gap")}
                    | {"headcount": lambda v: f"{v:.0f}", "gap": lambda v: money(v, signed=True)},
                    labels={"department": "Department", "headcount": "Headcount", "roster_monthly": "Roster salaries / month",
                            f"gl_{last}": f"GL salaries {last}", "gap": "GL less roster"})
            r.line("")
            if gaps.empty:
                r.line(f"Roster and {last} payroll agree within {money(args.tolerance)} per department.")
            else:
                r.line("Gaps to explain before the plan is trusted: " + "; ".join(
                    f"{g['department'] or '(no department)'} payroll {money(g['gap'], signed=True)}/month vs roster" for _, g in gaps.iterrows()) +
                       ". Usual causes: a hire missing from the HRIS export, a leaver still paid, bonus or commission in salary.")
        else:
            r.table(rec, {"roster_monthly": money},
                    labels={"department": "Department", "headcount": "Headcount", "roster_monthly": "Roster salaries / month"})
            r.line("")
            r.line("Add `--actuals` to tie these salaries to payroll in the GL.")
        r.attach("roster_vs_payroll", rec)

    nh = s[s["case"] == ("whatif" if (shifts or dshifts) else "expected")].groupby("period", as_index=False)["cost"].sum()
    r.attach("new_hire_cost", nh)
    r.attach("schedule", s)
    r.h2("Next step")
    r.line("Pass `new_hire_cost.csv` to the Rolling Forecast Agent (`--new-hire-cost`) so the forecast uses these "
           + ("what-if" if (shifts or dshifts) else "expected") + " dates. Confirm expected dates with recruiting "
           "and explain any roster gap.")
    r.gate("Updated headcount plan", "CFO")
    return r


def main(argv: list[str] | None = None) -> str:
    p = base_parser(__doc__.splitlines()[0])
    p.add_argument("--hiring-plan", required=True, help="Open roles (req_id, role, department, planned_start, base_salary[, status, expected_start]).")
    p.add_argument("--loading", help="Cost loading by department or * (payroll_tax_pct, benefits_monthly, tools_monthly, one_time_equipment).")
    p.add_argument("--roster", help="Current employees (department, annual_salary) to tie to payroll.")
    p.add_argument("--actuals", help="Monthly P&L balances with department, for the payroll tie-out.")
    p.add_argument("--salary-accounts", default="6000", help="Salary account(s) in the GL, separated by ';' (default 6000).")
    p.add_argument("--tolerance", type=float, default=1_000, help="Payroll gap to ignore per department per month (default 1000).")
    p.add_argument("--role-economics", help="Revenue roles (role, ramp_months, new_mrr_per_month_at_full, gross_margin_pct).")
    p.add_argument("--shift", action="append", help="What-if: move one role, REQ=WEEKS (negative = earlier). Repeatable.")
    p.add_argument("--shift-department", action="append", help="What-if: move a department's roles, DEPT=WEEKS. Repeatable.")
    p.add_argument("--fiscal-year", type=int, help="Fiscal year to total (default: year of the first start date).")
    p.add_argument("--as-of", help="First month of the schedule (YYYY-MM).")
    args = p.parse_args(argv)
    return emit(build(args), args)


if __name__ == "__main__":
    run_cli(main)
