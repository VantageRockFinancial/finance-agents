#!/usr/bin/env python3
"""Expense Agent: which costs are trending up, and which ones need my attention?

Runs every cost line month over month against its recent average, finds the vendors
behind each movement in GL detail, separates one-offs from run-rate changes, checks
contract renewals coming up, and ranks the result by what needs a decision rather
than by size.

    python expenses.py --detail gl_detail.csv --contracts contracts.csv
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from vrfa_common import (COGS, OPEX, InputError, Report, add_months, base_parser, emit,  # noqa: E402
                         load_table, money, pct, plural, run_cli, to_dates, to_number, to_period)

AGENT = "Expense Agent"
ONE_OFF = re.compile(r"one[- ]?off|one[- ]?time|non[- ]?recurring|annual|setup|migration", re.I)


def one_off_amount(d: pd.DataFrame, period: str) -> float:
    """Total of the month's entries whose memo marks them as one-off."""
    if "memo" not in d.columns:
        return 0.0
    cur = d[d["period"] == period]
    return float(cur[cur["memo"].fillna("").astype(str).str.contains(ONE_OFF)]["amount"].sum())


def vendor_moves(d: pd.DataFrame, period: str, look: list[str]) -> pd.DataFrame:
    """Change by vendor (or by memo, when there is no vendor column) against the lookback average."""
    who = next((c for c in ("vendor", "memo") if c in d.columns), None)
    if who is None:
        return pd.DataFrame(columns=["vendor", "current", "average", "change", "new", "memo", "kind"])
    d = d.assign(**{who: d[who].fillna("(no " + who + ")").astype(str)})
    cur = d[d["period"] == period].groupby(who)["amount"].sum()
    hist = d[d["period"].isin(look)].groupby([who, "period"])["amount"].sum().unstack(fill_value=0.0)
    avg = hist.reindex(columns=look, fill_value=0.0).mean(axis=1)
    t = pd.concat([cur.rename("current"), avg.rename("average")], axis=1).fillna(0.0)
    t["change"] = t["current"] - t["average"]
    t["new"] = t["average"] == 0
    memos = (d[d["period"] == period].groupby(who)["memo"].apply(lambda m: " | ".join(m.fillna("").astype(str)))
             if "memo" in d.columns else pd.Series(dtype=str))
    t["memo"] = memos.reindex(t.index).fillna("").astype(str)
    t["kind"] = np.where(t["memo"].str.contains(ONE_OFF), "one-off",
                         np.where(t["new"], "new vendor", "run-rate"))
    return t.reindex(t["change"].abs().sort_values(ascending=False).index).reset_index().rename(columns={who: "vendor"})


def analyse(detail: pd.DataFrame, period: str, lookback: int, pct_t: float, abs_t: float):
    if lookback < 1:
        raise InputError("--lookback must be at least 1")
    if period not in set(detail["period"]):
        raise InputError(f"detail: no rows for {period}")
    # Only months the file covers count towards the average: a month before the data starts is
    # missing, not zero.
    first = min(detail["period"])
    look = [p for p in (add_months(period, -i) for i in range(lookback, 0, -1)) if p >= first]
    if not look:
        raise InputError(f"detail: nothing before {period} to compare with; the file needs at least one earlier month")
    costs = detail[detail["category"].isin([COGS, OPEX])] if "category" in detail else detail
    names = costs.drop_duplicates("account").set_index("account").get("account_name")
    m = costs.groupby(["account", "period"])["amount"].sum().unstack(fill_value=0.0)
    m = m.reindex(columns=look + [period], fill_value=0.0)
    rows = []
    for acct, s in m.iterrows():
        cur, avg, prev = s[period], s[look].mean(), s[look[-1]]
        y = s[look + [period]].values
        slope = np.polyfit(np.arange(len(y)), y, 1)[0] if len(y) > 1 else 0.0
        chg = cur - avg
        # Blank when the line had no spend in the lookback months (a new line).
        chg_pct = chg / abs(avg) * 100 if avg else float("nan") if cur else 0.0
        flagged = abs(chg) >= abs_t and (pd.isna(chg_pct) or abs(chg_pct) >= pct_t)
        drivers, run_rate, one_off = "", 0.0, 0.0
        if flagged:
            lines = costs[costs["account"] == acct]
            # One-off = this month's entries marked as such; everything else in the change is run-rate,
            # so the two always add up to the line's change.
            one_off = one_off_amount(lines, period)
            run_rate = chg - one_off
            vm = vendor_moves(lines, period, look)
            vm = vm[vm["change"].abs() >= max(abs_t * 0.1, 1)]
            drivers = "; ".join(f"{v['vendor']} {money(v['change'], short=True, signed=True)} ({v['kind']})"
                                for _, v in vm.head(4).iterrows())
        rows.append({"account": acct, "account_name": names.get(acct, "") if names is not None else "",
                     "current": cur, "average": avg, "prior_month": prev, "change_vs_avg": chg,
                     "change_pct": chg_pct, "trend_per_month": slope, "flagged": flagged,
                     "run_rate_change": run_rate, "one_off": one_off, "annualised_run_rate": run_rate * 12,
                     "drivers": drivers})
    return pd.DataFrame(rows), look


