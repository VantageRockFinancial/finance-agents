"""Generate the sample data set for Acme Cloud Co., a fictional software company.

Every number is made up. The data is seeded, so running this again gives the same
files. It includes a few planted stories (a services mix shift, a one-off systems
migration, new software seats, two renewals that slipped, an under-spent events
budget) so each agent has something real to find.

    python tools/make_sample_data.py            # writes sample-data/acme/
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "sample-data" / "acme"
rng = np.random.default_rng(2026)


def periods(start: str, end: str) -> list[str]:
    s, e = pd.Period(start, "M"), pd.Period(end, "M")
    return [str(p) for p in pd.period_range(s, e, freq="M")]


ACTUAL = periods("2025-01", "2026-10")
FY = periods("2026-01", "2026-12")

ACCOUNTS = [
    # account, name, category, department
    ("4000", "Subscription revenue", "revenue", ""),
    ("4100", "Professional services revenue", "revenue", ""),
    ("5000", "Hosting and infrastructure", "cogs", "Engineering"),
    ("5100", "Services delivery", "cogs", "Services"),
    ("5200", "Customer support", "cogs", "Support"),
    ("6000", "Salaries", "opex", None),  # split by department
    ("6050", "Payroll taxes and benefits", "opex", None),
    ("6200", "Contractors", "opex", "Engineering"),
    ("6300", "Software subscriptions", "opex", "G&A"),
    ("6400", "Paid search", "opex", "Marketing"),
    ("6410", "Events and sponsorships", "opex", "Marketing"),
    ("6420", "Content marketing", "opex", "Marketing"),
    ("6500", "Rent and facilities", "opex", "G&A"),
    ("6600", "Travel", "opex", "Sales"),
    ("6700", "Professional fees", "opex", "G&A"),
]
NAME = {a: n for a, n, _, _ in ACCOUNTS}
CAT = {a: c for a, _, c, _ in ACCOUNTS}
SAL_DEPTS = {"Sales": 55_000, "Marketing": 26_000, "Engineering": 100_000, "G&A": 32_000}

VENDORS = {
    "5000": [("Skyhost Cloud", 0.82), ("EdgeCDN Networks", 0.18)],
    "5100": [("Services team payroll", 0.7), ("Delivery partners", 0.3)],
    "5200": [("Support team payroll", 0.85), ("HelpDesk Pro", 0.15)],
    "6200": [("Kestrel Dev Partners", 0.6), ("Freelance engineers", 0.4)],
    "6300": [("CloudCRM Inc.", 0.45), ("OfficeSuite Online", 0.25), ("Ledgerly Accounting", 0.15), ("DesignHub", 0.15)],
    "6400": [("SearchAds Platform", 1.0)],
    "6410": [("Trade show deposits", 0.7), ("Event travel", 0.3)],
    "6420": [("Wordsmith Agency", 0.7), ("Stock media", 0.3)],
    "6500": [("Harborview Properties", 0.85), ("Utilities", 0.15)],
    "6600": [("Corporate card - travel", 1.0)],
    "6700": [("Ashford & Lane LLP", 0.55), ("Brightline Audit", 0.45)],
}


def noise(scale: float = 0.02) -> float:
    return float(1 + rng.normal(0, scale))


def actual_amount(acct: str, i: int, per: str, dept: str = "") -> float:
    """Monthly actual by account. i is the month index from 2025-01."""
    subs = 520_000 * (1.0145 ** i)
    if per >= "2026-08":  # two renewals slipped from Aug to Nov (price uplift not yet live)
        subs -= 9_000
    services = 78_000 * noise(0.06)
    if per == "2026-10":
        services = 116_000  # implementation-heavy month: mix shifts to services
    if acct == "4000":
        return subs * noise(0.004)
    if acct == "4100":
        return services
    if acct == "5000":
        return subs * 0.115 * noise(0.03)
    if acct == "5100":
        return services * 0.76 * noise(0.03)
    if acct == "5200":
        return subs * 0.062 * noise(0.03)
    if acct == "6000":
        base = SAL_DEPTS[dept] * (1.008 ** i)
        if dept == "Sales" and per >= "2026-09":
            base += 14_000  # two AEs started in September
        return base * noise(0.01)
    if acct == "6200":
        v = 24_000 * noise(0.08)
        if per >= "2026-04":
            v += 6_000  # extra contractors in Engineering
        return v
    if acct == "6300":
        v = 29_500 * noise(0.01)
        if per == "2026-10":
            v += 5_400  # 9 new CloudCRM seats for Sales
        return v
    if acct == "6400":
        return 38_000 * (1.01 ** i) * noise(0.04)
    if acct == "6410":
        v = 9_000 * noise(0.3)
        if per in ("2025-03", "2025-09"):
            v += 45_000
        if per == "2026-03":
            v += 30_000
        return v
    if acct == "6420":
        return 14_000 * noise(0.05)
    if acct == "6500":
        return 34_500 if per < "2026-01" else 36_200
    if acct == "6600":
        return 16_500 * noise(0.12)
    if acct == "6700":
        v = 10_500 * noise(0.1)
        if per in ("2025-03", "2026-03"):
            v += 28_000  # annual audit
        return v
    raise KeyError(acct)


def build_gl() -> tuple[pd.DataFrame, pd.DataFrame]:
    detail = []
    for i, per in enumerate(ACTUAL):
        day = f"{per}-28"
        for acct, name, cat, dept in ACCOUNTS:
            depts = list(SAL_DEPTS) if dept is None else [dept]
            for d in depts:
                if acct == "6050":
                    continue
                amt = round(actual_amount(acct, i, per, d), 2)
                if acct == "4000":
                    detail.append((day, per, acct, d, "Subscription billing run", f"Monthly billing {per}", amt))
                    continue
                if acct == "4100":
                    detail.append((day, per, acct, d, "Implementation projects", f"Services billed {per}", amt))
                    continue
                if acct == "6000":
                    detail.append((day, per, acct, d, "Payroll", f"{d} payroll {per}", amt))
                    detail.append((day, per, "6050", d, "Payroll", f"{d} taxes and benefits {per}", round(amt * 0.22, 2)))
                    continue
                remaining = amt
                special = []
                if acct == "6200" and per == "2026-10":
                    special = [("Brightpath Consulting", "Systems migration - ERP cutover (one-off)", 41_000.0)]
                if acct == "6300" and per == "2026-10":
                    special = [("CloudCRM Inc.", "9 additional Sales seats", 5_400.0)]
                    remaining -= 5_400.0
                for v, memo, a in special:
                    detail.append((day, per, acct, d, v, memo, a))
                parts = VENDORS[acct]
                for j, (v, share) in enumerate(parts):
                    a = round(remaining * share, 2) if j < len(parts) - 1 else round(remaining - sum(round(remaining * s, 2) for _, s in parts[:-1]), 2)
                    detail.append((day, per, acct, d, v, f"{v} {per}", a))
    gl = pd.DataFrame(detail, columns=["date", "period", "account", "department", "vendor", "memo", "amount"])
    gl.insert(3, "account_name", gl["account"].map(NAME))
    gl.insert(4, "category", gl["account"].map(CAT))
    bal = (gl.groupby(["period", "account", "account_name", "category", "department"], as_index=False)["amount"].sum())
    bal["amount"] = bal["amount"].round(2)
    return gl, bal


def build_budget(bal: pd.DataFrame) -> pd.DataFrame:
    """FY2026 plan, set in December 2025 from the 2025 run-rate plus planned changes."""
    dec = bal[bal["period"] == "2025-12"].set_index(["account", "department"])["amount"]
    rows = []
    for k, per in enumerate(FY, start=1):
        for (acct, dept), base in dec.items():
            if acct == "4000":
                v = 520_000 * (1.0145 ** 11) * (1.0155 ** k)
                if per >= "2026-08":
                    v += 2_000  # planned renewal uplift
            elif acct == "4100":
                v = 80_000
            elif acct in ("5000", "5200"):
                v = base * (1.0155 ** k)
            elif acct == "5100":
                v = 80_000 * 0.74
            elif acct in ("6000", "6050"):
                v = base * (1.008 ** k)
                if dept == "Sales" and per >= "2026-07":
                    v += 14_000 * (0.22 if acct == "6050" else 1.0)
            elif acct == "6200":
                v = 22_000
            elif acct == "6300":
                v = 31_000
            elif acct == "6400":
                v = 40_000
            elif acct == "6410":
                v = 28_000
            elif acct == "6420":
                v = 15_000
            elif acct == "6500":
                v = 36_200
            elif acct == "6600":
                v = 17_000
            elif acct == "6700":
                v = 12_000 + (28_000 if per == "2026-03" else 0)
            else:
                v = base
            rows.append((per, acct, NAME[acct], CAT[acct], dept, round(v, 2)))
    return pd.DataFrame(rows, columns=["period", "account", "account_name", "category", "department", "amount"])


def build_volumes(bal: pd.DataFrame, budget: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for per in FY:
        if per > ACTUAL[-1]:
            break
        a = bal[bal["period"] == per].groupby("account")["amount"].sum()
        b = budget[budget["period"] == per].groupby("account")["amount"].sum()
        # Subscription: active customers. Price per customer ~ $1,450 plan.
        plan_cust = round(b["4000"] / 1_450)
        act_cust = round(a["4000"] / 1_462)
        rows.append((per, "4000", "active customers", plan_cust, act_cust))
        rows.append((per, "4100", "billable hours", round(b["4100"] / 185), round(a["4100"] / 182)))
        rows.append((per, "6200", "contractor hours", round(b["6200"] / 95), round(a["6200"] / 97)))
    return pd.DataFrame(rows, columns=["period", "account", "metric", "plan_volume", "actual_volume"])


def build_pipeline() -> tuple[pd.DataFrame, pd.DataFrame]:
    deals = [
        ("D-1041", "Harlow Logistics", 96_000, "2026-11", "2026-12", 0.6),
        ("D-1047", "Brookfield Dental Group", 54_000, "2026-11", "2026-11", 0.7),
        ("D-1052", "Meridian Freight", 132_000, "2026-11", "2027-01", 0.5),
        ("D-1055", "Oakline Retail", 38_000, "2026-12", "2026-12", 0.4),
        ("D-1058", "Summit Health Partners", 210_000, "2027-02", "2027-02", 0.3),
        ("D-1060", "Granite Ridge Builders", 44_000, "2026-12", "2026-12", 0.5),
        ("D-1063", "Calder Insurance", 120_000, "2027-01", "2027-01", 0.35),
        ("D-1066", "Northgate Schools", 66_000, "2027-03", "2027-03", 0.25),
        ("D-1069", "Pinecrest Manufacturing", 88_000, "2027-02", "2027-02", 0.3),
        ("D-1071", "Bayside Clinics", 48_000, "2027-04", None, 0.2),
    ]
    cur = pd.DataFrame([(d, c, acv, close, stage_p) for d, c, acv, close, _, stage_p in deals],
                       columns=["deal", "customer", "acv", "expected_close", "probability"])
    prior = pd.DataFrame([(d, c, acv, pclose, stage_p) for d, c, acv, _, pclose, stage_p in deals if pclose],
                         columns=["deal", "customer", "acv", "expected_close", "probability"])
    return cur, prior


def build_drivers() -> tuple[pd.DataFrame, pd.DataFrame]:
    cur = [
        ("horizon_months", 18, "Board asked for 18 months"),
        ("recurring_revenue_accounts", "4000", "Subscription revenue"),
        ("expansion_rate_monthly", 0.012, "Net seat growth, last 6 months"),
        ("churn_rate_monthly", 0.008, "Logo + downgrade churn, last 6 months"),
        ("win_rate", 0.30, "Trailing 4 quarters, qualified pipeline"),
        ("ramp_months", 1, "Billing starts the month after signature"),
        ("new_mrr_monthly", 3_000, "Self-serve sign-ups"),
        ("price_increase_pct", 0.04, "List price increase on renewal base"),
        ("price_increase_period", "2027-01", "Announced to customers in October"),
        ("services_revenue_monthly", 82_000, "Booked implementation backlog"),
        ("services_growth_monthly", 0.0, ""),
        ("gross_margin_pct", "auto", ""),
        ("opex_monthly", "auto", ""),
        ("opex_growth_monthly", 0.004, "Inflation and tools"),
    ]
    prior = [
        ("horizon_months", 18, ""),
        ("recurring_revenue_accounts", "4000", ""),
        ("expansion_rate_monthly", 0.011, ""),
        ("churn_rate_monthly", 0.009, ""),
        ("win_rate", 0.27, ""),
        ("ramp_months", 1, ""),
        ("new_mrr_monthly", 3_000, ""),
        ("price_increase_pct", 0.03, ""),
        ("price_increase_period", "2027-01", ""),
        ("services_revenue_monthly", 80_000, ""),
        ("services_growth_monthly", 0.0, ""),
        ("gross_margin_pct", "auto", ""),
        ("opex_monthly", "auto", ""),
        ("opex_growth_monthly", 0.004, ""),
    ]
    cols = ["driver", "value", "note"]
    return pd.DataFrame(cur, columns=cols), pd.DataFrame(prior, columns=cols)


def build_scenarios() -> tuple[pd.DataFrame, pd.DataFrame]:
    sc = pd.DataFrame([
        ("Downside", "churn_rate_monthly", 0.013, "Churn back to 2024 levels"),
        ("Downside", "win_rate", 0.2, ""),
        ("Downside", "slip_largest_deals", 2, "Two largest deals slip"),
        ("Downside", "slip_months", 3, "...by a quarter"),
        ("Downside", "services_revenue_monthly", 65_000, "Implementations pushed"),
        ("Upside", "win_rate", 0.36, ""),
        ("Upside", "expansion_rate_monthly", 0.015, ""),
        ("Launch delay", "new_mrr_monthly", 0, "New product launch slips 60 days: no self-serve adds"),
    ], columns=["scenario", "driver", "value", "note"])
    terms = pd.DataFrame([
        ("opening_cash", 2_150_000, "Bank balance at 2026-10-31"),
        ("debt_balance", 3_500_000, "Term loan outstanding"),
        ("debt_service_monthly", 95_000, "Principal and interest"),
        ("debt_amortization_monthly", 70_000, "Principal part of debt service"),
        ("capex_monthly", 25_000, ""),
        ("working_capital_pct_of_revenue_change", 0.25, "Receivables tie-up on growth"),
        ("max_net_leverage", 3.0, "Net debt / LTM EBITDA covenant"),
        ("min_cash", 750_000, "Board-set cash floor"),
    ], columns=["term", "value", "note"])
    return sc, terms


def build_reallocation(bal: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    commitments = pd.DataFrame([
        ("6400", "Marketing", 0, "Paid search is month to month"),
        ("6410", "Marketing", 12_000, "Booth deposit, December conference"),
        ("6420", "Marketing", 22_000, "Agency retainer through December"),
        ("6600", "Sales", 0, ""),
        ("6200", "Engineering", 30_000, "Kestrel SOW through December"),
        ("6300", "G&A", 62_000, "Annual and monthly SaaS contracts"),
    ], columns=["account", "department", "committed_remaining", "note"])
    performance = pd.DataFrame([
        ("6400", "Marketing", "pipeline $ per $1 spent", 1.1, 2.4, 60_000),
        ("6410", "Marketing", "pipeline $ per $1 spent", 1.5, 0.6, 0),
        ("6420", "Marketing", "pipeline $ per $1 spent", 0.8, 0.9, 10_000),
    ], columns=["account", "department", "metric", "plan_return", "actual_return", "max_additional_spend"])
    return commitments, performance


def build_headcount(bal: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Roster reconciles to October payroll in the GL, except one Engineering hire
    who is on payroll but missing from the HRIS export (a planted gap)."""
    last = bal[(bal["period"] == ACTUAL[-1]) & (bal["account"] == "6000")].set_index("department")["amount"]
    sizes = {"Sales": 10, "Marketing": 4, "Engineering": 12, "G&A": 5}
    roster = []
    eid = 100
    for dept, n in sizes.items():
        monthly = float(last[dept]) - (9_200 if dept == "Engineering" else 0)
        weights = np.array([0.85 + 0.03 * (k % 10) for k in range(n)])
        salaries = np.round(monthly * 12 * weights / weights.sum(), 0)
        for k, sal in enumerate(salaries):
            eid += 1
            roster.append((f"E{eid}", dept, f"{dept} staff", float(sal), "2024-01-15"))
    roster = pd.DataFrame(roster, columns=["employee_id", "department", "role", "annual_salary", "start_date"])
    hiring = pd.DataFrame([
        ("R-201", "Account Executive", "Sales", "2026-11-01", 120_000, "open", "2026-12-15"),
        ("R-202", "Account Executive", "Sales", "2026-12-01", 120_000, "open", "2027-01-12"),
        ("R-203", "Sales Development Rep", "Sales", "2027-01-04", 70_000, "open", ""),
        ("R-204", "Senior Engineer", "Engineering", "2026-11-15", 175_000, "offer", "2026-12-01"),
        ("R-205", "Engineer", "Engineering", "2027-01-04", 150_000, "open", "2027-02-15"),
        ("R-206", "Product Designer", "Engineering", "2027-02-01", 135_000, "open", ""),
        ("R-207", "Demand Gen Manager", "Marketing", "2027-01-04", 125_000, "open", ""),
        ("R-208", "Senior Accountant", "G&A", "2026-12-01", 105_000, "open", ""),
        ("R-209", "Customer Success Manager", "Sales", "2027-03-01", 95_000, "open", ""),
    ], columns=["req_id", "role", "department", "planned_start", "base_salary", "status", "expected_start"])
    loading = pd.DataFrame([
        ("*", 0.22, 900, 250, 2_500),
        ("Engineering", 0.22, 900, 450, 3_500),
    ], columns=["department", "payroll_tax_pct", "benefits_monthly", "tools_monthly", "one_time_equipment"])
    economics = pd.DataFrame([
        ("Account Executive", 4, 9_000, 0.78, "New MRR closed per month at full productivity"),
    ], columns=["role", "ramp_months", "new_mrr_per_month_at_full", "gross_margin_pct", "note"])
    return {"roster": roster, "hiring_plan": hiring, "loading": loading, "role_economics": economics}


