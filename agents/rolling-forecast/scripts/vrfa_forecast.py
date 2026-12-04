# GENERATED COPY of agents/_shared/vrfa_forecast.py. Edit the original, then run tools/sync_shared.py.
"""Driver-based forecast engine shared by the Rolling Forecast and Scenario agents.

The model is deliberately plain so a finance lead can audit every line:

  recurring revenue[t] = recurring[t-1] x (1 + expansion - churn)
                         + price increase (once, in its month)
                         + new MRR from pipeline deals that went live in t
                         + unidentified new MRR per month
  services revenue[t]  = services_revenue_monthly x (1 + services_growth_monthly)^t
  COGS                 = revenue x (1 - gross_margin_pct)
  opex[t]              = opex_monthly x (1 + opex_growth_monthly)^t + new-hire cost[t]
  EBITDA               = revenue - COGS - opex

Pipeline deals add ACV / 12 x win rate (or the deal's own probability) to recurring
revenue from the month they go live: expected close plus ramp_months. New-hire cost
comes from a (period, cost) file; months after the file ends repeat its last month.

Values marked "auto" are calculated from the last three months of actuals, and the
driver log says so. Copy this file with tools/sync_shared.py; do not edit the copies.
"""
from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from vrfa_common import (COGS, OPEX, REVENUE, InputError, add_months, latest_period,
                         months_between, period_range, to_number, to_period)

# name: (default, unit, meaning). "auto" means derived from actuals.
DRIVER_SPECS: dict[str, tuple[object, str, str]] = {
    "horizon_months": (18, "months", "How many months to forecast after the last actual month"),
    "recurring_revenue_accounts": ("auto", "accounts", "Accounts that hold recurring revenue, separated by ';'. Auto: revenue accounts whose name contains subscription, recurring, SaaS, ARR or MRR"),
    "expansion_rate_monthly": (0.01, "rate", "Monthly growth of existing recurring revenue from upsell and seats"),
    "churn_rate_monthly": (0.01, "rate", "Monthly share of recurring revenue lost"),
    "win_rate": (0.25, "rate", "Share of pipeline value expected to close"),
    "use_pipeline_probability": (0, "flag", "1 = weight each deal by its own probability (win_rate where a deal has none)"),
    "ramp_months": (1, "months", "Months from close to first revenue"),
    "new_mrr_monthly": (0.0, "$", "New recurring revenue per month not yet in the pipeline"),
    "price_increase_pct": (0.0, "rate", "One-off price increase on the recurring base"),
    "price_increase_period": ("", "YYYY-MM", "Month the price increase takes effect"),
    "services_revenue_monthly": ("auto", "$", "Monthly non-recurring revenue. Auto: average of the last 3 months"),
    "services_growth_monthly": (0.0, "rate", "Monthly growth of non-recurring revenue"),
    "gross_margin_pct": ("auto", "rate", "Gross margin on total revenue. Auto: the last 3 months combined"),
    "opex_monthly": ("auto", "$", "Operating expenses per month before new hires. Auto: average of the last 3 months"),
    "opex_growth_monthly": (0.0, "rate", "Monthly growth of the opex base"),
}

DRIVER_ORDER = list(DRIVER_SPECS)


def read_drivers(df: pd.DataFrame | None) -> dict[str, object]:
    """Turn a drivers table (driver, value[, source, note]) into a dict. Unknown driver
    names are rejected so a typo cannot silently fall back to a default."""
    if df is None:
        return {}
    out: dict[str, object] = {}
    for _, r in df.iterrows():
        name = str(r["driver"]).strip()
        if name not in DRIVER_SPECS:
            raise InputError(f"drivers: unknown driver {name!r}. Known: {', '.join(DRIVER_ORDER)}")
        v = r["value"]
        out[name] = "" if pd.isna(v) else v
    return out


def _blank(v) -> bool:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return True
    return isinstance(v, str) and v.strip().lower() in ("", "auto")


def _num(v, name: str) -> float:
    try:
        out = float(str(v).replace(",", "").replace("$", "").strip()) if isinstance(v, str) else float(v)
    except (TypeError, ValueError) as e:
        raise InputError(f"drivers: {name} should be a number, got {v!r}") from e
    if pd.isna(out):
        raise InputError(f"drivers: {name} has no value")
    return out


@dataclass
class Resolved:
    values: dict[str, object]
    source: dict[str, str]

    def table(self) -> pd.DataFrame:
        rows = []
        for k in DRIVER_ORDER:
            rows.append({"driver": k, "value": self.values[k], "source": self.source[k],
                         "unit": DRIVER_SPECS[k][1], "meaning": DRIVER_SPECS[k][2]})
        return pd.DataFrame(rows)


