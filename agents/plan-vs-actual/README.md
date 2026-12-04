# Plan vs. Actual Agent

> **Where did we miss plan, and was it timing, volume, price or cost?**

Compares year-to-date actuals with the budget line by line, splits each miss into timing (items you expect to land later), volume and price (where you give volumes) and cost or rate, and updates the full-year outlook from that split.

Part of the free, open-source [Vantage Rock finance agents](../../README.md). It runs on CSV or Excel exports from
any accounting system, on your own machine. Nothing is sent anywhere unless you use it inside Claude.

## Sample run

On the fictional sample company in [`sample-data/acme`](../../sample-data/acme):

**Lines compared:** 15 · **Revenue vs plan:** -0.7% · **Opex vs plan:** -0.9% · **Timing share of variance:** 5% · **Full-year EBITDA outlook vs plan:** -$62K

Full output: [`examples/pva/report.md`](examples/pva/report.md).

## Quick start

From the repository root, with Python 3.10+ and `pip install -r requirements.txt`:

```bash
python agents/plan-vs-actual/scripts/plan_vs_actual.py --actuals sample-data/acme/gl_balances.csv --budget sample-data/acme/budget.csv --volumes sample-data/acme/volumes.csv --timing sample-data/acme/timing_items.csv --out out/pva
```

Then open `report.md` in the output folder.

## Inputs

| Flag | Required | What it is | Sample file |
| --- | --- | --- | --- |
| `--actuals` | Yes | Monthly P&L balances: `period, account, category, amount` (+ `account_name`) | `gl_balances.csv` |
| `--budget` | Yes | Budget in the same layout, for the whole fiscal year | `budget.csv` |
| `--volumes` | No | Operating volumes: `period, account, plan_volume, actual_volume` (+ `metric`) | `volumes.csv` |
| `--timing` | No | Known timing items: `account, item` (+ `ytd_amount`, `monthly_amount`, `expected_period`) | `timing_items.csv` |

The exact layouts, with examples, are in [docs/data-formats.md](../../docs/data-formats.md). Add `--quiet` to stop
the report printing to the terminal; without `--out` nothing is written to disk.

## Options

- `--through`: Last month to include (default: the latest actual month)
- `--fy-start`: First month of the fiscal year, YYYY-MM (default: January of that year)
- `--min`: Smallest variance to list as material (default 10000)

## Outputs

- `report.md`: Year-to-date summary, EBITDA effect by cause, material lines, full-year outlook
- `lines.csv`: Every line with its split and outlook

Every report ends with a **review gate** that names who has to review it before it is used: here, the FP&A lead.

## Use it in Claude

This folder is a Claude skill (`SKILL.md` plus `scripts/`).

- **Claude apps (claude.ai, desktop):** zip this folder, or download `plan-vs-actual.zip` from the
  [latest release](../../../../releases/latest), and add it under Settings > Capabilities > Skills. Then attach your
  exports and ask, for example, "Where did we miss plan, and was it timing, volume, price or cost?"
- **Claude Code:** copy this folder into `~/.claude/skills/` or your project's `.claude/skills/`.

Claude maps your columns, runs the script, and writes the commentary from the script's numbers:

1. Turn the material lines into a short note for each department head: what missed, which cause, and what they could do about it.
2. Ask owners to confirm timing items. Anything unexplained needs volume data or an owner's answer; do not invent a cause.
3. Present with the review gate.

## Limits

- Timing only counts what you list in the timing file. The agent will not guess that a miss is timing.
- Timing comes off the top of a line's variance; volume and price (or rate) then share the rest in proportion to the monthly split. Where the two nearly cancel, the remainder is left as unexplained (revenue) or cost.
- The outlook carries the last three months' gap to plan forward, so a one-off in those months is carried too. Say so in the review if you know a gap has closed.
- Lines in the `other` category are in `lines.csv` but not in the report, which works to EBITDA.

## Want this running on your own numbers every month?

The agent is free. Connecting it to your ERP, bank and billing systems, setting it up on your chart of accounts,
and running it with a finance lead who reviews every output is what
[Vantage Rock Financial](https://www.vantagerockfinancial.com) does.
[Book a short call](https://www.vantagerockfinancial.com/#book).