def build_unit_economics() -> dict[str, pd.DataFrame]:
    segs = {"Enterprise": (14, 9_000, 0.25), "Mid-market": (46, 2_600, 0.2), "Small business": (150, 650, 0.15), "Self-serve": (240, 120, 0.1)}
    products = ["Core platform", "Analytics add-on", "Integrations", "Premium support"]
    prod_mix = {"Enterprise": [0.6, 0.15, 0.1, 0.15], "Mid-market": [0.66, 0.2, 0.08, 0.06],
                "Small business": [0.8, 0.08, 0.06, 0.06], "Self-serve": [0.95, 0.05, 0, 0]}
    months = periods("2025-11", "2026-10")
    rows, tickets = [], []
    cid = 0
    for seg, (n, mrr, start_share) in segs.items():
        for k in range(n):
            cid += 1
            cust = f"C{cid:04d}"
            # some customers start during the window (new logos)
            start = months[0] if rng.random() > start_share * 2 else months[int(rng.integers(1, len(months)))]
            size = mrr * float(rng.lognormal(0, 0.35))
            for per in months:
                if per < start:
                    continue
                for p, share in zip(products, prod_mix[seg]):
                    if share:
                        rows.append((per, cust, seg, p, round(size * share, 2)))
                t = {"Enterprise": 6, "Mid-market": 3, "Small business": 2.6, "Self-serve": 0.4}[seg]
                tickets.append((per, cust, int(rng.poisson(t))))
    rev = pd.DataFrame(rows, columns=["period", "customer", "segment", "product", "revenue"])
    tk = pd.DataFrame(tickets, columns=["period", "customer", "tickets"])
    margins = {"Core platform": 0.18, "Analytics add-on": 0.12, "Integrations": 0.74, "Premium support": 0.79}
    cogs = (rev.groupby(["period", "product"], as_index=False)["revenue"].sum())
    cogs["amount"] = (cogs["revenue"] * cogs["product"].map(margins)).round(2)
    cogs = cogs.drop(columns="revenue")
    support = pd.DataFrame([(p, 42_000.0) for p in months], columns=["period", "amount"])
    sm = []
    for i, per in enumerate(months):
        late = i >= 6
        sm += [(per, "Enterprise", 52_000), (per, "Mid-market", 48_000),
               (per, "Small business", 34_000 if not late else 41_000), (per, "Self-serve", 9_000)]
    sm = pd.DataFrame(sm, columns=["period", "segment", "amount"])
    return {"revenue_by_customer": rev, "cogs_by_product": cogs, "support_cost": support,
            "support_tickets": tk, "sm_spend": sm}


