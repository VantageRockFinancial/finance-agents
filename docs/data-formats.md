# Data formats

Every agent reads plain CSV or Excel (the first sheet). Column names are matched without regard to case, spaces or
punctuation, so `Account Name`, `account name` and `account_name` are the same column. Extra columns are ignored.
The sample files in [`sample-data/acme`](../sample-data/acme) follow every layout below.

Conventions used everywhere:

- **period**: the month, as `2026-10`, `2026/10`, `202610`, `Oct 2026` or any date in the month.
- **category**: one of `revenue`, `cogs`, `opex`, `other`. Aliases such as `income`, `sales`, `cost of sales`,
  `cost of revenue`, `operating expenses` and `expense` are understood. The agents work to EBITDA, so `other`
  (interest, tax and the like) is kept out of the summaries.
- **amount**: positive for revenue **and** for costs. Profit is revenue minus costs. `$`, thousands commas and
  `(1,234)` for negatives are accepted.
- **account**: your account number or code, read as text.
- **rates**: decimals, so `0.04` is 4%.

If your export looks different, ask Claude to map it (the skills do this), or reshape it once in a spreadsheet. When
a file is missing a column or holds a value the script cannot read, the script stops with a message that starts
"Input problem" and names the file and column.

## P&L balances (`gl_balances.csv`) and budget (`budget.csv`)

One row per month, account and (optionally) department. Most ERPs export this as a monthly trial balance or a P&L by
month. Keep the income statement accounts only.

| period | account | account_name | category | department | amount |
| --- | --- | --- | --- | --- | ---: |
| 2026-10 | 4000 | Subscription revenue | revenue | | 694562.10 |
| 2026-10 | 6300 | Software subscriptions | opex | G&A | 34897.00 |

Required: `period, account, category, amount`. Optional: `account_name`, `department`.

Used by: Flux Analysis, Rolling Forecast, Scenario, Plan vs. Actual, Budget Reallocation, and the Headcount Planning
payroll tie-out. `department` is needed by the payroll tie-out and by Flux Analysis with `--by-department`. Budget
Reallocation works line by line on account and department, and treats a file without `department` as one department.

## GL detail (`gl_detail.csv`)

One row per journal line, from the general ledger or AP detail report.

| date | period | account | account_name | category | department | vendor | memo | amount |
| --- | --- | --- | --- | --- | --- | --- | --- | ---: |
| 2026-10-28 | 2026-10 | 6200 | Contractors | opex | Engineering | Brightpath Consulting | Systems migration - ERP cutover (one-off) | 41000 |

Required: `period` (or `date`), `account`, `amount`. Optional: `account_name`, `category`, `department`, `vendor`,
`memo`.

Used by: Flux Analysis (to find what is behind a move) and Expense. For the Expense Agent, the words one-off,
one-time, non-recurring, annual, setup or migration in a memo mark that entry as a one-off. Without a `category`
column the Expense Agent treats every account in the file as a cost line.

## Notes (`notes.csv`): Flux Analysis

| period | account | type | note |
| --- | --- | --- | --- |
| 2026-09 | 6400 | correction | Paid search is managed to a return target. Report the return alongside spend. |

Required: `account, note`. Optional: `period`, `type`. `type` is `explanation` (what was said) or `correction` (what
a reviewer changed). Corrections from the month before the one under review are listed for the new narrative; the
last three notes on a flagged account are shown under it.

## Drivers (`drivers.csv`): Rolling Forecast, Scenario

| driver | value | note |
| --- | --- | --- |
| win_rate | 0.30 | Trailing 4 quarters |
| gross_margin_pct | auto | |

Leave a driver out, or set it to `auto`, to use its default or to calculate it from the last three months of actuals.
A driver name the model does not know stops the run, so a typo cannot fall back to a default unnoticed.

| Driver | Default | Meaning |
| --- | --- | --- |
| `horizon_months` | 18 | Months to forecast after the last actual month |
| `recurring_revenue_accounts` | auto | Accounts that hold recurring revenue, separated by `;`. Auto: revenue accounts whose name contains subscription, recurring, SaaS, ARR or MRR |
| `expansion_rate_monthly` | 0.01 | Monthly growth of existing recurring revenue |
| `churn_rate_monthly` | 0.01 | Monthly share of recurring revenue lost |
| `win_rate` | 0.25 | Share of pipeline value expected to close |
| `use_pipeline_probability` | 0 | 1 = weight each deal by its own probability (`win_rate` where a deal has none) |
| `ramp_months` | 1 | Months from close to first revenue |
| `new_mrr_monthly` | 0 | New recurring revenue per month that is not yet in the pipeline |
| `price_increase_pct` | 0 | One-off price increase on the recurring base |
| `price_increase_period` | | Month the price increase takes effect |
| `services_revenue_monthly` | auto | Monthly non-recurring revenue. Auto: average of the last three months |
| `services_growth_monthly` | 0 | Monthly growth of non-recurring revenue |
| `gross_margin_pct` | auto | Gross margin on total revenue. Auto: the last three months combined |
| `opex_monthly` | auto | Operating expenses per month before new hires. Auto: average of the last three months |
| `opex_growth_monthly` | 0 | Monthly growth of the opex base |

Every run writes `drivers_used.csv` with the value and source of each driver.

## Pipeline (`pipeline.csv`): Rolling Forecast, Scenario

| deal | customer | acv | expected_close | probability |
| --- | --- | ---: | --- | ---: |
| D-1041 | Harlow Logistics | 96000 | 2026-11 | 0.6 |

