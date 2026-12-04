import subprocess
import sys

import pandas as pd
import pytest

from conftest import ROOT, load_agent, s


def run(agent, script, args, tmp_path):
    mod = load_agent(agent, script)
    out = tmp_path / agent
    md = mod.main(args + ["--out", str(out), "--quiet"])
    assert "## Review gate" in md
    assert (out / "report.md").read_text(encoding="utf-8") == md
    return md, out


def test_shared_copies_in_sync():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "sync_shared.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout


def test_flux_finds_planted_moves(tmp_path):
    md, out = run("flux-analysis", "flux.py", ["--balances", s("gl_balances.csv"), "--budget", s("budget.csv"),
                                                "--detail", s("gl_detail.csv"), "--notes", s("notes.csv")], tmp_path)
    flagged = pd.read_csv(out / "flagged_lines.csv", dtype={"account": str})
    assert {"4100", "5100", "6200"} <= set(flagged["account"])
    contractors = flagged[flagged["account"] == "6200"].iloc[0]
    assert "Brightpath Consulting (new)" in contractors["drivers"]
    assert "Reviewer corrections to apply:** 4" in md
    assert "(-3.7 pts)" in md


def test_flux_thresholds_need_both(tmp_path):
    _, out = run("flux-analysis", "flux.py", ["--balances", s("gl_balances.csv"), "--abs", "1000000"], tmp_path)
    assert pd.read_csv(out / "all_lines.csv")["flagged"].sum() == 0


def test_forecast_bridge_adds_up(tmp_path):
    mod = "rolling-forecast"
    _, sep = run(mod, "forecast.py", ["--actuals", s("gl_balances.csv"), "--drivers", s("drivers_prior.csv"),
                                      "--pipeline", s("pipeline_prior.csv"), "--actuals-through", "2026-09"], tmp_path / "a")
    _, oct_ = run(mod, "forecast.py", ["--actuals", s("gl_balances.csv"), "--drivers", s("drivers.csv"),
                                       "--pipeline", s("pipeline.csv"), "--prior", str(sep)], tmp_path / "b")
    br = pd.read_csv(oct_ / "bridge.csv")
    steps = br.iloc[1:-1]["change"].sum()
    assert steps == pytest.approx(br.iloc[-1]["ebitda"] - br.iloc[0]["ebitda"], abs=0.01)
    fc = pd.read_csv(oct_ / "forecast.csv")
    assert len(fc) == 18 and fc["period"].iloc[0] == "2026-11"
    assert (fc["revenue"] - fc["cogs"] - fc["opex"] - fc["ebitda"]).abs().max() < 0.01


def test_forecast_rejects_unknown_driver(tmp_path):
    bad = tmp_path / "d.csv"
    pd.DataFrame({"driver": ["win_rte"], "value": [0.3]}).to_csv(bad, index=False)
    mod = load_agent("rolling-forecast", "forecast.py")
    with pytest.raises(Exception, match="unknown driver"):
        mod.main(["--actuals", s("gl_balances.csv"), "--drivers", str(bad), "--quiet"])


def test_scenarios_downside_is_worse(tmp_path):
    _, out = run("scenario-planning", "scenario.py", ["--actuals", s("gl_balances.csv"), "--drivers", s("drivers.csv"),
                                                      "--pipeline", s("pipeline.csv"), "--scenarios", s("scenarios.csv"),
                                                      "--terms", s("financing_terms.csv")], tmp_path)
    summ = pd.read_csv(out / "summary.csv").set_index("Scenario")
    assert summ.loc["Downside", "12m EBITDA"] < summ.loc["Base", "12m EBITDA"] < summ.loc["Upside", "12m EBITDA"]
    assert summ.loc["Downside", "Lowest cash"] < summ.loc["Base", "Lowest cash"]


