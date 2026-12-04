#!/usr/bin/env python3
"""Scenario Agent: what happens to cash and covenants if the big assumptions go the wrong way?

Runs a base case and any number of named scenarios on the same driver model as the
Rolling Forecast Agent, then rolls each one into cash, net leverage and covenant
headroom month by month.

    python scenario.py --actuals gl_balances.csv --drivers drivers.csv \
        --pipeline pipeline.csv --scenarios scenarios.csv --terms financing_terms.csv
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from vrfa_common import (InputError, Report, add_months, base_parser, emit, load_table,  # noqa: E402
                         money, run_cli, to_number)
from vrfa_forecast import (DRIVER_SPECS, actual_pnl_by_period, fmt_value, prepare_pipeline,  # noqa: E402
                           read_drivers, resolve_drivers, run_forecast)

AGENT = "Scenario Agent"
SPECIAL = {
    "slip_largest_deals": "Number of largest pipeline deals (by ACV) to push out",
    "slip_months": "Months to push those deals out (default 3)",
    "drop_deals": "Deal ids to remove, separated by ';'",
    "revenue_haircut_pct": "Cut every forecast month's revenue by this share (e.g. 0.1)",
    "opex_change_pct": "Change every forecast month's opex by this share (e.g. -0.05)",
}
TERMS = {
    "opening_cash": (None, "Cash at the end of the last actual month"),
    "debt_balance": (0.0, "Debt outstanding at the end of the last actual month"),
    "debt_service_monthly": (0.0, "Principal and interest paid each month"),
    "debt_amortization_monthly": (0.0, "Principal part of debt service (reduces debt)"),
    "capex_monthly": (0.0, "Capital spend per month"),
    "working_capital_pct_of_revenue_change": (0.0, "Cash tied up per $1 of monthly revenue growth"),
    "max_net_leverage": (None, "Covenant: net debt / LTM EBITDA must stay at or below this"),
    "min_cash": (0.0, "Cash floor set by the board or lender"),
}


def read_terms(path: str) -> dict[str, float]:
    t = load_table(path, ["term", "value"], ["note"], name="terms")
    t["value"] = to_number(t["value"], "terms.value", blank=None)
    given = {str(r["term"]).strip(): r["value"] for _, r in t.iterrows() if pd.notna(r["value"])}
    unknown = [k for k in t["term"].astype(str).str.strip() if k not in TERMS]
    if unknown:
        raise InputError(f"terms: unknown term(s) {', '.join(unknown)}. Known: {', '.join(TERMS)}")
    if "opening_cash" not in given:
        raise InputError("terms: opening_cash is required")
    # A blank value means the default; max_net_leverage has none, so it stays None (no covenant).
    return {k: float(given[k]) if k in given else default for k, (default, _) in TERMS.items()}


def apply_scenario(base_raw: dict, pipeline: pd.DataFrame | None, overrides: dict) -> tuple[dict, pd.DataFrame | None, dict]:
    raw = dict(base_raw)
    extra = {}
    for k, v in overrides.items():
        if k == "horizon_months":
            raise InputError("scenarios: horizon_months must be the same in every case; set it in the drivers file")
        if k in DRIVER_SPECS:
            raw[k] = v
        elif k in SPECIAL:
            extra[k] = v
        else:
            raise InputError(f"scenarios: unknown driver {k!r}. Use a forecast driver or one of {', '.join(SPECIAL)}")
    pipe = prepare_pipeline(pipeline) if pipeline is not None else None
    if pipe is not None and not pipe.empty:
        if "drop_deals" in extra:
            drop = {d.strip().removesuffix(".0") for d in str(extra["drop_deals"]).split(";")}
            missing = drop - set(pipe["deal"].astype(str))
            if missing:
                raise InputError(f"scenarios: drop_deals names deal(s) not in the pipeline: {', '.join(sorted(missing))}")
            pipe = pipe[~pipe["deal"].astype(str).isin(drop)]
        n = int(float(extra.get("slip_largest_deals", 0) or 0))
        if n:
            months = int(float(extra.get("slip_months", 3)))
            idx = pipe.sort_values("acv", ascending=False).head(n).index
            pipe = pipe.copy()
            pipe.loc[idx, "expected_close"] = pipe.loc[idx, "expected_close"].map(lambda c: add_months(c, months))
            extra["_slipped"] = ", ".join(pipe.loc[idx, "deal"].astype(str))
    return raw, pipe, extra


def cash_roll(actuals: pd.DataFrame, fc: pd.DataFrame, terms: dict) -> pd.DataFrame:
    """Roll cash, debt and net leverage forward one forecast month at a time.

    net_leverage is net debt / last-twelve-months EBITDA. It is 0 when cash exceeds debt,
    infinite when there is net debt but LTM EBITDA is zero or negative, and blank until
    actuals plus forecast cover twelve months (the covenant is not tested in those months).
    headroom_x is the covenant divided by leverage; blank in a net cash month.
    """
    hist = actual_pnl_by_period(actuals)
    ebitda_hist = list(hist["ebitda"].tail(11))
    last_rev = float(hist["revenue"].iloc[-1])
    cash, debt = terms["opening_cash"], terms["debt_balance"]
    limit = terms["max_net_leverage"]
    nan = float("nan")
    rows = []
    for _, m in fc.iterrows():
        wc = terms["working_capital_pct_of_revenue_change"] * (m["revenue"] - last_rev)
        cash = cash + m["ebitda"] - terms["capex_monthly"] - terms["debt_service_monthly"] - wc
        debt = max(0.0, debt - terms["debt_amortization_monthly"])
        last_rev = m["revenue"]
        ebitda_hist.append(m["ebitda"])
        ltm = sum(ebitda_hist[-12:]) if len(ebitda_hist) >= 12 else nan
        net_debt = debt - cash
        if net_debt <= 0:
            lev, headroom = 0.0, nan
        elif pd.isna(ltm):
            lev, headroom = nan, nan
        elif ltm > 0:
            lev = net_debt / ltm
            headroom = limit / lev if limit else nan
        else:
            lev, headroom = float("inf"), (0.0 if limit else nan)
        rows.append({"period": m["period"], "revenue": m["revenue"], "ebitda": m["ebitda"], "ltm_ebitda": ltm,
                     "working_capital": -wc, "cash": cash, "debt": debt, "net_leverage": lev, "headroom_x": headroom,
                     "covenant_breach": bool(limit) and pd.notna(lev) and lev > limit,
                     "below_cash_floor": cash < terms["min_cash"]})
    return pd.DataFrame(rows)


def summarise(name: str, roll: pd.DataFrame, terms: dict) -> dict:
    y1 = roll.head(12)
    lo_cash = roll.loc[roll["cash"].idxmin()]
    tested = roll[roll["net_leverage"].notna()]
    peak = tested.loc[tested["net_leverage"].idxmax()] if not tested.empty else None
    if peak is None:
        peak_text = "not tested"
    elif peak["net_leverage"] == 0:
        peak_text = "net cash"
    elif peak["net_leverage"] == float("inf"):
        peak_text = f"no EBITDA ({peak['period']})"
    else:
        peak_text = f"{peak['net_leverage']:.1f}x ({peak['period']})"
    finite = roll[roll["headroom_x"].notna()]
    lo_head = finite.loc[finite["headroom_x"].idxmin()] if not finite.empty else None
    if lo_head is not None:
        head_text = f"{lo_head['headroom_x']:.1f}x ({lo_head['period']})"
    elif not terms["max_net_leverage"]:
        head_text = "no covenant"
    else:
        head_text = "net cash" if peak is not None else "not tested"
    breach = roll[roll["covenant_breach"]]
    floor = roll[roll["below_cash_floor"]]
    return {
        "Scenario": name,
        "12m revenue": y1["revenue"].sum(),
        "12m EBITDA": y1["ebitda"].sum(),
        "Lowest cash": lo_cash["cash"],
        "Lowest cash month": lo_cash["period"],
        "Peak net leverage": peak_text,
        "Lowest headroom": head_text,
        "Covenant breach": breach["period"].iloc[0] if not breach.empty else "No",
        "Cash floor breached": floor["period"].iloc[0] if not floor.empty else "No",
    }


def build(args) -> Report:
    actuals = load_table(args.actuals, ["period", "account", "category", "amount"], ["account_name"], name="actuals")
    base_raw = read_drivers(load_table(args.drivers, ["driver", "value"], ["note"], name="drivers")) if args.drivers else {}
    pipeline = load_table(args.pipeline, ["acv", "expected_close"], ["deal", "probability"], name="pipeline") if args.pipeline else None
    terms = read_terms(args.terms)
    hires = None
    if args.new_hire_cost:
        hires = load_table(args.new_hire_cost, ["period", "cost"], name="new_hire_cost")

    scen: dict[str, dict] = {"Base": {}}
    notes: dict[str, list[str]] = {"Base": ["Drivers as in the drivers file"]}
    if args.scenarios:
        s = load_table(args.scenarios, ["scenario", "driver", "value"], ["note"], name="scenarios")
        for _, r in s.iterrows():
            nm = str(r["scenario"]).strip()
            if pd.isna(r["value"]) or str(r["value"]).strip() == "":
                raise InputError(f"scenarios: {nm} / {r['driver']} has no value")
            scen.setdefault(nm, {})[str(r["driver"]).strip()] = r["value"]
            note = f" ({r['note']})" if "note" in r and isinstance(r["note"], str) and r["note"] else ""
            notes.setdefault(nm, []).append(f"{str(r['driver']).strip()} = {fmt_value(r['value'])}{note}")

    summaries, rolls = [], {}
    for name, ov in scen.items():
        raw, pipe, extra = apply_scenario(base_raw, pipeline, ov)
        drv = resolve_drivers(actuals, raw)
        fc = run_forecast(actuals, drv, pipe, hires)
        if "revenue_haircut_pct" in extra:
            cut = float(extra["revenue_haircut_pct"])
            for c in ("revenue", "recurring_revenue", "services_revenue", "cogs", "gross_profit"):
                fc[c] = fc[c] * (1 - cut)
        if "opex_change_pct" in extra:
            fc["opex"] = fc["opex"] * (1 + float(extra["opex_change_pct"]))
        fc["ebitda"] = fc["gross_profit"] - fc["opex"]
        if "_slipped" in extra:
            notes[name].append(f"deals pushed out: {extra['_slipped']}")
        roll = cash_roll(actuals, fc, terms)
        rolls[name] = roll
        summaries.append(summarise(name, roll, terms))

    summ = pd.DataFrame(summaries)
    months = min(12, len(rolls["Base"]))
    worst = summ.loc[summ["Lowest cash"].idxmin()]
    r = Report(f"Scenarios: {len(scen)} cases from {add_months(max(actuals['period']), 1)}", AGENT)
    lows = [x for x in summ["Lowest headroom"] if x[:1].isdigit()]
    low_all = min(lows, key=lambda x: float(x.split("x")[0])) if lows else summ["Lowest headroom"].iloc[0]
    r.tiles({"Scenarios": str(len(scen)),
             "Lowest headroom": low_all,
             "Cash floor breached": "No" if (summ["Cash floor breached"] == "No").all() else "Yes",
             "Covenant breached": "No" if (summ["Covenant breach"] == "No").all() else "Yes"})
    r.h2("Side by side")
    r.table(summ, {"12m revenue": lambda v: money(v, short=True), "12m EBITDA": lambda v: money(v, short=True),
                   "Lowest cash": lambda v: money(v, short=True)},
            labels={"12m revenue": f"{months}m revenue", "12m EBITDA": f"{months}m EBITDA"})
    r.line("")
    r.line(f"Covenant: net debt / last-twelve-months EBITDA at or below {terms['max_net_leverage']:g}x. Headroom is "
           "the covenant divided by net leverage, so 1.0x is at the limit and below 1.0x is a breach. "
           f"Cash floor: {money(terms['min_cash'], short=True)}."
           if terms["max_net_leverage"] else f"Cash floor: {money(terms['min_cash'], short=True)}. No leverage covenant given.")
    if any(roll["net_leverage"].isna().any() for roll in rolls.values()):
        r.line("")
        r.line("Leverage is not tested in the first forecast months: actuals plus forecast do not yet cover twelve "
               "months of EBITDA. Add more history to the actuals file to test them.")
    r.line("")
    r.line(f"Tightest case on cash: **{worst['Scenario']}**, lowest at {money(worst['Lowest cash'], short=True)} in "
           f"{worst['Lowest cash month']}.")
    r.h2("What each scenario changes")
    for name, n in notes.items():
        r.line(f"**{name}:** " + "; ".join(n))
        r.line("")
    r.h2("Month-end cash")
    cash = pd.DataFrame({"Month": rolls["Base"]["period"]})
    for name, roll in rolls.items():
        cash[name] = roll["cash"].values
    r.table(cash, {c: (lambda v: money(v, short=True)) for c in cash.columns if c != "Month"})
    for name, roll in rolls.items():
        r.attach("scenario_" + (re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "unnamed"), roll)
    r.attach("summary", summ)
    r.h2("Next step")
    r.line("For each downside, say which lever leadership would pull and when (the month before the floor or covenant "
           "gets tight), and what it would take to make the upside real. Keep the model's numbers as they are.")
    r.gate("Scenario pack ready for leadership", "CFO")
    return r


def main(argv: list[str] | None = None) -> str:
    p = base_parser(__doc__.splitlines()[0])
    p.add_argument("--actuals", required=True, help="Monthly P&L balances (period, account, category, amount).")
    p.add_argument("--drivers", help="Base-case drivers (driver, value).")
    p.add_argument("--pipeline", help="Open deals (deal, acv, expected_close[, probability]).")
    p.add_argument("--scenarios", help="Scenario overrides (scenario, driver, value[, note]).")
    p.add_argument("--terms", required=True, help="Cash and debt terms (term, value).")
    p.add_argument("--new-hire-cost", help="Monthly cost of planned hires (period, cost).")
    args = p.parse_args(argv)
    return emit(build(args), args)


if __name__ == "__main__":
    run_cli(main)
