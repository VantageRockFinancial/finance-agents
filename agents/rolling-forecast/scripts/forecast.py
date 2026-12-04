#!/usr/bin/env python3
"""Rolling Forecast Agent: is the forecast built on this week's numbers, and what moved?

Refreshes a driver-based forecast from the latest actuals and pipeline, logs every
driver with where its value came from, and (given the prior version's output folder)
bridges EBITDA from the old version to the new one, one change at a time.

    python forecast.py --actuals gl_balances.csv --drivers drivers.csv \
        --pipeline pipeline.csv --prior out/forecast-sep --out out/forecast-oct
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402

from vrfa_common import (InputError, Report, base_parser, emit, load_table, money,  # noqa: E402
                         run_cli, to_period)
from vrfa_forecast import (DRIVER_ORDER, Resolved, actual_pnl_by_period, bridge, coerce,  # noqa: E402
                           fmt_value, hire_cost_by_period, pipeline_changes, prepare_pipeline,
                           read_drivers, resolve_drivers, run_forecast, stale_deals)

AGENT = "Rolling Forecast Agent"


def load_actuals(path: str, through: str | None) -> pd.DataFrame:
    a = load_table(path, ["period", "account", "category", "amount"], ["account_name", "department"], name="actuals")
    if through:
        a = a[a["period"] <= to_period(through)]
        if a.empty:
            raise InputError(f"actuals: nothing on or before {through}")
    return a


def load_pipeline(path: str | None) -> pd.DataFrame | None:
    if not path:
        return None
    return load_table(path, ["acv", "expected_close"], ["deal", "customer", "probability", "stage"], name="pipeline")


def load_prior(folder: str) -> tuple[Resolved, pd.DataFrame | None, pd.DataFrame]:
    f = Path(folder)
    d = load_table(f / "drivers_used.csv", ["driver", "value", "source"], name="prior drivers_used")
    values = {r["driver"]: r["value"] for _, r in d.iterrows()}
    source = {r["driver"]: str(r["source"]) for _, r in d.iterrows()}
    missing = [k for k in DRIVER_ORDER if k not in values]
    if missing:
        raise InputError(f"prior drivers_used.csv lacks {', '.join(missing)}")
    for k, v in values.items():
        if pd.isna(v):
            values[k] = ""
    pipe_path = f / "pipeline_used.csv"
    pipe = load_table(pipe_path, ["acv", "expected_close"], ["deal"], name="prior pipeline") if pipe_path.exists() else None
    fc = load_table(f / "forecast.csv", ["period", "ebitda"], name="prior forecast")
    return Resolved(coerce(values), source), pipe, fc


def build(args) -> Report:
    actuals = load_actuals(args.actuals, args.actuals_through)
    raw = read_drivers(load_table(args.drivers, ["driver", "value"], ["note"], name="drivers")) if args.drivers else {}
    drivers = resolve_drivers(actuals, raw)
    pipeline = load_pipeline(args.pipeline)
    hires = None
    if args.new_hire_cost:
        hires = load_table(args.new_hire_cost, ["period", "cost"], name="new_hire_cost")
    fc = run_forecast(actuals, drivers, pipeline, hires)
    last = max(actuals["period"])

    r = Report(f"Rolling forecast: actuals through {last}, {len(fc)} months", AGENT)
    fy = fc.head(12)
    span = "Next 12 months" if len(fc) >= 12 else f"Next {len(fc)} months"
    tiles = {f"{span} revenue": money(fy["revenue"].sum(), short=True),
             f"{span} EBITDA": money(fy["ebitda"].sum(), short=True),
             "Drivers logged": f"{len(DRIVER_ORDER)} / {len(DRIVER_ORDER)}"}

    br = None
    if args.prior:
        p_drv, p_pipe, p_fc = load_prior(args.prior)
        br = bridge(actuals, p_drv, p_pipe, p_fc, drivers, pipeline, fc, hires)
        tiles["EBITDA vs. last version"] = money(br.iloc[-1]["change"], short=True, signed=True)
        changed = [k for k in DRIVER_ORDER if p_drv.values.get(k) != drivers.values[k]
                   and not str(drivers.source[k]).startswith("auto")]
        tiles["Input drivers changed"] = str(len(changed))
    r.tiles(tiles)

    if br is not None:
        w0, w1 = br.attrs["window"]
        r.h2(f"What moved since the last version (EBITDA, {w0} to {w1})")
        first = br.index[0]
        shown = br.assign(change=[float("nan") if i == first else c for i, c in zip(br.index, br["change"])])
        r.table(shown, {"ebitda": money, "change": lambda v: "" if pd.isna(v) else money(v, signed=True)},
                labels={"step": "Step", "ebitda": "EBITDA", "change": "Change"})
        r.line("")
        r.line("Each step changes one thing and reruns the model, so the steps add up to the total change. "
               "Steps named after a driver use the driver names in the driver log below.")
        pc = pipeline_changes(p_pipe, pipeline)
        if not pc.empty:
            r.line("")
            r.line("Pipeline changes behind the pipeline step:")
            r.table(pc, labels={"deal": "Deal", "change": "Change", "detail": "Detail"})
        r.attach("bridge", br)

    r.h2("Forecast by month")
    show = fc[["period", "revenue", "new_from_pipeline", "gross_profit", "opex", "ebitda"]]
    r.table(show, {c: money for c in ["revenue", "new_from_pipeline", "gross_profit", "opex", "ebitda"]},
            labels={"period": "Month", "revenue": "Revenue", "new_from_pipeline": "New MRR from pipeline",
                    "gross_profit": "Gross profit", "opex": "Opex", "ebitda": "EBITDA"})

    notes = []
    stale = stale_deals(pipeline, last, drivers.values["ramp_months"])
    if not stale.empty:
        notes.append(f"{len(stale)} pipeline deal(s) would have gone live on or before {last} and are left out "
                     f"({', '.join(stale['deal'].astype(str).head(8))}{', ...' if len(stale) > 8 else ''}). "
                     "If they closed, they are already in the actuals; if not, update their close dates.")
    if not drivers.values["recurring_revenue_accounts"]:
        notes.append("No recurring revenue account was found, so all revenue is forecast as non-recurring. "
                     "Set `recurring_revenue_accounts` in the drivers file.")
    _, filled = hire_cost_by_period(hires, list(fc["period"]))
    if filled:
        notes.append(f"The new-hire cost file ends before {filled[0]}; its last month is repeated from {filled[0]} "
                     f"to {filled[-1]}.")
    if hires is not None:
        notes.append(f"Opex includes {money(fc['new_hire_cost'].sum())} of new-hire cost over the forecast, on top "
                     "of the opex run-rate.")
    if notes:
        r.line("")
        r.bullets(notes)

    hist = actual_pnl_by_period(actuals).tail(3)
    r.h2("Last three actual months, for reference" if len(hist) >= 3 else "Actual months, for reference")
    r.table(hist, {c: money for c in ["revenue", "cogs", "opex", "ebitda"]},
            labels={"period": "Month", "revenue": "Revenue", "cogs": "Cost of revenue", "opex": "Opex", "ebitda": "EBITDA"})

    r.h2("Driver log")
    r.line("Every driver used, its value, and where the value came from (input file, default, or calculated from actuals).")
    dt = drivers.table()
    r.table(dt[["driver", "value", "source"]], {"value": fmt_value},
            labels={"driver": "Driver", "value": "Value", "source": "Source"})
    r.line("")
    r.line("Rates are decimals per month (0.012 = 1.2%). `drivers_used.csv` has the meaning of each driver.")
    autos = [k for k, src in drivers.source.items() if str(src).startswith("auto") and k != "recurring_revenue_accounts"]
    if autos:
        r.line("")
        r.line(f"Drivers calculated from recent actuals ({', '.join(autos)}) carry any one-off in those months "
               "into every forecast month. If the Flux Analysis or Expense agent found a one-off, set the driver "
               "in your drivers file instead.")
    if any(s == "default" for s in drivers.source.values()):
        r.line("")
        r.line("Drivers marked `default` were not in your drivers file. Check they fit the business before publishing.")

    r.attach("forecast", fc)
    r.attach("drivers_used", dt)
    if pipeline is not None:
        r.attach("pipeline_used", prepare_pipeline(pipeline))
    r.h2("Next step")
    r.line("Explain the bridge in plain words (which driver changes matter and why they changed), and confirm the "
           "defaults. Keep this output folder: pass it as `--prior` next time to get the version-to-version bridge.")
    r.gate("New forecast version ready to publish", "FP&A lead")
    return r


def main(argv: list[str] | None = None) -> str:
    p = base_parser(__doc__.splitlines()[0])
    p.add_argument("--actuals", required=True, help="Monthly P&L balances (period, account, category, amount).")
    p.add_argument("--drivers", help="Drivers file (driver, value). Missing drivers use defaults or are derived from actuals.")
    p.add_argument("--pipeline", help="Open deals (deal, acv, expected_close[, probability]).")
    p.add_argument("--new-hire-cost", help="Monthly cost of planned hires (period, cost), e.g. from the Headcount Planning Agent.")
    p.add_argument("--prior", help="Output folder of the previous forecast run, to bridge old to new.")
    p.add_argument("--actuals-through", help="Ignore actuals after this month (YYYY-MM), e.g. to rebuild a past version.")
    args = p.parse_args(argv)
    return emit(build(args), args)


if __name__ == "__main__":
    run_cli(main)