def test_plan_vs_actual_split_adds_up(tmp_path):
    _, out = run("plan-vs-actual", "plan_vs_actual.py", ["--actuals", s("gl_balances.csv"), "--budget", s("budget.csv"),
                                                         "--volumes", s("volumes.csv"), "--timing", s("timing_items.csv")], tmp_path)
    t = pd.read_csv(out / "lines.csv", dtype={"account": str})
    causes = t[["timing", "volume", "price", "cost", "unexplained"]].sum(axis=1)
    assert (causes - t["variance"]).abs().max() < 0.01
    subs = t[t["account"] == "4000"].iloc[0]
    assert subs["timing"] == pytest.approx(-17_400)


def test_reallocation_is_spend_neutral_and_capped(tmp_path):
    _, out = run("budget-reallocation", "reallocate.py", ["--actuals", s("gl_balances.csv"), "--budget", s("budget.csv"),
                                                          "--commitments", s("commitments.csv"),
                                                          "--performance", s("performance.csv")], tmp_path)
    moves = pd.read_csv(out / "proposed_moves.csv", dtype={"from_account": str, "to_account": str})
    lines = pd.read_csv(out / "lines.csv", dtype={"account": str})
    assert len(moves) >= 1
    for acct, amt in moves.groupby("to_account")["amount"].sum().items():
        cap = lines[lines["account"] == acct]["max_additional_spend"].iloc[0]
        assert amt <= cap
    for acct, amt in moves.groupby("from_account")["amount"].sum().items():
        assert amt <= lines[lines["account"] == acct]["likely_unused"].sum() + 0.01


def test_headcount_finds_payroll_gap(tmp_path):
    md, out = run("headcount-planning", "headcount.py", ["--hiring-plan", s("hiring_plan.csv"), "--loading", s("loading.csv"),
                                                         "--roster", s("roster.csv"), "--actuals", s("gl_balances.csv"),
                                                         "--role-economics", s("role_economics.csv")], tmp_path)
    rec = pd.read_csv(out / "roster_vs_payroll.csv").set_index("department")
    assert rec.loc["Engineering", "gap"] == pytest.approx(9_200, abs=1)
    assert "Slipped:** 4" in md
    nh = pd.read_csv(out / "new_hire_cost.csv")
    assert set(nh.columns) == {"period", "cost"} and nh["cost"].sum() > 0


def test_headcount_prorates_start_month():
    mod = load_agent("headcount-planning", "headcount.py")
    load = {"payroll_tax_pct": 0.0, "benefits_monthly": 0.0, "tools_monthly": 0.0, "one_time_equipment": 0.0}
    costs = mod.monthly_cost(120_000, pd.Timestamp("2026-11-16"), ["2026-10", "2026-11", "2026-12"], load)
    assert costs == pytest.approx([0.0, 10_000 * 15 / 30, 10_000])


def test_unit_economics_flags_low_margin_products(tmp_path):
    _, out = run("unit-economics", "unit_economics.py", ["--revenue", s("revenue_by_customer.csv"), "--cogs", s("cogs_by_product.csv"),
                                                         "--support-cost", s("support_cost.csv"), "--tickets", s("support_tickets.csv"),
                                                         "--sm-spend", s("sm_spend.csv")], tmp_path)
    prod = pd.read_csv(out / "products.csv").set_index("product")
    assert set(prod[prod["margin_pct"] < 20].index) == {"Premium support", "Integrations"}
    rev = pd.read_csv(s("revenue_by_customer.csv"))
    last6 = rev[rev["period"] >= "2026-05"]["revenue"].sum()
    assert prod["revenue"].sum() == pytest.approx(last6, rel=1e-6)


def test_expenses_separates_one_offs(tmp_path):
    md, out = run("expense-analysis", "expenses.py", ["--detail", s("gl_detail.csv"), "--contracts", s("contracts.csv")], tmp_path)
    mv = pd.read_csv(out / "movements.csv", dtype={"account": str}).set_index("account")
    assert mv.loc["6200", "one_off"] == pytest.approx(41_000)
    assert not mv.loc["6200", "needs_decision"]
    assert mv.loc["6300", "needs_decision"]
    ren = pd.read_csv(out / "renewals.csv")
    assert "CloudCRM Inc." in set(ren["vendor"])


