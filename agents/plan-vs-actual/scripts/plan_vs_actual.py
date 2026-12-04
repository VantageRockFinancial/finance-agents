#!/usr/bin/env python3
"""Plan vs. Actual Agent: where did we miss plan, and was it timing, volume, price or cost?

Compares year-to-date actuals with the budget line by line and splits each miss into
timing (known items expected to land later), volume and price (where you give
volumes), and cost or rate. It then updates the full-year outlook from that split.

    python plan_vs_actual.py --actuals gl_balances.csv --budget budget.csv \
        --volumes volumes.csv --timing timing_items.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from vrfa_common import (COGS, OPEX, REVENUE, InputError, Report, add_months, base_parser,  # noqa: E402
                         emit, load_table, money, pct, period_range, run_cli, to_number, to_period)

AGENT = "Plan vs. Actual Agent"
CAUSES = ["timing", "volume", "price", "cost", "unexplained"]
CAUSE_LABELS = {"timing": "Timing", "volume": "Volume", "price": "Price", "cost": "Cost or rate",
                "unexplained": "Unexplained"}


def profit_effect(category: str, delta: float) -> float:
    """Variance expressed as its effect on profit (positive = good)."""
    return delta if category == REVENUE else -delta


def decompose(acct_act: pd.DataFrame, acct_plan: pd.DataFrame, vols: pd.DataFrame | None) -> tuple[float, float]:
    """Monthly price/volume split. Returns (volume, price_or_rate) in amount terms."""
    if vols is None or vols.empty:
        return 0.0, 0.0
    vol_total = price_total = 0.0
    for _, v in vols.iterrows():
        a = float(acct_act.get(v["period"], 0.0))
        p = float(acct_plan.get(v["period"], 0.0))
        pq, aq = float(v["plan_volume"]), float(v["actual_volume"])
        if pq <= 0 or aq <= 0:
            continue
        pp, ap = p / pq, a / aq
        vol_total += (aq - pq) * pp
        price_total += (ap - pp) * aq
    return vol_total, price_total


def analyse(actuals, budget, vols, timing, through, fy_start, min_abs):
    ytd = period_range(fy_start, through)
    fy = period_range(fy_start, add_months(fy_start, 11))
    remaining = [p for p in fy if p > through]
    named = [d for d in (actuals, budget) if "account_name" in d.columns]
    names = pd.concat(named).drop_duplicates("account").set_index("account")["account_name"] if named else None
    cats = pd.concat([actuals, budget]).drop_duplicates("account").set_index("account")["category"]
    a_m = actuals[actuals["period"].isin(ytd)].groupby(["account", "period"])["amount"].sum()
    b_m = budget[budget["period"].isin(ytd)].groupby(["account", "period"])["amount"].sum()
    rows = []
    for acct in sorted(set(a_m.index.get_level_values(0)) | set(b_m.index.get_level_values(0))):
        cat = cats[acct]
        act = a_m[acct] if acct in a_m.index.get_level_values(0) else pd.Series(dtype=float)
        pln = b_m[acct] if acct in b_m.index.get_level_values(0) else pd.Series(dtype=float)
        A, P = float(act.sum()), float(pln.sum())
        var = A - P
        t_items = timing[timing["account"] == acct] if timing is not None else pd.DataFrame()
        t_amt = float(t_items["ytd_amount"].sum()) if not t_items.empty else 0.0
        # A timing item is stated as the miss it explains: a revenue shortfall or a cost overspend that
        # reverses later. It never explains more than the miss itself. If the line is on the good side
        # of plan anyway, the item is kept and the underlying beat is that much larger.
        timing_part = -t_amt if cat == REVENUE else t_amt
        if timing_part * var > 0 and abs(timing_part) > abs(var):
            timing_part = var
        rest = var - timing_part
        v = vols[vols["account"] == acct] if vols is not None else None
        vol, price = decompose(act, pln, v)
        parts = dict.fromkeys(CAUSES, 0.0)
        parts["timing"] = timing_part
        # Volume and price (or rate) share what is left after timing, in proportion to the monthly
        # split. If the two nearly cancel, that proportion is meaningless, so the rest is left whole.
        share = rest / (vol + price) if abs(vol + price) > 0.005 else None
        if share is not None and 0 <= share <= 3:
            parts["volume"] = vol * share
            parts["price" if cat == REVENUE else "cost"] = price * share
        elif cat == REVENUE:
            parts["unexplained"] = rest
        else:
            parts["cost"] = rest
        rows.append({"account": acct, "account_name": names.get(acct, "") if names is not None else "",
                     "category": cat, "ytd_actual": A, "ytd_plan": P, "variance": var,
                     "variance_pct": (var / abs(P) * 100) if P else float("nan"),
                     "profit_effect": profit_effect(cat, var),
                     **{c: parts[c] for c in CAUSES},
                     "timing_items": "; ".join(t_items["item"].astype(str)) if not t_items.empty else ""})
    t = pd.DataFrame(rows)
    t["material"] = t["variance"].abs() >= min_abs

    # Full-year outlook: YTD actual + remaining plan + non-timing run-rate of the last 3 months
    # + timing items that will not land inside the fiscal year.
    fy_plan = budget[budget["period"].isin(fy)]
    last3 = [p for p in ytd[-3:]]
    out_rows = []
    for _, r in t.iterrows():
        acct = r["account"]
        rem_plan = float(fy_plan[(fy_plan["account"] == acct) & (fy_plan["period"].isin(remaining))]["amount"].sum())
        a3 = float(sum(a_m.get((acct, p), 0.0) for p in last3))
        p3 = float(sum(b_m.get((acct, p), 0.0) for p in last3))
        t_items = timing[timing["account"] == acct] if timing is not None else pd.DataFrame()
        monthly_timing = 0.0
        late = 0.0
        if not t_items.empty:
            for _, ti in t_items.iterrows():
                m = float(ti["monthly_amount"])
                monthly_timing += m
                exp = to_period(ti["expected_period"]) if pd.notna(ti.get("expected_period")) else None
                months_missing = len([p for p in remaining if exp is None or p < exp])
                late += m * months_missing
        # The recent gap to plan includes the timing items, so they are taken out of the run-rate and
        # put back only for the months they are still outstanding before year end.
        sign = -1 if r["category"] == REVENUE else 1
        run_rate_gap = (a3 - p3) / max(len(last3), 1) - sign * monthly_timing
        persist = run_rate_gap * len(remaining)
        outlook = r["ytd_actual"] + rem_plan + persist + sign * late
        out_rows.append({"account": acct, "fy_plan": float(fy_plan[fy_plan["account"] == acct]["amount"].sum()),
                         "fy_outlook": outlook})
    o = pd.DataFrame(out_rows)
    t = t.merge(o, on="account")
    t["outlook_vs_plan"] = t["fy_outlook"] - t["fy_plan"]
    return t, {"ytd": ytd, "remaining": remaining, "fy": fy}


def pnl(t: pd.DataFrame, col: str) -> float:
    rev = t[t["category"] == REVENUE][col].sum()
    cost = t[t["category"].isin([COGS, OPEX])][col].sum()
    return rev - cost


def build(args) -> Report:
    cols = ["period", "account", "category", "amount"]
    actuals = load_table(args.actuals, cols, ["account_name"], name="actuals")
    budget = load_table(args.budget, cols, ["account_name"], name="budget")
    vols = None
    if args.volumes:
        vols = load_table(args.volumes, ["period", "account", "plan_volume", "actual_volume"], ["metric"], name="volumes")
        for c in ("plan_volume", "actual_volume"):
            vols[c] = to_number(vols[c], f"volumes.{c}")
    timing = None
    if args.timing:
        timing = load_table(args.timing, ["account", "item"], ["ytd_amount", "monthly_amount", "expected_period", "note"], name="timing")
        for c in ("ytd_amount", "monthly_amount"):
            if c not in timing.columns:
                timing[c] = 0.0
            timing[c] = to_number(timing[c], f"timing.{c}").abs()
    through = to_period(args.through) if args.through else max(actuals["period"])
    fy_start = to_period(args.fy_start) if args.fy_start else f"{through[:4]}-01"
    if fy_start > through:
        raise InputError(f"--fy-start {fy_start} is after the last month, {through}")
    if through > add_months(fy_start, 11):
        raise InputError(f"{through} is outside the fiscal year starting {fy_start}; set --fy-start")
    if through not in set(budget["period"]):
        raise InputError(f"budget: no plan for {through}")
    if through not in set(actuals["period"]):
        raise InputError(f"actuals: no rows for {through}")
    t_all, f = analyse(actuals, budget, vols, timing, through, fy_start, args.min)
    # The report works to EBITDA, so lines in the `other` category stay in lines.csv only.
    t = t_all[t_all["category"].isin([REVENUE, COGS, OPEX])]
    no_plan = [p for p in f["remaining"] if p not in set(budget["period"])]

    rev = t[t["category"] == REVENUE]
    opex = t[t["category"] == OPEX]
    rev_pct = rev["variance"].sum() / rev["ytd_plan"].sum() * 100 if rev["ytd_plan"].sum() else 0.0
    opex_pct = opex["variance"].sum() / opex["ytd_plan"].sum() * 100 if opex["ytd_plan"].sum() else 0.0
    profit_by_cause = {c: sum(profit_effect(r["category"], r[c]) for _, r in t.iterrows()) for c in CAUSES}
    total_abs = sum(abs(v) for v in profit_by_cause.values()) or 1.0
    timing_share = abs(profit_by_cause["timing"]) / total_abs * 100
    outlook_change = pnl(t, "fy_outlook") - pnl(t, "fy_plan")

    r = Report(f"Plan vs. actual: {fy_start} to {through}", AGENT)
    r.tiles({"Lines compared": str(len(t)), "Revenue vs plan": pct(rev_pct, signed=True),
             "Opex vs plan": pct(opex_pct, signed=True),
             "Timing share of variance": f"{timing_share:.0f}%",
             "Full-year EBITDA outlook vs plan": money(outlook_change, short=True, signed=True)})
    r.h2("Year to date")
    summ = pd.DataFrame([
        {"Line": "Revenue", "Actual": rev["ytd_actual"].sum(), "Plan": rev["ytd_plan"].sum(), "Variance": rev["variance"].sum()},
        {"Line": "Cost of revenue", "Actual": t[t["category"] == COGS]["ytd_actual"].sum(),
         "Plan": t[t["category"] == COGS]["ytd_plan"].sum(), "Variance": t[t["category"] == COGS]["variance"].sum()},
        {"Line": "Operating expenses", "Actual": opex["ytd_actual"].sum(), "Plan": opex["ytd_plan"].sum(), "Variance": opex["variance"].sum()},
        {"Line": "EBITDA", "Actual": pnl(t, "ytd_actual"), "Plan": pnl(t, "ytd_plan"), "Variance": pnl(t, "ytd_actual") - pnl(t, "ytd_plan")},
    ])
    r.table(summ, {"Actual": money, "Plan": money, "Variance": lambda v: money(v, signed=True)})
    r.h2("Why: EBITDA effect by cause")
    causes = [{"Cause": CAUSE_LABELS[c], "EBITDA effect": v} for c, v in profit_by_cause.items() if abs(v) >= 0.5]
    causes.append({"Cause": "Total EBITDA variance", "EBITDA effect": sum(profit_by_cause.values())})
    r.table(pd.DataFrame(causes), {"EBITDA effect": lambda v: money(v, signed=True)})
    r.line("")
    r.line("Positive is better for EBITDA. Timing: misses you have said will land later (timing file). Volume and "
           "price: from the volumes file, after timing. Cost or rate: spend level or rate on cost lines. "
           "Unexplained: revenue lines with no volume data or timing item. Timing share of variance is timing as a "
           "share of the causes above, each taken at its absolute size.")

    r.h2(f"Material lines (at least {money(args.min, short=True)})")
    m = t[t["material"]].copy()
    m["abs"] = m["variance"].abs()
    m = m.sort_values("abs", ascending=False)
    if m.empty:
        r.line("No line is that far from plan.")
    for _, x in m.iterrows():
        split = ", ".join(f"{CAUSE_LABELS[c].lower()} {money(x[c], short=True, signed=True)}" for c in CAUSES if abs(x[c]) >= 0.5)
        word = "favourable" if x["profit_effect"] > 0 else "unfavourable"
        r.line(f"**{x['account']} {x['account_name']}:** {money(x['variance'], short=True, signed=True)} "
               f"({pct(x['variance_pct'], signed=True)}) vs plan, {word}. Split: {split or 'none'}."
               + (f" Timing items: {x['timing_items']}." if x["timing_items"] else ""))
        r.line("")
    r.line("Amounts are actual less plan, so a cost line above plan shows as a positive, unfavourable variance.")
    r.h2("Full-year outlook")
    r.line(f"Outlook = year-to-date actual + remaining plan ({len(f['remaining'])} months) + the last three months' "
           "gap to plan carried forward, with timing items counted only until the month they are expected to land.")
    r.table(pd.DataFrame([
        {"Line": "Revenue", "FY plan": t[t["category"] == REVENUE]["fy_plan"].sum(), "FY outlook": t[t["category"] == REVENUE]["fy_outlook"].sum()},
        {"Line": "Costs (cost of revenue and opex)", "FY plan": t[t["category"] != REVENUE]["fy_plan"].sum(), "FY outlook": t[t["category"] != REVENUE]["fy_outlook"].sum()},
        {"Line": "EBITDA", "FY plan": pnl(t, "fy_plan"), "FY outlook": pnl(t, "fy_outlook")},
    ]).assign(Change=lambda d: d["FY outlook"] - d["FY plan"]),
        {"FY plan": money, "FY outlook": money, "Change": lambda v: money(v, signed=True)},
        labels={"Change": "Outlook vs plan"})
    if no_plan:
        r.line("")
        r.line(f"The budget file has no rows for {', '.join(no_plan)}, so the full-year plan and outlook leave "
               "those months out. Add the full fiscal year to the budget.")
    if not f["remaining"]:
        r.line("")
        r.line("The fiscal year is complete, so the outlook equals the actuals.")
    r.attach("lines", t_all.drop(columns=["material"]))
    r.h2("Next step")
    r.line("Turn the material lines into a short note per department head: what missed, which cause, and what they "
           "would do about it. Ask owners to confirm timing items; anything unexplained needs volume data or an owner's answer.")
    r.gate("Budget review ready for department heads", "FP&A lead")
    return r


def main(argv: list[str] | None = None) -> str:
    p = base_parser(__doc__.splitlines()[0])
    p.add_argument("--actuals", required=True, help="Monthly P&L balances (period, account, category, amount).")
    p.add_argument("--budget", required=True, help="Budget in the same layout.")
    p.add_argument("--volumes", help="Operating volumes (period, account, plan_volume, actual_volume).")
    p.add_argument("--timing", help="Known timing items (account, item, ytd_amount[, monthly_amount, expected_period]).")
    p.add_argument("--through", help="Last month to include (YYYY-MM). Default: latest actual.")
    p.add_argument("--fy-start", help="First month of the fiscal year (YYYY-MM). Default: January.")
    p.add_argument("--min", type=float, default=10_000, help="Smallest variance to discuss (default 10000).")
    args = p.parse_args(argv)
    return emit(build(args), args)


if __name__ == "__main__":
    run_cli(main)