def renewals(contracts: pd.DataFrame, period: str, window_days: int) -> pd.DataFrame:
    c = contracts.copy()
    c["renewal_date"] = to_dates(c["renewal_date"], "contracts.renewal_date")
    c["notice_days"] = to_number(c["notice_days"], "contracts.notice_days").round().astype(int) if "notice_days" in c.columns else 0
    if "monthly_amount" in c.columns:
        c["monthly_amount"] = to_number(c["monthly_amount"], "contracts.monthly_amount", blank=None)
    c["notice_by"] = c["renewal_date"] - pd.to_timedelta(c["notice_days"], unit="D")
    as_of = pd.Period(period, "M").end_time.normalize()
    c["days_to_notice"] = (c["notice_by"] - as_of).dt.days
    # Contracts whose renewal date has already gone by are stale rows, not decisions. A notice date
    # that has passed while the renewal is still ahead stays in, with a negative days_to_notice.
    due = c[(c["days_to_notice"] <= window_days) & (c["renewal_date"] > as_of)].sort_values("notice_by")
    due = due.assign(renewal_date=due["renewal_date"].dt.strftime("%Y-%m-%d"), notice_by=due["notice_by"].dt.strftime("%Y-%m-%d"))
    return due


def build(args) -> Report:
    detail = load_table(args.detail, ["period", "account", "amount"], ["account_name", "category", "vendor", "memo"], name="detail")
    period = to_period(args.period) if args.period else max(detail["period"])
    t, look = analyse(detail, period, args.lookback, args.pct, args.abs)
    flagged = t[t["flagged"]].copy()
    flagged["needs_decision"] = flagged["annualised_run_rate"].abs() >= args.decision_threshold
    due = pd.DataFrame()
    if args.contracts:
        contracts = load_table(args.contracts, ["vendor", "renewal_date"], ["monthly_amount", "notice_days", "note"], name="contracts")
        due = renewals(contracts, period, args.renewal_window)
    flagged["score"] = flagged["annualised_run_rate"].abs() + flagged["one_off"].abs() * 0.1
    flagged = flagged.sort_values(["needs_decision", "score"], ascending=False)
    decisions = int(flagged["needs_decision"].sum()) + len(due)

    n_look = len(look)
    avg_name = f"{n_look}-month average" if n_look > 1 else "prior month"
    r = Report(f"Expenses: {period} against the {avg_name}", AGENT)
    r.tiles({"Cost lines": str(len(t)), "Lines moved": str(len(flagged)),
             "Need a decision": str(decisions),
             "Explained": f"{int((flagged['drivers'] != '').sum())} / {len(flagged)}",
             "Run-rate change (annualised)": money(flagged["annualised_run_rate"].sum(), short=True, signed=True)})
    r.line("")
    span = f"{look[0]} to {look[-1]} average" if n_look > 1 else f"{look[0]} amount"
    r.line(f"A line moves when {period} differs from its {span} by at least {args.pct:g}% "
           f"and {money(args.abs)}. One-offs (memo says one-off, one-time, non-recurring, setup, "
           "migration or annual) are kept apart from run-rate changes, and lines are ranked by annualised run-rate "
           f"impact, not by size. A run-rate change of {money(args.decision_threshold, short=True)} a year or more "
           "needs a decision.")
    if n_look < args.lookback:
        r.line("")
        r.line(f"The file starts in {look[0]}, so the average covers {plural(n_look, 'month')}, not {args.lookback}.")
    if "category" not in detail.columns:
        r.line("")
        r.line("The file has no category column, so every account in it is treated as a cost line.")
    r.h2("Movements, ranked by what needs a decision")
    if flagged.empty:
        r.line("No cost line moved past the threshold.")
    for _, x in flagged.iterrows():
        tag = "**Decision.** " if x["needs_decision"] else ""
        change = "new line" if pd.isna(x["change_pct"]) else pct(x["change_pct"], 0, signed=True)
        r.line(f"{tag}**{x['account']} {x['account_name']}:** {money(x['current'])} vs {money(x['average'])} average "
               f"({change}). Run-rate {money(x['run_rate_change'], short=True, signed=True)}/month "
               f"({money(x['annualised_run_rate'], short=True, signed=True)} a year), one-off {money(x['one_off'], short=True, signed=True)}.")
        if x["drivers"]:
            r.bullets([f"Behind it: {x['drivers']}"])
        r.line("")
    if not due.empty:
        r.h2(f"Contract notice dates in the next {args.renewal_window} days")
        cols = [c for c in ["vendor", "monthly_amount", "renewal_date", "notice_by", "days_to_notice", "note"] if c in due.columns]
        r.table(due[cols], {"monthly_amount": money, "days_to_notice": lambda v: f"{v:.0f}" if v >= 0 else "passed"},
                labels={"vendor": "Vendor", "monthly_amount": "Monthly amount", "renewal_date": "Renews",
                        "notice_by": "Give notice by", "days_to_notice": "Days left", "note": "Note"})
        r.line("")
        r.line(f"Days are counted from the end of {period}. Each of these renews on its current terms unless "
               "someone acts by the notice date. Decide: renew, renegotiate, or cancel.")
        r.attach("renewals", due)
    r.h2("All cost lines")
    r.table(t.sort_values("change_vs_avg", key=abs, ascending=False)[["account", "account_name", "current", "average", "change_pct", "trend_per_month"]],
            {"current": money, "average": money, "change_pct": lambda v: "new" if pd.isna(v) else pct(v, 0, signed=True),
             "trend_per_month": lambda v: money(v, signed=True)},
            labels={"account": "Account", "account_name": "Name", "current": period, "average": avg_name.capitalize(),
                    "change_pct": "Change", "trend_per_month": "Trend / month"})
    r.line("")
    r.line(f"Trend is the straight-line slope across {look[0]} to {period}.")
    r.attach("cost_lines", t)
    r.attach("movements", flagged.drop(columns=["score"]))
    r.h2("Next step")
    r.line("For each decision, write the question for its owner in one line (keep the seats, renegotiate the renewal, "
           "end the contractor) with the annual amount at stake. Confirm with owners that one-offs really are one-off.")
    r.gate(f"{plural(decisions, 'cost decision')} flagged", "CFO")
    return r


def main(argv: list[str] | None = None) -> str:
    p = base_parser(__doc__.splitlines()[0])
    p.add_argument("--detail", required=True, help="GL detail (period, account, amount[, account_name, category, vendor, memo]).")
    p.add_argument("--contracts", help="Vendor contracts (vendor, renewal_date[, monthly_amount, notice_days]).")
    p.add_argument("--period", help="Month to review (YYYY-MM). Default: latest.")
    p.add_argument("--lookback", type=int, default=6, help="Months in the comparison average (default 6).")
    p.add_argument("--pct", type=float, default=10.0, help="Percent threshold (default 10).")
    p.add_argument("--abs", type=float, default=5_000, help="Dollar threshold (default 5000).")
    p.add_argument("--decision-threshold", type=float, default=50_000, help="Annualised run-rate change that needs a decision (default 50000).")
    p.add_argument("--renewal-window", type=int, default=60, help="Days ahead to look for contract notice dates (default 60).")
    args = p.parse_args(argv)
    return emit(build(args), args)


if __name__ == "__main__":
    run_cli(main)