def test_reads_excel_and_reports_missing_columns(tmp_path):
    common = load_agent("flux-analysis", "flux.py")
    bal = pd.read_csv(s("gl_balances.csv"))
    xl = tmp_path / "tb.xlsx"
    bal.rename(columns={"account_name": "Account Name", "amount": "Amount"}).to_excel(xl, index=False)
    md = common.main(["--balances", str(xl), "--quiet"])
    assert "Flux analysis: 2026-10" in md
    bad = tmp_path / "bad.csv"
    bal.drop(columns=["category"]).to_csv(bad, index=False)
    with pytest.raises(Exception, match="missing column"):
        common.main(["--balances", str(bad), "--quiet"])


def test_cli_exit_code_on_bad_input(tmp_path):
    bad = tmp_path / "bad.csv"
    pd.DataFrame({"x": [1]}).to_csv(bad, index=False)
    r = subprocess.run([sys.executable, str(ROOT / "agents/flux-analysis/scripts/flux.py"), "--balances", str(bad)],
                       capture_output=True, text=True)
    assert r.returncode == 2 and "Input problem" in r.stderr


# --------------------------------------------------------------------------- edge cases and regressions

def write(tmp_path, name, rows):
    path = tmp_path / name
    pd.DataFrame(rows).to_csv(path, index=False)
    return str(path)


def small_pnl(months, extra=()):
    """A three-account P&L: 4000 subscriptions, 5000 hosting, 6000 salaries."""
    rows = []
    for i, p in enumerate(months):
        rows += [{"period": p, "account": "4000", "account_name": "Subscription revenue", "category": "revenue", "department": "", "amount": 100_000 + 1_000 * i},
                 {"period": p, "account": "5000", "account_name": "Hosting", "category": "cogs", "department": "Engineering", "amount": 20_000},
                 {"period": p, "account": "6000", "account_name": "Salaries", "category": "opex", "department": "Engineering", "amount": 60_000}]
    return rows + list(extra)


def common():
    load_agent("flux-analysis", "flux.py")
    import vrfa_common
    return vrfa_common


def test_numbers_and_periods_are_read_from_text():
    c = common()
    got = c.to_number(pd.Series(["$1,234", "(500)", "-", " 12 ", None]))
    assert got.tolist() == [1234.0, -500.0, 0.0, 12.0, 0.0]
    with pytest.raises(c.InputError, match="not numbers"):
        c.to_number(pd.Series(["abc"]))
    assert [c.to_period(v) for v in ("2026/1", "202610", "Oct 2026", pd.Timestamp("2026-10-31"))] == \
        ["2026-01", "2026-10", "2026-10", "2026-10"]
    with pytest.raises(c.InputError):
        c.to_period("2026-13")
    assert c.pct(-0.04, 0, signed=True) == "0%"
    assert c.as_text(pd.Series([4000.0, "4000", None])).tolist() == ["4000", "4000", ""]


def test_flux_keeps_budget_only_lines_and_minimal_detail(tmp_path):
    bal = write(tmp_path, "bal.csv", small_pnl(["2026-09", "2026-10"]))
    bud = write(tmp_path, "bud.csv", small_pnl(["2026-10"], [
        {"period": "2026-10", "account": "6410", "account_name": "Events", "category": "opex", "department": "Marketing", "amount": 30_000}]))
    detail = write(tmp_path, "detail.csv", [{"period": "2026-10", "account": "6000", "amount": 60_000}])
    notes = write(tmp_path, "notes.csv", [{"account": "6410", "type": "correction", "note": "Events are booked in Q4."}])
    md, out = run("flux-analysis", "flux.py", ["--balances", bal, "--budget", bud, "--detail", detail, "--notes", notes], tmp_path)
    flagged = pd.read_csv(out / "flagged_lines.csv", dtype={"account": str}).set_index("account")
    assert flagged.loc["6410", "vs_budget"] == pytest.approx(-30_000)
    assert flagged.loc["6410", "account_name"] == "Events"
    assert "6410 Events" in md and "inf" not in md and "Events are booked in Q4." in md
    with pytest.raises(Exception, match="prior month"):
        load_agent("flux-analysis", "flux.py").main(["--balances", write(tmp_path, "one.csv", small_pnl(["2026-10"])), "--quiet"])