def recurring_accounts(actuals: pd.DataFrame, setting) -> set[str]:
    if not _blank(setting):
        return {a.strip().removesuffix(".0") for a in str(setting).split(";") if a.strip()}
    rev = actuals[actuals["category"] == REVENUE]
    names = rev.get("account_name", rev["account"].astype(str)).astype(str).str.lower()
    # Whole words only for the short ones: "arr" must not match "warranty" or "carriage".
    mask = names.str.contains(r"subscription|recurring|\bsaas\b|\barr\b|\bmrr\b", regex=True)
    return set(rev.loc[mask, "account"].astype(str))


def resolve_drivers(actuals: pd.DataFrame, raw: dict[str, object]) -> Resolved:
    actuals = actuals.copy()
    actuals["account"] = actuals["account"].astype(str)
    last = latest_period(actuals)
    last3 = [add_months(last, -i) for i in range(3)]
    recent = actuals[actuals["period"].isin(last3)]
    n = recent["period"].nunique() or 1
    span = f"{min(recent['period'])}..{last}" if n > 1 else last

    values: dict[str, object] = {}
    source: dict[str, str] = {}
    for k, (default, unit, _) in DRIVER_SPECS.items():
        given = raw.get(k, None)
        if not _blank(given):
            values[k], source[k] = given, "input"
        elif default == "auto":
            values[k], source[k] = "auto", "auto"
        else:
            values[k], source[k] = default, "default"

    rec = recurring_accounts(actuals, values["recurring_revenue_accounts"])
    if values["recurring_revenue_accounts"] == "auto":
        values["recurring_revenue_accounts"] = ";".join(sorted(rec))
        source["recurring_revenue_accounts"] = "auto: account names"
    rev = recent[recent["category"] == REVENUE]
    services = rev[~rev["account"].isin(rec)]["amount"].sum() / n
    total_rev = rev["amount"].sum()
    cogs = recent[recent["category"] == COGS]["amount"].sum()
    opex = recent[recent["category"] == OPEX]["amount"].sum() / n
    if values["services_revenue_monthly"] == "auto":
        values["services_revenue_monthly"] = round(services, 2)
        source["services_revenue_monthly"] = f"auto: avg {span}"
    if values["gross_margin_pct"] == "auto":
        values["gross_margin_pct"] = round((total_rev - cogs) / total_rev, 4) if total_rev else 0.0
        source["gross_margin_pct"] = f"auto: {span}"
    if values["opex_monthly"] == "auto":
        values["opex_monthly"] = round(opex, 2)
        source["opex_monthly"] = f"auto: avg {span}"

    return Resolved(coerce(values), source)


def coerce(values: dict[str, object]) -> dict[str, object]:
    """Give each resolved driver its proper type (numbers read from CSV arrive as text)."""
    values = dict(values)
    for k, (_, unit, _) in DRIVER_SPECS.items():
        if unit in ("rate", "$", "months", "flag"):
            values[k] = _num(values[k], k)
    values["horizon_months"] = int(values["horizon_months"])
    values["ramp_months"] = int(values["ramp_months"])
    if values["horizon_months"] < 1:
        raise InputError("drivers: horizon_months must be at least 1")
    if values["ramp_months"] < 0:
        raise InputError("drivers: ramp_months cannot be negative")
    if values["gross_margin_pct"] > 1:
        raise InputError("drivers: gross_margin_pct is a decimal, e.g. 0.75 for 75%")
    values["recurring_revenue_accounts"] = str(values["recurring_revenue_accounts"]).removesuffix(".0")
    p = values.get("price_increase_period")
    values["price_increase_period"] = to_period(p) if p not in (None, "") and not (isinstance(p, float) and pd.isna(p)) else ""
    return values


def fmt_value(v) -> str:
    if isinstance(v, float):
        return f"{v:,.2f}" if abs(v) >= 100 else f"{v:g}"
    return str(v)


def prepare_pipeline(pipeline: pd.DataFrame | None) -> pd.DataFrame:
    cols = ["deal", "acv", "expected_close", "probability"]
    if pipeline is None or pipeline.empty:
        return pd.DataFrame(columns=cols)
    p = pipeline.copy()
    for c in ("acv", "expected_close"):
        if c not in p.columns:
            raise InputError(f"pipeline: needs an {c} column")
    p["acv"] = to_number(p["acv"], "pipeline.acv")
    try:
        p["expected_close"] = p["expected_close"].map(to_period)
    except InputError as e:
        raise InputError(f"pipeline.expected_close: {e}") from e
    if "probability" in p.columns:
        prob = p["probability"]
        if not pd.api.types.is_numeric_dtype(prob):
            prob = prob.map(lambda x: x.replace("%", "") if isinstance(x, str) else x)
        prob = to_number(prob, "pipeline.probability", blank=None)
        p["probability"] = prob.where(~(prob > 1), prob / 100)
    else:
        p["probability"] = float("nan")
    if "deal" not in p.columns:
        p["deal"] = [f"deal-{i + 1}" for i in range(len(p))]
    p["deal"] = p["deal"].astype(str)
    return p