Required: `acv` (annual contract value) and `expected_close`. Optional: `deal`, `probability` (0-1 or 0-100), used
only when the driver `use_pipeline_probability` is 1; otherwise `win_rate` applies to every deal. A deal adds
ACV / 12, weighted, to recurring revenue from `expected_close` plus `ramp_months`. Deals that would have gone live on
or before the last actual month are left out and listed in the report.

## New-hire cost (`new_hire_cost.csv`): Rolling Forecast, Scenario

| period | cost |
| --- | ---: |
| 2026-12 | 69304.30 |

Written by the Headcount Planning Agent. The cost is added to opex on top of the run-rate. Forecast months after the
file ends repeat its last month.

## Scenarios (`scenarios.csv`) and financing terms (`financing_terms.csv`): Scenario

| scenario | driver | value | note |
| --- | --- | --- | --- |
| Downside | churn_rate_monthly | 0.013 | |
| Downside | slip_largest_deals | 2 | |

`driver` is any forecast driver except `horizon_months`, or one of: `slip_largest_deals` (how many of the largest
deals to push out), `slip_months` (by how many months, default 3), `drop_deals` (deal ids separated by `;`),
`revenue_haircut_pct` (cut every forecast month's revenue by this share), `opex_change_pct` (change every forecast
month's opex by this share).

| term | value |
| --- | ---: |
| opening_cash | 2150000 |
| max_net_leverage | 3.0 |

Terms: `opening_cash` (required; cash at the end of the last actual month), `debt_balance`, `debt_service_monthly`
(principal and interest), `debt_amortization_monthly` (the principal part, which reduces debt), `capex_monthly`,
`working_capital_pct_of_revenue_change` (cash tied up per $1 of monthly revenue growth), `max_net_leverage` (the
covenant: net debt / last-twelve-months EBITDA; leave it out if there is none), `min_cash` (the cash floor).

## Volumes (`volumes.csv`) and timing items (`timing_items.csv`): Plan vs. Actual

| period | account | metric | plan_volume | actual_volume |
| --- | --- | --- | ---: | ---: |
| 2026-10 | 4000 | active customers | 546 | 538 |

One volume measure per account and month. It splits that account's variance into volume and price (revenue) or
volume and rate (cost).

| account | item | ytd_amount | monthly_amount | expected_period |
| --- | --- | ---: | ---: | --- |
| 4000 | Renewal uplift: Harlow Logistics | 9000 | 3000 | 2026-11 |

A timing item is a miss that will reverse: revenue that lands later, or cost that came early. `ytd_amount` is how
much of the year-to-date miss the item explains (as a positive number), `monthly_amount` is its monthly size, and
`expected_period` is the month it lands. The last two feed the full-year outlook.

## Commitments (`commitments.csv`) and performance (`performance.csv`): Budget Reallocation

| account | department | committed_remaining |
| --- | --- | ---: |
| 6410 | Marketing | 12000 |

Spend that is contracted for the rest of the window but not yet in actuals.

| account | department | metric | plan_return | actual_return | max_additional_spend |
| --- | --- | --- | ---: | ---: | ---: |
| 6400 | Marketing | pipeline $ per $1 spent | 1.1 | 2.4 | 60000 |

`plan_return` and `actual_return` are in whatever unit `metric` names. `max_additional_spend` is how much more the
line could absorb before the window ends; a line with none cannot receive budget. `department` can be left out of
either file when the account is budgeted in one department only.

## Headcount Planning: `hiring_plan.csv`, `loading.csv`, `roster.csv`, `role_economics.csv`

| req_id | role | department | planned_start | base_salary | status | expected_start |
| --- | --- | --- | --- | ---: | --- | --- |
| R-201 | Account Executive | Sales | 2026-11-01 | 120000 | open | 2026-12-15 |

`status` and `expected_start` are optional. A blank `expected_start` means the planned date still holds. Rows with
status `hired` are left out, because their cost is already in payroll.

| department | payroll_tax_pct | benefits_monthly | tools_monthly | one_time_equipment |
| --- | ---: | ---: | ---: | ---: |
| * | 0.22 | 900 | 250 | 2500 |

`*` is the default for departments without their own row.

Roster: `department, annual_salary` (+ `employee_id`, `role`, `start_date`), one row per current employee.
Role economics: `role, ramp_months, new_mrr_per_month_at_full, gross_margin_pct`, one row per revenue role;
`role` must match the hiring plan.

## Unit Economics: `revenue_by_customer.csv`, `cogs_by_product.csv`, `support_cost.csv`, `support_tickets.csv`, `sm_spend.csv`

| period | customer | segment | product | revenue |
| --- | --- | --- | --- | ---: |
| 2026-10 | C0001 | Enterprise | Core platform | 5400.00 |

`product` is optional. Cost of revenue: `period, product, amount`. Support cost: `period, amount`. Tickets:
`period, customer, tickets`. Sales and marketing spend: `period, segment, amount` (use segment `all` for spend
shared across segments; it is split by new customers). Product, segment and customer names must match across files.

## Contracts (`contracts.csv`): Expense

| vendor | monthly_amount | renewal_date | notice_days | note |
| --- | ---: | --- | ---: | --- |
| CloudCRM Inc. | 15000 | 2027-01-31 | 60 | Seat-based |

Required: `vendor, renewal_date`. The notice date is `renewal_date` less `notice_days` (0 if left out).
