#!/usr/bin/env python3
"""Budget Reallocation Agent: where is budget sitting unused, and where would it earn more?

For each budget line it projects spend to the end of the window from commitments and
recent run-rate, finds budget that will not be spent, finds lines returning well
above plan, and proposes moves between them with the trade-off written out. It moves
nothing: the output is a proposal for a decision.

    python reallocate.py --actuals gl_balances.csv --budget budget.csv \
        --commitments commitments.csv --performance performance.csv --through 2026-12
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from vrfa_common import (OPEX, InputError, Report, base_parser, emit, load_table, money,  # noqa: E402
                         period_range, plural, run_cli, to_number, to_period)

AGENT = "Budget Reallocation Agent"


def match_departments(df: pd.DataFrame, lines: pd.DataFrame, label: str) -> pd.DataFrame:
    """Give every row a department. A row without one takes the department of its account
    when the budget has exactly one for it; otherwise the file has to say which."""
    df = df.copy()
    if "department" not in df.columns:
        df["department"] = ""
    depts = lines.groupby("account")["department"].agg(lambda d: sorted(set(d)))
    for i, r in df.iterrows():
        if r["department"]:
            continue
        options = depts.get(r["account"], [])
        if len(options) == 1:
            df.at[i, "department"] = options[0]
        elif len(options) > 1:
            raise InputError(f"{label}: account {r['account']} is budgeted in {len(options)} departments "
                             f"({', '.join(options)}); add a department column to say which one")
    return df


def analyse(actuals, budget, commitments, performance, start, as_of, end, min_unused, min_uplift):
    window = period_range(start, end)
    spent_months = [p for p in window if p <= as_of]
    future = [p for p in window if p > as_of]
    if not future:
        raise InputError("--through must be after the last actual month, so there is budget left to move")
    keys = ["account", "department"]
    b = budget[budget["period"].isin(window) & (budget["category"] == OPEX)]
    a = actuals[actuals["period"].isin(spent_months) & (actuals["category"] == OPEX)]
    named = [d for d in (budget, actuals) if "account_name" in d.columns]
    names = pd.concat(named).drop_duplicates("account").set_index("account")["account_name"] if named else None
    bud = b.groupby(keys)["amount"].sum().rename("budget")
    bud_future = b[b["period"].isin(future)].groupby(keys)["amount"].sum().rename("budget_remaining_plan")
    spent = a.groupby(keys)["amount"].sum().rename("spent")
    last3 = spent_months[-3:]
    run = (actuals[actuals["period"].isin(last3) & (actuals["category"] == OPEX)]
           .groupby(keys)["amount"].sum() / max(len(last3), 1)).rename("run_rate")
    t = pd.concat([bud, bud_future, spent, run], axis=1).fillna(0.0).reset_index()
    c = commitments.groupby(keys)["committed_remaining"].sum() if commitments is not None else pd.Series(dtype=float)
    t["committed"] = t.apply(lambda r: float(c.get((r["account"], r["department"]), 0.0)), axis=1)
    t["has_commitment_data"] = t.apply(lambda r: (r["account"], r["department"]) in c.index, axis=1)
    t["remaining"] = t["budget"] - t["spent"]
    # Expected spend for the rest of the window: the larger of what is committed and the recent run-rate.
    t["expected_rest"] = t.apply(lambda r: max(r["committed"], r["run_rate"] * len(future)), axis=1)
    t["likely_unused"] = (t["remaining"] - t["expected_rest"]).clip(lower=0)
    t["projected_over"] = (t["expected_rest"] - t["remaining"]).clip(lower=0)
    t.insert(2, "account_name", t["account"].map(names).fillna("") if names is not None else "")

    perf = performance.copy() if performance is not None else pd.DataFrame(columns=keys + ["plan_return", "actual_return", "max_additional_spend"])
    t = t.merge(perf, on=keys, how="left")
    t["return_vs_plan"] = t["actual_return"] / t["plan_return"].where(t["plan_return"] > 0)

    donors = t[(t["likely_unused"] >= min_unused)].sort_values("likely_unused", ascending=False)
    receivers = t[(t["return_vs_plan"] >= min_uplift) & (t["max_additional_spend"].fillna(0) > 0)]
    receivers = receivers.sort_values("return_vs_plan", ascending=False)

    moves = []
    pool = {i: d["likely_unused"] for i, d in donors.iterrows()}
    for j, rcv in receivers.iterrows():
        room = float(rcv["max_additional_spend"])
        over_left = float(rcv["projected_over"])
        for i, d in donors.iterrows():
            if room <= 0:
                break
            if i == j or pool[i] <= 0:
                continue
            # Round down to whole thousands so a move never exceeds the unused budget or the receiver's cap.
            amt = min(room, pool[i])
            amt = float(amt // 1000 * 1000) if amt >= 1000 else amt
            if amt <= 0:
                continue
            pool[i] -= amt
            room -= amt
            gain = amt * float(rcv["actual_return"])
            lost = amt * float(d["actual_return"]) if pd.notna(d.get("actual_return")) else None
            metric = rcv.get("metric") if isinstance(rcv.get("metric"), str) and rcv.get("metric") else "return per $1"
            d_name, r_name = d["account_name"] or d["account"], rcv["account_name"] or rcv["account"]
            trade = (f"{d_name} is not on track to spend this budget. {r_name} is returning "
                     f"{rcv['actual_return']:g} ({metric}) against a plan of {rcv['plan_return']:g}. At that rate "
                     f"{money(amt, short=True)} returns about {money(gain, short=True)}")
            trade += (f", against about {money(lost, short=True)} at the donor line's current return." if lost is not None
                      else "; the donor line has no return measure to compare.")
            if over_left > 0:
                covers = ("this move covers" if over_left >= amt
                          else f"{money(over_left, short=True)} of this move covers")
                trade += (f" {r_name} is already heading {money(rcv['projected_over'], short=True)} over its own "
                          f"budget at the current run-rate, so {covers} spend already in the run-rate, not new spend.")
                over_left -= min(over_left, amt)
            trade += " Risk: returns usually fall as spend rises, so treat the gain as an upper bound."
            moves.append({"from_account": d["account"], "from": d["account_name"], "from_department": d["department"],
                          "to_account": rcv["account"], "to": rcv["account_name"], "to_department": rcv["department"],
                          "amount": amt, "expected_return": gain, "tradeoff": trade})
    cols = ["from_account", "from", "from_department", "to_account", "to", "to_department", "amount",
            "expected_return", "tradeoff"]
    return t, pd.DataFrame(moves, columns=cols), {"window": window, "future": future}


def build(args) -> Report:
    cols = ["period", "account", "category", "amount"]
    actuals = load_table(args.actuals, cols, ["account_name", "department"], name="actuals")
    budget = load_table(args.budget, cols, ["account_name", "department"], name="budget")
    for d in (actuals, budget):
        if "department" not in d.columns:
            d["department"] = ""
    lines = pd.concat([budget, actuals])[["account", "department"]].drop_duplicates()
    commitments = None
    unmatched: list[str] = []
    if args.commitments:
        commitments = load_table(args.commitments, ["account", "committed_remaining"], ["department", "note"], name="commitments")
        commitments = match_departments(commitments, lines, "commitments")
        commitments["committed_remaining"] = to_number(commitments["committed_remaining"], "commitments.committed_remaining")
    performance = None
    if args.performance:
        performance = load_table(args.performance, ["account", "plan_return", "actual_return"],
                                 ["department", "metric", "max_additional_spend"], name="performance")
        performance = match_departments(performance, lines, "performance")
        if "max_additional_spend" not in performance:
            performance["max_additional_spend"] = 0.0
        for col in ("plan_return", "actual_return", "max_additional_spend"):
            performance[col] = to_number(performance[col], f"performance.{col}",
                                         blank=0.0 if col == "max_additional_spend" else None)
        if performance.duplicated(["account", "department"]).any():
            raise InputError("performance: more than one row for the same account and department")
    known = set(map(tuple, lines.to_numpy()))
    for label, df in (("commitments", commitments), ("performance", performance)):
        if df is not None:
            unmatched += [f"{label}: {a}{' / ' + dp if dp else ''}" for a, dp in zip(df["account"], df["department"])
                          if (a, dp) not in known]
    as_of = max(actuals["period"])
    end = to_period(args.through) if args.through else f"{as_of[:4]}-12"
    start = to_period(args.start) if args.start else f"{end[:4]}-01"
    if start > end:
        raise InputError(f"--start {start} is after --through {end}")
    t, moves, f = analyse(actuals, budget, commitments, performance, start, as_of, end, args.min_unused, args.min_uplift)

    d = t[t["likely_unused"] >= args.min_unused].sort_values("likely_unused", ascending=False)
    over = t[t["projected_over"] >= args.min_unused].sort_values("projected_over", ascending=False)
    unused = d["likely_unused"].sum()
    floor = money(args.min_unused, short=True)
    r = Report(f"Budget reallocation: {start} to {end}, actuals through {as_of}", AGENT)
    r.tiles({"Lines scanned": str(len(t)), "Likely unused budget": money(unused, short=True),
             "Projected overruns": money(over["projected_over"].sum(), short=True),
             "Moves proposed": f"{len(moves)} ({money(moves['amount'].sum() if len(moves) else 0.0, short=True)})",
             "EBITDA impact of moves": "$0 (spend-neutral)"})
    r.line("")
    r.line(f"Operating expense lines only. Expected spend for the remaining {plural(len(f['future']), 'month')} is "
           "the larger of what is committed and the last three months' run-rate. Budget beyond that is counted as "
           f"likely unused. The unused and overrun tiles count lines of {floor} or more, as listed below.")
    r.h2("Budget likely to go unused")
    r.table(d[["account", "account_name", "department", "budget", "spent", "committed", "run_rate", "likely_unused"]],
            {c: money for c in ["budget", "spent", "committed", "run_rate", "likely_unused"]},
            labels={"account": "Account", "account_name": "Name", "department": "Department", "budget": "Budget",
                    "spent": "Spent to date", "committed": "Committed", "run_rate": "Monthly run-rate",
                    "likely_unused": "Likely unused"})
    if not d.empty:
        r.line("")
        r.line(f"Releasing this budget instead of moving it would add {money(unused, short=True)} to EBITDA against "
               "budget, before the overruns below.")
    no_commit = d[~d["has_commitment_data"]]
    if not no_commit.empty and commitments is not None:
        r.line("")
        r.line("No commitment data for: " + ", ".join(
            f"{x['account_name'] or x['account']}{' (' + x['department'] + ')' if x['department'] else ''}"
            for _, x in no_commit.iterrows()) + ". Confirm with the owner that nothing is contracted before moving it.")
    if unmatched:
        r.line("")
        r.line("Rows that match no budget or actual line, and were ignored: " + "; ".join(unmatched) +
               ". Check the account and department.")
    if not over.empty:
        r.h2("Lines heading over budget")
        r.table(over[["account", "account_name", "department", "remaining", "expected_rest", "projected_over"]],
                {c: money for c in ["remaining", "expected_rest", "projected_over"]},
                labels={"account": "Account", "account_name": "Name", "department": "Department",
                        "remaining": "Budget remaining", "expected_rest": "Expected spend to end",
                        "projected_over": "Projected overrun"})
        r.line("")
        r.line("The run-rate is the last three months' average, so a one-off in those months overstates the overrun.")
    r.h2("Spend returning above plan")
    rc = t[t["return_vs_plan"].notna()].sort_values("return_vs_plan", ascending=False)
    if rc.empty:
        r.line("No performance data given, so no receiving lines can be ranked. Add a performance file to get moves.")
    else:
        r.table(rc[["account", "account_name", "department", "plan_return", "actual_return", "return_vs_plan", "max_additional_spend"]],
                {"plan_return": lambda v: f"{v:g}", "actual_return": lambda v: f"{v:g}",
                 "return_vs_plan": lambda v: f"{v:.1f}x", "max_additional_spend": money},
                labels={"account": "Account", "account_name": "Name", "department": "Department",
                        "plan_return": "Planned return", "actual_return": "Actual return",
                        "return_vs_plan": "Actual vs plan", "max_additional_spend": "Room for more spend"})
        r.line("")
        r.line(f"A line can receive budget when its return is at least {args.min_uplift:g}x plan and it has room "
               "for more spend. Returns and room come from the performance file.")
    r.h2("Proposed moves")
    if moves.empty:
        r.line("No move meets the thresholds.")
    for k, m in moves.iterrows():
        r.line(f"**{k + 1}. {money(m['amount'], short=True)} from {m['from']} ({m['from_department']}) to {m['to']} "
               f"({m['to_department']}).** {m['tradeoff']}")
        r.line("")
    r.attach("lines", t)
    r.attach("proposed_moves", moves)
    r.h2("Next step")
    r.line("Confirm each donor line with its owner (nothing contracted, nothing planned that is not in the books), "
           "then put the moves to the budget holder as a decision. Nothing moves without one.")
    r.gate(f"{plural(len(moves), 'reallocation')} proposed", "CFO")
    return r


def main(argv: list[str] | None = None) -> str:
    p = base_parser(__doc__.splitlines()[0])
    p.add_argument("--actuals", required=True, help="Monthly P&L balances with department.")
    p.add_argument("--budget", required=True, help="Budget in the same layout.")
    p.add_argument("--commitments", help="Committed spend not yet in actuals (account, department, committed_remaining).")
    p.add_argument("--performance", help="Return per line (account, department, plan_return, actual_return, max_additional_spend).")
    p.add_argument("--start", help="First month of the budget window. Default: January of --through's year.")
    p.add_argument("--through", help="Last month of the budget window, e.g. quarter or year end. Default: December.")
    p.add_argument("--min-unused", type=float, default=10_000, help="Smallest unused amount worth moving (default 10000).")
    p.add_argument("--min-uplift", type=float, default=1.5, help="Receiving line must return this multiple of plan (default 1.5).")
    args = p.parse_args(argv)
    return emit(build(args), args)


if __name__ == "__main__":
    run_cli(main)
