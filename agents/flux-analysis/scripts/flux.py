#!/usr/bin/env python3
"""Flux Analysis Agent: what changed in the P&L, why, and is it a problem?

Compares a month to the prior month and to budget, flags lines over threshold, finds
the vendors or entries behind each move from GL detail, and carries forward reviewer
notes so next month's narrative starts from this month's corrections.

    python flux.py --balances gl_balances.csv --budget budget.csv \
        --detail gl_detail.csv --notes notes.csv --out out/flux
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from vrfa_common import (COGS, OPEX, REVENUE, InputError, Report, add_months, base_parser,  # noqa: E402
                         emit, load_table, money, pct, pnl_summary, run_cli, to_period)

AGENT = "Flux Analysis Agent"
BAL_COLS = ["period", "account", "category", "amount"]


def favourable(category: str, delta: float) -> str:
    if abs(delta) < 0.005:
        return ""
    good = delta > 0 if category == REVENUE else delta < 0
    return "fav" if good else "unfav"


def line_table(bal: pd.DataFrame, period: str, keys: list[str]) -> pd.DataFrame:
    return bal[bal["period"] == period].groupby(keys, as_index=False)["amount"].sum()


WORDS = {"fav": "favourable", "unfav": "unfavourable", "": "no change"}


def vendor_drivers(detail: pd.DataFrame, period: str, prior: str, account: str, department: str | None = None,
                   top: int = 3) -> str:
    """The vendors (or memos, when there is no vendor column) that moved most between the two months."""
    d = detail[(detail["account"] == account) & (detail["period"].isin([period, prior]))]
    if department is not None and "department" in d.columns:
        d = d[d["department"] == department]
    who = next((c for c in ("vendor", "memo") if c in d.columns), None)
    if d.empty or who is None:
        return ""
    d = d.assign(**{who: d[who].fillna("(no " + who + ")").astype(str)})
    piv = d.pivot_table(index=who, columns="period", values="amount", aggfunc="sum").fillna(0.0)
    for p in (period, prior):
        if p not in piv.columns:
            piv[p] = 0.0
    piv["chg"] = piv[period] - piv[prior]
    piv = piv.reindex(piv["chg"].abs().sort_values(ascending=False).index).head(top)
    parts = []
    for name, r in piv.iterrows():
        if abs(r["chg"]) < 1:
            continue
        tag = " (new)" if r[prior] == 0 else ""
        memo = ""
        if "memo" in d.columns and who != "memo":
            m = d[(d[who] == name) & (d["period"] == period)]["memo"]
            m = [x for x in m.astype(str) if not x.startswith(str(name))]
            memo = f" [{m[0]}]" if m else ""
        parts.append(f"{name}{tag} {money(r['chg'], short=True, signed=True)}{memo}")
    return "; ".join(parts)


def analyse(bal: pd.DataFrame, period: str, budget: pd.DataFrame | None, detail: pd.DataFrame | None,
            notes: pd.DataFrame | None, pct_threshold: float, abs_threshold: float,
            by_department: bool) -> tuple[pd.DataFrame, dict]:
    prior = add_months(period, -1)
    if period not in set(bal["period"]):
        raise InputError(f"balances: no rows for period {period}")
    if prior not in set(bal["period"]):
        raise InputError(f"balances: no rows for the prior month {prior}")
    by_dept = by_department and "department" in bal.columns
    if by_department and not by_dept:
        raise InputError("balances: --by-department needs a department column")
    if by_dept and budget is not None and "department" not in budget.columns:
        raise InputError("budget: --by-department needs a department column in the budget too")
    keys = ["account", "category"] + (["department"] if by_dept else [])
    named = [d for d in (bal, budget) if d is not None and "account_name" in d.columns]
    names = pd.concat(named).drop_duplicates("account").set_index("account")["account_name"] if named else None
    cur = line_table(bal, period, keys).rename(columns={"amount": "current"})
    pri = line_table(bal, prior, keys).rename(columns={"amount": "prior"})
    t = cur.merge(pri, on=keys, how="outer")
    if budget is not None:
        # Outer join: a budgeted line with no spend at all is still a variance.
        bud = line_table(budget, period, keys).rename(columns={"amount": "budget"})
        t = t.merge(bud, on=keys, how="outer")
    else:
        t["budget"] = float("nan")
    t = t.fillna({"current": 0.0, "prior": 0.0})
    t["vs_prior"] = t["current"] - t["prior"]
    # Percentages are left blank when there is no base to divide by (a new line, or no budget).
    t["vs_prior_pct"] = t.apply(lambda r: (r["vs_prior"] / abs(r["prior"]) * 100) if r["prior"] else float("nan") if r["current"] else 0.0, axis=1)
    t["vs_budget"] = t["current"] - t["budget"]
    t["vs_budget_pct"] = t.apply(lambda r: (r["vs_budget"] / abs(r["budget"]) * 100) if pd.notna(r["budget"]) and r["budget"] else float("nan"), axis=1)

    def over(d, p):
        return pd.notna(d) and abs(d) >= abs_threshold and (pd.isna(p) or abs(p) >= pct_threshold)

    t["flag_prior"] = t.apply(lambda r: over(r["vs_prior"], r["vs_prior_pct"]), axis=1)
    t["flag_budget"] = t.apply(lambda r: over(r["vs_budget"], r["vs_budget_pct"]), axis=1)
    t["flagged"] = t["flag_prior"] | t["flag_budget"]
    t["direction"] = t.apply(lambda r: favourable(r["category"], r["vs_prior"]), axis=1)
    t["direction_vs_budget"] = t.apply(
        lambda r: favourable(r["category"], r["vs_budget"]) if pd.notna(r["vs_budget"]) else "", axis=1)
    t.insert(1, "account_name", t["account"].map(names).fillna("") if names is not None else "")
    t["drivers"] = ""
    if detail is not None:
        t["drivers"] = t.apply(lambda r: vendor_drivers(detail, period, prior, r["account"],
                                                        r["department"] if by_dept else None) if r["flagged"] else "", axis=1)
    t["reviewer_notes"] = ""
    guidance = pd.DataFrame()
    if notes is not None and not notes.empty:
        dated = "period" in notes.columns
        n = notes[notes["period"] < period].sort_values("period", kind="stable") if dated else notes
        t["reviewer_notes"] = t["account"].map(lambda a: " | ".join(n[n["account"] == a]["note"].astype(str).tolist()[-3:]))
        if "type" in n.columns:
            guidance = n[n["type"].astype(str).str.strip().str.lower() == "correction"]
            if dated:
                guidance = guidance[guidance["period"] == prior]
    t["explanation"] = ""
    order = {REVENUE: 0, COGS: 1, OPEX: 2}
    t = t.sort_values(["flagged", "category", "account"], key=lambda s: s.map(order) if s.name == "category" else s,
                      ascending=[False, True, True]).reset_index(drop=True)

    cur_pl = pnl_summary(bal[bal["period"] == period])
    pri_pl = pnl_summary(bal[bal["period"] == prior])
    bud_pl = pnl_summary(budget[budget["period"] == period]) if budget is not None else None
    facts = {"period": period, "prior": prior, "cur": cur_pl, "pri": pri_pl, "bud": bud_pl, "guidance": guidance,
             "flagged": int(t["flagged"].sum())}
    return t, facts


def build_report(t: pd.DataFrame, f: dict, pct_threshold: float, abs_threshold: float) -> Report:
    r = Report(f"Flux analysis: {f['period']}", AGENT)
    gm_delta = f["cur"]["gross_margin_pct"] - f["pri"]["gross_margin_pct"]
    flagged = t[t["flagged"]]
    with_driver = int((flagged["drivers"] != "").sum())
    r.tiles({"Lines flagged": str(f["flagged"]),
             "With drivers found": f"{with_driver} / {len(flagged)}",
             "Gross margin": f"{f['cur']['gross_margin_pct']:.1f}% ({gm_delta:+.1f} pts)",
             "Reviewer corrections to apply": str(len(f["guidance"]))})
    r.line("")
    r.line(f"Compared {f['period']} with {f['prior']}" + (" and with budget" if f["bud"] else "") +
           f". A line is flagged when it differs from the prior month" + (" or from budget" if f["bud"] else "") +
           f" by at least {pct_threshold:g}% **and** {money(abs_threshold, short=True)}. "
           "Favourable means better for profit: revenue up or cost down.")

    r.h2("P&L summary")
    rows = []
    for k, label in [("revenue", "Revenue"), ("cogs", "Cost of revenue"), ("gross_profit", "Gross profit"),
                     ("opex", "Operating expenses"), ("ebitda", "EBITDA")]:
        row = {"Line": label, f["period"]: f["cur"][k], f["prior"]: f["pri"][k], "vs prior": f["cur"][k] - f["pri"][k]}
        if f["bud"]:
            row["Budget"] = f["bud"][k]
            row["vs budget"] = f["cur"][k] - f["bud"][k]
        rows.append(row)
    fm = {c: (lambda v: money(v)) for c in [f["period"], f["prior"], "Budget"]}
    fm.update({c: (lambda v: money(v, signed=True)) for c in ["vs prior", "vs budget"]})
    r.table(pd.DataFrame(rows), fm)
    r.line("")
    r.line(f"Gross margin {f['cur']['gross_margin_pct']:.1f}% vs {f['pri']['gross_margin_pct']:.1f}% in {f['prior']}"
           + (f" and {f['bud']['gross_margin_pct']:.1f}% budget" if f["bud"] else "") + ".")

    r.h2("Flagged lines")
    if flagged.empty:
        r.line("No line crossed the threshold.")
    for _, x in flagged.iterrows():
        dept = f" ({x['department']})" if "department" in x and isinstance(x.get("department"), str) and x["department"] else ""
        change = "new line" if pd.isna(x["vs_prior_pct"]) else pct(x["vs_prior_pct"], signed=True)
        r.line(f"### {x['account']} {x['account_name']}{dept}: {money(x['vs_prior'], short=True, signed=True)} vs prior "
               f"month ({change}), {WORDS[x['direction']]}")
        why = " and ".join(w for w, on in (("prior month", x["flag_prior"]), ("budget", x["flag_budget"])) if on)
        bits = [f"Flagged against {why}. {f['period']} {money(x['current'])}, {f['prior']} {money(x['prior'])}"]
        if pd.notna(x["budget"]):
            bits.append(f"budget {money(x['budget'])} ({money(x['vs_budget'], short=True, signed=True)} vs budget, "
                        f"{WORDS[x['direction_vs_budget']]})")
        r.bullets([", ".join(bits)])
        if x["drivers"]:
            r.bullets([f"Drivers in GL detail: {x['drivers']}"])
        if x["reviewer_notes"]:
            r.bullets([f"Past reviewer notes: {x['reviewer_notes']}"])
        r.line("")

    if not f["guidance"].empty:
        r.h2(f"Reviewer corrections from {f['prior']} to apply")
        r.bullets([f"{g['account']}: {g['note']}" for _, g in f["guidance"].iterrows()])

    r.h2("Next step")
    r.line("Write one or two sentences per flagged line saying what moved, why (from the drivers), and whether it "
           "needs action. Put them in the `explanation` column of `flagged_lines.csv`. After review, save the "
           "reviewer's edits to the notes file as `correction` rows so next month starts from them.")
    out = t.copy()
    r.attach("flagged_lines", out[out["flagged"]].drop(columns=["flagged"]))
    r.attach("all_lines", out)
    r.gate("Variance narrative ready for the board pack", "FP&A lead")
    return r


def main(argv: list[str] | None = None) -> str:
    p = base_parser(__doc__.splitlines()[0])
    p.add_argument("--balances", required=True, help="Monthly P&L balances (period, account, category, amount).")
    p.add_argument("--budget", help="Budget in the same layout.")
    p.add_argument("--detail", help="GL detail lines (period, account, vendor, memo, amount) to find drivers.")
    p.add_argument("--notes", help="Past explanations and reviewer corrections (period, account, type, note).")
    p.add_argument("--period", help="Month to analyse, YYYY-MM. Default: latest in balances.")
    p.add_argument("--pct", type=float, default=5.0, help="Percent threshold (default 5).")
    p.add_argument("--abs", type=float, default=10_000, help="Dollar threshold (default 10000).")
    p.add_argument("--by-department", action="store_true", help="Analyse account x department instead of account.")
    args = p.parse_args(argv)

    bal = load_table(args.balances, BAL_COLS, ["account_name", "department"], name="balances")
    bal["account"] = bal["account"].astype(str)
    budget = None
    if args.budget:
        budget = load_table(args.budget, BAL_COLS, ["account_name", "department"], name="budget")
        budget["account"] = budget["account"].astype(str)
    detail = None
    if args.detail:
        detail = load_table(args.detail, ["period", "account", "amount"], ["vendor", "memo", "department"], name="detail")
        detail["account"] = detail["account"].astype(str)
    notes = None
    if args.notes:
        notes = load_table(args.notes, ["account", "note"], ["period", "type"], name="notes")
        notes["account"] = notes["account"].astype(str)
    if "department" in bal.columns:
        bal["department"] = bal["department"].fillna("")
        if budget is not None and "department" in budget.columns:
            budget["department"] = budget["department"].fillna("")
    period = to_period(args.period) if args.period else max(bal["period"])
    t, facts = analyse(bal, period, budget, detail, notes, args.pct, args.abs, args.by_department)
    return emit(build_report(t, facts, args.pct, args.abs), args)


if __name__ == "__main__":
    run_cli(main)