def test_forecast_recurring_accounts_match_whole_words():
    load_agent("rolling-forecast", "forecast.py")
    import vrfa_forecast as f
    actuals = pd.DataFrame({"period": ["2026-10"] * 3, "account": ["4000", "4200", "4300"],
                            "account_name": ["ARR - platform", "Warranty revenue", "Carriage income"],
                            "category": ["revenue"] * 3, "amount": [100.0, 50.0, 25.0]})
    assert f.recurring_accounts(actuals, "auto") == {"4000"}


def test_forecast_hire_cost_carries_forward_and_gets_its_own_bridge_step(tmp_path):
    actuals = write(tmp_path, "a.csv", small_pnl(["2026-08", "2026-09", "2026-10"]))
    drivers = write(tmp_path, "d.csv", [{"driver": "horizon_months", "value": 6}, {"driver": "recurring_revenue_accounts", "value": 4000}])
    hires = write(tmp_path, "h.csv", [{"period": "2026-11", "cost": "$4,000"}, {"period": "2026-12", "cost": "10,000"}])
    base = ["--actuals", actuals, "--drivers", drivers]
    _, v1 = run("rolling-forecast", "forecast.py", base, tmp_path / "v1")
    md, v2 = run("rolling-forecast", "forecast.py", base + ["--new-hire-cost", hires, "--prior", str(v1)], tmp_path / "v2")
    fc = pd.read_csv(v2 / "forecast.csv")
    assert fc["new_hire_cost"].tolist() == [4_000, 10_000, 10_000, 10_000, 10_000, 10_000]
    assert "its last month is repeated from 2027-01" in md
    br = pd.read_csv(v2 / "bridge.csv").set_index("step")
    assert br.loc["New-hire cost", "change"] == pytest.approx(-54_000)
    assert br.loc["New actuals: recurring revenue run-rate", "change"] == pytest.approx(0, abs=0.01)
    assert br["change"].iloc[1:-1].sum() == pytest.approx(br["change"].iloc[-1], abs=0.01)


def test_forecast_uses_win_rate_for_deals_without_probability(tmp_path):
    load_agent("rolling-forecast", "forecast.py")
    import vrfa_forecast as f
    actuals = pd.DataFrame(small_pnl(["2026-10"]))
    drv = f.resolve_drivers(actuals, {"use_pipeline_probability": 1, "win_rate": 0.5, "ramp_months": 0,
                                      "expansion_rate_monthly": 0, "churn_rate_monthly": 0, "horizon_months": 1})
    pipe = pd.DataFrame({"deal": ["A", "B"], "acv": [12_000, 12_000], "expected_close": ["2026-11", "2026-11"],
                         "probability": ["80%", None]})
    fc = f.run_forecast(actuals, drv, pipe)
    assert fc["new_from_pipeline"].iloc[0] == pytest.approx(1_000 * 0.8 + 1_000 * 0.5)
    assert list(f.stale_deals(pd.DataFrame({"deal": ["old"], "acv": [1], "expected_close": ["2026-09"]}), "2026-10", 1)["deal"]) == ["old"]


def test_scenario_short_history_and_missing_covenant(tmp_path):
    actuals = write(tmp_path, "a.csv", small_pnl(["2026-08", "2026-09", "2026-10"]))
    drivers = write(tmp_path, "d.csv", [{"driver": "horizon_months", "value": 12}])
    terms = write(tmp_path, "t.csv", [{"term": "opening_cash", "value": "100,000"}, {"term": "debt_balance", "value": 500_000},
                                      {"term": "max_net_leverage", "value": 3}, {"term": "min_cash", "value": ""}])
    md, out = run("scenario-planning", "scenario.py", ["--actuals", actuals, "--drivers", drivers, "--terms", terms], tmp_path / "a")
    roll = pd.read_csv(out / "scenario_base.csv")
    # Three months of actuals: the first eight forecast months have no twelve-month EBITDA to test.
    assert roll["net_leverage"].isna().sum() == 8 and not roll["covenant_breach"].any()
    assert "not tested in the first forecast months" in md
    no_cov = write(tmp_path, "t2.csv", [{"term": "opening_cash", "value": 100_000}, {"term": "debt_balance", "value": 500_000}])
    md, _ = run("scenario-planning", "scenario.py", ["--actuals", actuals, "--drivers", drivers, "--terms", no_cov], tmp_path / "b")
    assert "no covenant" in md
    with pytest.raises(Exception, match="opening_cash is required"):
        load_agent("scenario-planning", "scenario.py").main(
            ["--actuals", actuals, "--terms", write(tmp_path, "t3.csv", [{"term": "opening_cash", "value": ""}]), "--quiet"])