def build_notes() -> pd.DataFrame:
    return pd.DataFrame([
        ("2026-09", "4100", "correction", "Services revenue moves with implementation start dates, not new bookings. Say which projects started."),
        ("2026-09", "6000", "correction", "Do not call Sales payroll growth 'overspend': the two AEs were in the plan from July."),
        ("2026-09", "6400", "correction", "Paid search is managed to a return target, not a fixed budget. Report the return alongside spend."),
        ("2026-09", "5000", "correction", "Hosting should be read as a % of subscription revenue (target 11-12%), not in dollars."),
        ("2026-09", "6600", "explanation", "Travel up on two customer onsites for Meridian Freight evaluation."),
    ], columns=["period", "account", "type", "note"])


def build_contracts() -> pd.DataFrame:
    return pd.DataFrame([
        ("CloudCRM Inc.", 15_000, "2027-01-31", 60, "Seat-based; price per seat $600"),
        ("Skyhost Cloud", 58_000, "2027-06-30", 90, "Committed spend agreement"),
        ("Wordsmith Agency", 9_800, "2026-12-31", 30, "Content retainer"),
        ("Harborview Properties", 30_800, "2028-12-31", 180, "Office lease"),
        ("HelpDesk Pro", 4_300, "2026-12-15", 30, "Support tooling"),
    ], columns=["vendor", "monthly_amount", "renewal_date", "notice_days", "note"])


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT
    out.mkdir(parents=True, exist_ok=True)
    gl, bal = build_gl()
    budget = build_budget(bal)
    files: dict[str, pd.DataFrame] = {
        "gl_detail": gl, "gl_balances": bal, "budget": budget,
        "volumes": build_volumes(bal, budget), "notes": build_notes(), "contracts": build_contracts(),
    }
    files["pipeline"], files["pipeline_prior"] = build_pipeline()
    files["drivers"], files["drivers_prior"] = build_drivers()
    files["scenarios"], files["financing_terms"] = build_scenarios()
    files["commitments"], files["performance"] = build_reallocation(bal)
    files["timing_items"] = pd.DataFrame([
        ("4000", "Renewal uplift: Harlow Logistics", 9_000, 3_000, "2026-11", "Signed late; uplift starts November"),
        ("4000", "Renewal uplift: Calder Insurance", 8_400, 2_800, "2027-01", "Procurement delay"),
    ], columns=["account", "item", "ytd_amount", "monthly_amount", "expected_period", "note"])
    files.update(build_headcount(bal))
    files.update(build_unit_economics())
    for name, df in files.items():
        df.to_csv(out / f"{name}.csv", index=False)
    print(f"Wrote {len(files)} files to {out}")


if __name__ == "__main__":
    main()