def stale_deals(pipeline: pd.DataFrame | None, last_actual: str, ramp_months: int) -> pd.DataFrame:
    """Deals that would have gone live on or before the last actual month. The forecast
    leaves them out: they are either already in the actuals or their close date is out of date."""
    p = prepare_pipeline(pipeline)
    if p.empty:
        return p
    return p[p["expected_close"].map(lambda c: add_months(c, ramp_months)) <= last_actual]


def hire_cost_by_period(new_hire_cost: pd.DataFrame | None, periods: list[str]) -> tuple[dict[str, float], list[str]]:
    """New-hire cost for each forecast month. People stay on the payroll, so months after
    the file ends repeat its last month. Returns (cost by period, the months that were filled)."""
    if new_hire_cost is None or new_hire_cost.empty:
        return {}, []
    h = new_hire_cost.copy()
    h["cost"] = to_number(h["cost"], "new_hire_cost.cost")
    by = h.groupby("period")["cost"].sum()
    end = max(by.index)
    filled = [p for p in periods if p > end]
    out = {p: float(by.get(p, 0.0)) for p in periods}
    for p in filled:
        out[p] = float(by[end])
    return out, filled


def run_forecast(actuals: pd.DataFrame, drivers: Resolved, pipeline: pd.DataFrame | None = None,
                 new_hire_cost: pd.DataFrame | None = None) -> pd.DataFrame:
    """Return one row per forecast month."""
    v = drivers.values
    actuals = actuals.copy()
    actuals["account"] = actuals["account"].astype(str)
    last = latest_period(actuals)
    rec_accts = {a for a in str(v["recurring_revenue_accounts"]).split(";") if a}
    base = actuals[(actuals["period"] == last) & (actuals["category"] == REVENUE)
                   & (actuals["account"].isin(rec_accts))]["amount"].sum()
    pipe = prepare_pipeline(pipeline)

    rows = []
    mrr = float(base)
    periods = [add_months(last, i) for i in range(1, v["horizon_months"] + 1)]
    hires, _ = hire_cost_by_period(new_hire_cost, periods)
    for t, per in enumerate(periods, start=1):
        mrr = mrr * (1 + v["expansion_rate_monthly"] - v["churn_rate_monthly"])
        price = 0.0
        if v["price_increase_period"] and per == v["price_increase_period"]:
            price = mrr * v["price_increase_pct"]
            mrr += price
        live = pipe[pipe["expected_close"].map(lambda c: add_months(c, v["ramp_months"])) == per]
        if v["use_pipeline_probability"]:
            weight = live["probability"].fillna(v["win_rate"])
        else:
            weight = v["win_rate"]
        new_pipe = float((live["acv"] / 12 * weight).sum()) if not live.empty else 0.0
        mrr += new_pipe + v["new_mrr_monthly"]
        services = v["services_revenue_monthly"] * (1 + v["services_growth_monthly"]) ** t
        revenue = mrr + services
        cogs = revenue * (1 - v["gross_margin_pct"])
        opex = v["opex_monthly"] * (1 + v["opex_growth_monthly"]) ** t
        hire = hires.get(per, 0.0)
        opex += hire
        rows.append({
            "period": per, "recurring_revenue": mrr, "new_from_pipeline": new_pipe,
            "price_increase": price, "services_revenue": services, "revenue": revenue,
            "cogs": cogs, "gross_profit": revenue - cogs, "opex": opex, "new_hire_cost": hire,
            "ebitda": revenue - cogs - opex,
        })
    return pd.DataFrame(rows)