def test_plan_vs_actual_timing_and_other_lines(tmp_path):
    months = ["2026-01", "2026-02"]
    interest = [{"period": p, "account": "8000", "account_name": "Interest", "category": "other", "department": "", "amount": 5_000} for p in months]
    actuals = write(tmp_path, "a.csv", small_pnl(months, interest))
    plan = pd.DataFrame(small_pnl(months, interest))
    plan.loc[plan["account"] == "4000", "amount"] = 98_000      # revenue is 5,000 ahead of plan
    plan.loc[plan["account"] == "8000", "amount"] = 1_000
    budget = write(tmp_path, "b.csv", plan)
    timing = write(tmp_path, "t.csv", [{"account": "4000", "item": "Late renewal", "ytd_amount": 9_000}])
    vols = write(tmp_path, "v.csv", [{"period": p, "account": "5000", "plan_volume": 10, "actual_volume": 12} for p in months])
    md, out = run("plan-vs-actual", "plan_vs_actual.py", ["--actuals", actuals, "--budget", budget, "--timing", timing,
                                                         "--volumes", vols, "--min", "1"], tmp_path)
    t = pd.read_csv(out / "lines.csv", dtype={"account": str}).set_index("account")
    # The timing item keeps its sign even though the line beat plan: underlying beat is 14,000.
    assert t.loc["4000", "timing"] == pytest.approx(-9_000)
    assert t.loc["4000", "unexplained"] == pytest.approx(14_000)
    # Hosting is on plan with more volume: volume and rate cancel, nothing is scaled up.
    assert t.loc["5000", ["volume", "cost"]].abs().sum() == pytest.approx(0)
    assert (t[["timing", "volume", "price", "cost", "unexplained"]].sum(axis=1) - t["variance"]).abs().max() < 0.01
    assert "8000" in t.index and "Total EBITDA variance | +$5,000" in md


def test_reallocation_rounds_moves_down_and_matches_without_department(tmp_path):
    months = [f"2026-{m:02d}" for m in range(1, 11)]
    line = lambda p, acct, name, amt: {"period": p, "account": acct, "account_name": name, "category": "opex",  # noqa: E731
                                       "department": "Marketing", "amount": amt}
    actuals = write(tmp_path, "a.csv", [line(p, "6410", "Events", 1_000) for p in months] + [line(p, "6400", "Search", 5_000) for p in months])
    budget = write(tmp_path, "b.csv", [line(f"2026-{m:02d}", "6410", "Events", 2_300) for m in range(1, 13)]
                   + [line(f"2026-{m:02d}", "6400", "Search", 5_000) for m in range(1, 13)])
    commitments = write(tmp_path, "c.csv", [{"account": "6410", "committed_remaining": "5,000"}])
    performance = write(tmp_path, "p.csv", [{"account": "6400", "plan_return": 1.0, "actual_return": 2.0, "max_additional_spend": 50_000}])
    md, out = run("budget-reallocation", "reallocate.py", ["--actuals", actuals, "--budget", budget, "--commitments", commitments,
                                                          "--performance", performance], tmp_path)
    lines = pd.read_csv(out / "lines.csv", dtype={"account": str}).set_index("account")
    assert lines.loc["6410", "committed"] == 5_000          # matched although the file has no department
    assert lines.loc["6410", "likely_unused"] == pytest.approx(12_600)
    moves = pd.read_csv(out / "proposed_moves.csv")
    assert moves["amount"].tolist() == [12_000]            # rounded down, never above the 12,600 unused
    assert "1 reallocation proposed" in md


