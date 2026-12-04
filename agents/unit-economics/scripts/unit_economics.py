#!/usr/bin/env python3
"""Unit Economics Agent: which customers, products and channels actually make money?

Allocates cost of revenue by product and support cost by ticket volume down to each
customer, then rolls up contribution margin, CAC and CAC payback by segment and
margin by product, for the latest window and the one before it.

    python unit_economics.py --revenue revenue_by_customer.csv --cogs cogs_by_product.csv \
        --support-cost support_cost.csv --tickets support_tickets.csv --sm-spend sm_spend.csv
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from vrfa_common import (InputError, Report, add_months, base_parser, emit, load_table,  # noqa: E402
                         money, pct, period_range, run_cli, to_number, to_period)

AGENT = "Unit Economics Agent"


def allocate(rev: pd.DataFrame, cogs: pd.DataFrame | None, support: pd.DataFrame | None,
             tickets: pd.DataFrame | None) -> pd.DataFrame:
    """Return revenue rows (period, customer, segment, product) with cogs and support allocated."""
    r = rev.copy()
    r["cogs"] = 0.0
    if cogs is not None:
        prod_rev = r.groupby(["period", "product"])["revenue"].transform("sum")
        c = cogs.groupby(["period", "product"])["amount"].sum()
        r["cogs"] = [c.get((p, pr), 0.0) for p, pr in zip(r["period"], r["product"])] * (r["revenue"] / prod_rev.where(prod_rev != 0, 1))
    r["support"] = 0.0
    if support is not None:
        s = support.groupby("period")["amount"].sum()
        cust_rev = r.groupby(["period", "customer"])["revenue"].transform("sum")
        per_rev = r.groupby("period")["revenue"].transform("sum")
        cust_share = cust_rev / per_rev.where(per_rev != 0)
        if tickets is not None:
            # Share of the month's tickets, counting only customers with revenue that month so the
            # whole support cost is allocated. A month with no such tickets falls back to revenue share.
            t = tickets.groupby(["period", "customer"])["tickets"].sum()
            tk = pd.Series([float(t.get((p, cu), 0.0)) for p, cu in zip(r["period"], r["customer"])], index=r.index)
            first_line = ~r.duplicated(["period", "customer"])
            tot = tk.where(first_line, 0.0).groupby(r["period"]).transform("sum")
            cust_share = (tk / tot.where(tot > 0)).fillna(cust_share)
        line_share = r["revenue"] / cust_rev.where(cust_rev != 0, 1)
        r["support"] = r["period"].map(s).fillna(0.0) * cust_share.fillna(0.0) * line_share
    r["contribution"] = r["revenue"] - r["cogs"] - r["support"]
    return r


def window_stats(alloc: pd.DataFrame, sm: pd.DataFrame | None, first_seen: pd.Series, window: list[str],
                 data_start: str) -> pd.DataFrame:
    w = alloc[alloc["period"].isin(window)]
    seg = w.groupby("segment")[["revenue", "cogs", "support", "contribution"]].sum()
    seg["contribution_margin_pct"] = seg["contribution"] / seg["revenue"] * 100
    seg["gross_margin_pct"] = (seg["revenue"] - seg["cogs"]) / seg["revenue"] * 100
    # New customers: first revenue month inside the window (customers present in the first month of the data
    # are treated as existing, because we cannot see when they started).
    segs = alloc.drop_duplicates("customer").set_index("customer")["segment"]
    new = first_seen[(first_seen.isin(window)) & (first_seen != data_start)]
    seg["new_customers"] = new.groupby(segs.reindex(new.index)).size().reindex(seg.index).fillna(0).astype(int)
    if sm is not None:
        spend = sm[sm["period"].isin(window)]
        is_shared = spend["segment"].astype(str).str.strip().str.lower() == "all"
        direct = spend[~is_shared].groupby("segment")["amount"].sum()
        shared = spend[is_shared]["amount"].sum()
        tot_new = seg["new_customers"].sum()
        seg["sm_spend"] = direct.reindex(seg.index).fillna(0.0) + (shared * seg["new_customers"] / tot_new if tot_new else 0.0)
        seg["cac"] = seg["sm_spend"] / seg["new_customers"].where(seg["new_customers"] > 0)
        # Monthly revenue of a typical new customer: average over the months each new customer was live in the window.
        nw = w[w["customer"].isin(new.index)]
        mrr = nw.groupby(["segment", "customer", "period"])["revenue"].sum().groupby(["segment", "customer"]).mean().groupby("segment").mean()
        seg["new_customer_mrr"] = mrr.reindex(seg.index)
        # Payback on contribution margin (after support), which is stricter than gross margin.
        monthly_margin = seg["new_customer_mrr"] * seg["contribution_margin_pct"] / 100
        seg["payback_months"] = seg["cac"] / monthly_margin.where(monthly_margin > 0)
    seg["share_of_contribution_pct"] = seg["contribution"] / seg["contribution"].sum() * 100
    return seg.reset_index()


def build(args) -> Report:
    rev = load_table(args.revenue, ["period", "customer", "segment", "revenue"], ["product"], name="revenue")
    rev["revenue"] = to_number(rev["revenue"], "revenue.revenue")
    if "product" not in rev:
        rev["product"] = "All"
    for c in ("customer", "segment", "product"):
        rev[c] = rev[c].fillna("(blank)").astype(str).str.strip()
    cogs = load_table(args.cogs, ["period", "product", "amount"], name="cogs") if args.cogs else None
    support = load_table(args.support_cost, ["period", "amount"], name="support cost") if args.support_cost else None
    tickets = None
    if args.tickets:
        tickets = load_table(args.tickets, ["period", "customer", "tickets"], name="tickets")
        tickets["tickets"] = to_number(tickets["tickets"], "tickets.tickets")
        tickets["customer"] = tickets["customer"].astype(str).str.strip()
    sm = load_table(args.sm_spend, ["period", "segment", "amount"], name="S&M spend") if args.sm_spend else None

    end = to_period(args.through) if args.through else max(rev["period"])
    n = args.window
    if n < 1:
        raise InputError("--window must be at least 1")
    cur = period_range(add_months(end, -(n - 1)), end)
    prev = period_range(add_months(end, -(2 * n - 1)), add_months(end, -n))
    data_start = min(rev["period"])
    if data_start > cur[0]:
        raise InputError(f"revenue: data starts {data_start}, after the {n}-month window starting {cur[0]}. "
                         "Use a shorter --window")
    if rev[rev["period"].isin(cur)].empty:
        raise InputError(f"revenue: no rows between {cur[0]} and {end}")
    alloc = allocate(rev, cogs, support, tickets)
    leaks = []
    for label, src, col in (("cost of revenue", cogs, "cogs"), ("support cost", support, "support")):
        if src is not None:
            given = float(src[src["period"].isin(cur)]["amount"].sum())
            placed = float(alloc[alloc["period"].isin(cur)][col].sum())
            if abs(given - placed) > max(1.0, abs(given) * 0.0005):
                leaks.append(f"{money(given - placed)} of {label} could not be allocated (no revenue for that "
                             "product or month) and is not in the margins below")
    first_seen = rev.groupby("customer")["period"].min()
    s_cur = window_stats(alloc, sm, first_seen, cur, data_start)
    s_prev = window_stats(alloc, sm, first_seen, prev, data_start) if data_start <= prev[0] else None

    w = alloc[alloc["period"].isin(cur)]
    prod = w.groupby("product")[["revenue", "cogs", "support", "contribution"]].sum()
    prod["margin_pct"] = prod["contribution"] / prod["revenue"] * 100
    prod = prod.reset_index().sort_values("margin_pct")
    below = prod[prod["margin_pct"] < args.target_margin]

    best = s_cur.loc[s_cur["contribution_margin_pct"].idxmax()]
    r = Report(f"Unit economics: {cur[0]} to {end}", AGENT)
    r.tiles({"Segments": str(len(s_cur)), "Best margin": f"{best['segment']} {best['contribution_margin_pct']:.0f}%",
             f"Products below {args.target_margin:g}%": str(len(below)),
             "Customers": str(w["customer"].nunique())})
    months = f"{n} month{'' if n == 1 else 's'}"
    r.h2(f"Segments, last {months}")
    cols = ["segment", "revenue", "contribution", "contribution_margin_pct", "share_of_contribution_pct", "new_customers"]
    fm = {"revenue": lambda v: money(v, short=True), "contribution": lambda v: money(v, short=True),
          "contribution_margin_pct": lambda v: pct(v, 0), "share_of_contribution_pct": lambda v: pct(v, 0)}
    labels = {"segment": "Segment", "revenue": "Revenue", "contribution": "Contribution",
              "contribution_margin_pct": "Contribution margin", "share_of_contribution_pct": "Share of contribution",
              "new_customers": "New customers", "cac": "CAC", "payback_months": "CAC payback (months)",
              "product": "Product", "cogs": "Cost of revenue", "support": "Support", "margin_pct": "Margin",
              "customer": "Customer"}
    mo = lambda v: "n/a" if pd.isna(v) else f"{v:.0f}"  # noqa: E731
    if sm is not None:
        cols += ["cac", "payback_months"]
        fm.update({"cac": lambda v: money(v, short=True), "payback_months": mo})
    r.table(s_cur[cols].sort_values("contribution", ascending=False), fm, labels=labels)
    r.line("")
    r.line("Contribution = revenue - cost of revenue (allocated by product) - support (allocated by "
           + ("ticket volume" if tickets is not None else "revenue share") + ")."
           + (" CAC = sales and marketing spend in the window / new customers in the window. Payback = CAC / "
              "(a new customer's average monthly revenue x contribution margin)." if sm is not None else ""))
    for leak in leaks:
        r.line("")
        r.line(f"Check: {leak}.")
    if s_prev is not None and sm is not None:
        r.h2(f"CAC payback, last {months} vs the {n} before")
        cmp_ = s_cur[["segment", "payback_months", "cac"]].merge(
            s_prev[["segment", "payback_months", "cac"]], on="segment", suffixes=("_now", "_before"))
        cmp_ = cmp_[["segment", "payback_months_before", "payback_months_now", "cac_before", "cac_now"]]
        r.table(cmp_, {"payback_months_now": mo, "payback_months_before": mo,
                       "cac_now": lambda v: money(v, short=True), "cac_before": lambda v: money(v, short=True)},
                labels={"segment": "Segment", "payback_months_before": "Payback before (months)",
                        "payback_months_now": "Payback now (months)", "cac_before": "CAC before", "cac_now": "CAC now"})
        worse = cmp_[(cmp_["payback_months_now"] - cmp_["payback_months_before"]) >= args.payback_alert]
        if not worse.empty:
            r.line("")
            r.line("Payback is getting longer: " + "; ".join(
                f"{x['segment']} {x['payback_months_before']:.0f} to {x['payback_months_now']:.0f} months" for _, x in worse.iterrows()) + ".")
        r.attach("segments_prior_window", s_prev)
    r.h2("Products after support cost")
    r.table(prod, {"revenue": lambda v: money(v, short=True), "cogs": lambda v: money(v, short=True),
                   "support": lambda v: money(v, short=True), "contribution": lambda v: money(v, short=True),
                   "margin_pct": lambda v: pct(v, 0)}, labels=labels)
    if not below.empty:
        r.line("")
        r.line(f"Below the {args.target_margin:g}% target: " + ", ".join(
            f"{x['product']} ({x['margin_pct']:.0f}%)" for _, x in below.iterrows()) + ".")
    cust = w.groupby(["customer", "segment"])[["revenue", "contribution"]].sum().reset_index()
    cust["margin_pct"] = cust["contribution"] / cust["revenue"] * 100
    neg = cust[cust["contribution"] < 0].sort_values("contribution")
    if not neg.empty:
        r.h2("Customers losing money after support")
        r.table(neg.head(10), {"revenue": money, "contribution": money, "margin_pct": lambda v: pct(v, 0)}, labels=labels)
        if len(neg) > 10:
            r.line("")
            r.line(f"Showing the 10 largest losses of {len(neg)}; `customers.csv` has them all.")
    r.attach("segments", s_cur)
    r.attach("products", prod)
    r.attach("customers", cust)
    r.h2("Next step")
    r.line("Draft the pricing and packaging questions this raises (for example: price the low-margin products, a "
           "support tier, or where S&M is buying expensive customers) for the next review. Keep to the numbers above.")
    r.gate("Segment profitability review", "CFO")
    return r


def main(argv: list[str] | None = None) -> str:
    p = base_parser(__doc__.splitlines()[0])
    p.add_argument("--revenue", required=True, help="Revenue by customer (period, customer, segment, revenue[, product]).")
    p.add_argument("--cogs", help="Cost of revenue by product (period, product, amount).")
    p.add_argument("--support-cost", help="Support cost per month (period, amount).")
    p.add_argument("--tickets", help="Support tickets by customer (period, customer, tickets), to allocate support.")
    p.add_argument("--sm-spend", help="Sales and marketing spend by segment (period, segment, amount). Use segment 'all' for shared spend.")
    p.add_argument("--through", help="Last month (YYYY-MM). Default: latest in revenue.")
    p.add_argument("--window", type=int, default=6, help="Months per window (default 6).")
    p.add_argument("--target-margin", type=float, default=20.0, help="Product margin target in percent (default 20).")
    p.add_argument("--payback-alert", type=float, default=3.0, help="Flag a payback that lengthened by this many months (default 3).")
    args = p.parse_args(argv)
    return emit(build(args), args)


if __name__ == "__main__":
    run_cli(main)