def bridge(actuals: pd.DataFrame, prior_drivers: Resolved, prior_pipeline: pd.DataFrame | None,
           prior_forecast: pd.DataFrame, new_drivers: Resolved, new_pipeline: pd.DataFrame | None,
           new_forecast: pd.DataFrame, new_hire_cost: pd.DataFrame | None = None) -> pd.DataFrame:
    """Walk EBITDA from the prior version to the new one, one change at a time, over
    the months both versions cover. The steps add up exactly to the difference.

    Order: new actuals (the recurring revenue base), each driver that changed, new-hire
    cost, then the pipeline. The prior version's new-hire cost is read back from its
    forecast.csv, so a change in the hiring plan gets its own step."""
    window = sorted(set(prior_forecast["period"]) & set(new_forecast["period"]))
    if not window:
        raise InputError("prior version shares no months with the new forecast")

    def total(fc: pd.DataFrame) -> float:
        return float(fc[fc["period"].isin(window)]["ebitda"].sum())

    steps = [{"step": "Prior version", "ebitda": total(prior_forecast), "change": 0.0}]
    cur = Resolved(dict(prior_drivers.values), dict(prior_drivers.source))
    cur.values["horizon_months"] = new_drivers.values["horizon_months"]
    prior_hires = None
    if "new_hire_cost" in prior_forecast.columns:
        prior_hires = prior_forecast[["period", "new_hire_cost"]].rename(columns={"new_hire_cost": "cost"})
        # Months after the prior version ended are outside the bridge window; keep them at zero
        # rather than repeating the last month.
        tail = pd.DataFrame({"period": [add_months(max(prior_hires["period"]), 1)], "cost": [0.0]})
        prior_hires = pd.concat([prior_hires, tail], ignore_index=True)
    prev = total(prior_forecast)
    val = total(run_forecast(actuals, cur, prior_pipeline, prior_hires))
    steps.append({"step": "New actuals: recurring revenue run-rate", "ebitda": val, "change": val - prev})
    prev = val
    for k in DRIVER_ORDER:
        if k == "horizon_months":
            continue
        if cur.values[k] != new_drivers.values[k]:
            cur.values[k] = new_drivers.values[k]
            val = total(run_forecast(actuals, cur, prior_pipeline, prior_hires))
            label = "Recalculated from actuals" if str(new_drivers.source[k]).startswith("auto") else "Driver"
            steps.append({"step": f"{label}: {k}", "ebitda": val, "change": val - prev})
            prev = val
    val = total(run_forecast(actuals, cur, prior_pipeline, new_hire_cost))
    if abs(val - prev) > 0.005:
        steps.append({"step": "New-hire cost", "ebitda": val, "change": val - prev})
        prev = val
    val = total(new_forecast)
    if abs(val - prev) > 0.005:
        steps.append({"step": "Pipeline changes", "ebitda": val, "change": val - prev})
    steps.append({"step": "New version", "ebitda": val, "change": val - steps[0]["ebitda"]})
    out = pd.DataFrame(steps)
    out.attrs["window"] = (window[0], window[-1])
    return out


def pipeline_changes(prior: pd.DataFrame | None, new: pd.DataFrame | None) -> pd.DataFrame:
    a, b = prepare_pipeline(prior), prepare_pipeline(new)
    m = a.merge(b, on="deal", how="outer", suffixes=("_prior", "_new"), indicator=True)
    rows = []
    for _, r in m.iterrows():
        if r["_merge"] == "left_only":
            rows.append({"deal": r["deal"], "change": "removed", "detail": f"was {r['expected_close_prior']}"})
        elif r["_merge"] == "right_only":
            rows.append({"deal": r["deal"], "change": "added", "detail": f"closes {r['expected_close_new']}"})
        else:
            if r["expected_close_prior"] != r["expected_close_new"]:
                d = months_between(r["expected_close_prior"], r["expected_close_new"])
                word = "pulled forward" if d < 0 else "pushed out"
                rows.append({"deal": r["deal"], "change": word,
                             "detail": f"{r['expected_close_prior']} -> {r['expected_close_new']}"})
            if abs(r["acv_prior"] - r["acv_new"]) > 0.5:
                rows.append({"deal": r["deal"], "change": "value changed",
                             "detail": f"{r['acv_prior']:,.0f} -> {r['acv_new']:,.0f}"})
    return pd.DataFrame(rows, columns=["deal", "change", "detail"])


def actual_pnl_by_period(actuals: pd.DataFrame) -> pd.DataFrame:
    piv = actuals.pivot_table(index="period", columns="category", values="amount", aggfunc="sum").fillna(0.0)
    for c in (REVENUE, COGS, OPEX):
        if c not in piv.columns:
            piv[c] = 0.0
    piv["ebitda"] = piv[REVENUE] - piv[COGS] - piv[OPEX]
    return piv.reset_index()[["period", REVENUE, COGS, OPEX, "ebitda"]]


__all__ = ["coerce", "fmt_value", "DRIVER_SPECS", "DRIVER_ORDER", "Resolved", "read_drivers", "resolve_drivers",
           "run_forecast", "bridge", "pipeline_changes", "prepare_pipeline", "actual_pnl_by_period",
           "period_range", "stale_deals", "hire_cost_by_period"]