def test_headcount_rejects_unknown_shift_and_ends_on_a_steady_month(tmp_path):
    plan = write(tmp_path, "plan.csv", [{"req_id": "R-1", "role": "Engineer", "department": "Engineering",
                                         "planned_start": "2028-03-16", "base_salary": "$120,000"}])
    mod = load_agent("headcount-planning", "headcount.py")
    with pytest.raises(Exception, match="no open role or department called Sales"):
        mod.main(["--hiring-plan", plan, "--shift-department", "Sales=-4", "--quiet"])
    _, out = run("headcount-planning", "headcount.py", ["--hiring-plan", plan, "--fiscal-year", "2026", "--as-of", "2026-01"], tmp_path)
    nh = pd.read_csv(out / "new_hire_cost.csv")
    assert nh["period"].iloc[-1] == "2028-04" and nh["cost"].iloc[-1] == pytest.approx(10_000)


def test_unit_economics_allocates_all_support_cost(tmp_path):
    months = ["2026-09", "2026-10"]
    rev = write(tmp_path, "r.csv", [{"period": p, "customer": c, "segment": "SMB", "product": "Core", "revenue": 1_000}
                                    for p in months for c in ("A", "B")])
    cogs = write(tmp_path, "c.csv", [{"period": p, "product": "Core", "amount": 400} for p in months])
    support = write(tmp_path, "s.csv", [{"period": p, "amount": 300} for p in months])
    # Customer Z raised tickets but has no revenue; 2026-09 has no tickets at all.
    tickets = write(tmp_path, "t.csv", [{"period": "2026-10", "customer": "A", "tickets": 1},
                                        {"period": "2026-10", "customer": "Z", "tickets": 9}])
    _, out = run("unit-economics", "unit_economics.py", ["--revenue", rev, "--cogs", cogs, "--support-cost", support,
                                                         "--tickets", tickets, "--window", "1"], tmp_path)
    seg = pd.read_csv(out / "segments.csv").iloc[0]
    assert seg["support"] == pytest.approx(300)
    assert seg["gross_margin_pct"] == pytest.approx(80) and seg["contribution_margin_pct"] == pytest.approx(65)
    cust = pd.read_csv(out / "customers.csv").set_index("customer")
    assert cust.loc["A", "contribution"] == pytest.approx(1_000 - 200 - 300)


def test_expenses_short_history_and_contracts_without_notice(tmp_path):
    rows = [{"period": p, "account": "6300", "account_name": "Software", "category": "opex", "vendor": "Vendor A",
             "memo": "Monthly", "amount": 10_000} for p in ("2026-08", "2026-09", "2026-10")]
    rows.append({"period": "2026-10", "account": "6300", "account_name": "Software", "category": "opex", "vendor": "Vendor B",
                 "memo": "Setup fee", "amount": 6_000})
    rows.append({"period": "2026-10", "account": "6300", "account_name": "Software", "category": "opex", "vendor": "Vendor A",
                 "memo": "Extra seats", "amount": 2_000})
    detail = write(tmp_path, "d.csv", rows)
    contracts = write(tmp_path, "c.csv", [{"vendor": "Vendor A", "renewal_date": "2026-12-15"},
                                          {"vendor": "Old vendor", "renewal_date": "2026-01-31"}])
    md, out = run("expense-analysis", "expenses.py", ["--detail", detail, "--contracts", contracts], tmp_path)
    line = pd.read_csv(out / "cost_lines.csv").iloc[0]
    assert line["average"] == pytest.approx(10_000)          # two months of history, not diluted over six
    assert line["one_off"] == pytest.approx(6_000) and line["run_rate_change"] == pytest.approx(2_000)
    assert line["run_rate_change"] + line["one_off"] == pytest.approx(line["change_vs_avg"])
    assert "the average covers 2 months, not 6" in md
    assert pd.read_csv(out / "renewals.csv")["vendor"].tolist() == ["Vendor A"]
