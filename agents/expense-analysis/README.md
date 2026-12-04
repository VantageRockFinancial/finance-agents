# Expense Agent

> **Which costs are trending up, and which ones need my attention?**

Compares every cost line with its recent average, finds the vendors behind each movement in GL detail, separates one-offs from run-rate changes, checks contract notice dates coming up, and ranks the result by what needs a decision, not by size.

Part of the free, open-source [Vantage Rock finance agents](../../README.md). It runs on CSV or Excel exports from
any accounting system, on your own machine. Nothing is sent anywhere unless you use it inside Claude.

## Sample run

On the fictional sample company in [`sample-data/acme`](../../sample-data/acme):

**Cost lines:** 13 · **Lines moved:** 3 · **Need a decision:** 5 · **Explained:** 3 / 3 · **Run-rate change (annualised):** +$455K

Full output: [`examples/expenses/report.md`](examples/expenses/report.md).

## Quick start

From the repository root, with Python 3.10+ and `pip install -r requirements.txt`:

```bash
python agents/expense-analysis/scripts/expenses.py --detail sample-data/acme/gl_detail.csv --contracts sample-data/acme/contracts.csv --out out/expenses
```

Then open `report.md` in the output folder.

## Inputs

| Flag | Required | What it is | Sample file |
| --- | --- | --- | --- |
| `--detail` | Yes | GL detail lines: `period, account, amount` (+ `account_name`, `category`, `vendor`, `memo`). A `date` column can stand in for `period`. Needs the month and at least one month before it | `gl_detail.csv` |
| `--contracts` | No | Vendor contracts: `vendor, renewal_date` (+ `monthly_amount`, `notice_days`, `note`) | `contracts.csv` |

The exact layouts, with examples, are in [docs/data-formats.md](../../docs/data-formats.md). Add `--quiet` to stop
the report printing to the terminal; without `--out` nothing is written to disk.

## Options

- `--period`: Month to review (default: the latest month in the detail)
- `--lookback`: Months in the comparison average (default 6, or as many as the file covers)
- `--pct`, `--abs`: Thresholds. A line moves when it differs from its average by at least both (default 10 and 5000)
- `--decision-threshold`: Annualised run-rate change that needs a decision (default 50000)
- `--renewal-window`: Days ahead to look for contract notice dates (default 60)

## Outputs

- `report.md`: Ranked movements, notice dates coming up, all cost lines
- `movements.csv`: Lines that moved, with drivers, one-off and run-rate split, annualised impact
- `cost_lines.csv`: Every cost line against its average
- `renewals.csv`: Contracts with a notice date in the window (only when there are any)

Every report ends with a **review gate** that names who has to review it before it is used: here, the CFO.

## Use it in Claude

This folder is a Claude skill (`SKILL.md` plus `scripts/`).

- **Claude apps (claude.ai, desktop):** zip this folder, or download `expense-analysis.zip` from the
  [latest release](../../../../releases/latest), and add it under Settings > Capabilities > Skills. Then attach your
  exports and ask, for example, "Which costs are trending up, and which ones need my attention?"
- **Claude Code:** copy this folder into `~/.claude/skills/` or your project's `.claude/skills/`.

Claude maps your columns, runs the script, and writes the commentary from the script's numbers:

1. For each decision, write the question for its owner in one line, with the annual amount at stake.
2. Ask owners to confirm that one-offs really are one-off.
3. Present with the review gate.

## Limits

- One-offs are recognised from memo words (one-off, one-time, non-recurring, annual, setup, migration). Add those words to memos, or tell Claude which entries are one-off.
- Everything in a line's change that is not marked one-off counts as run-rate, including a new vendor, until someone says otherwise.
- A run-rate change is annualised by multiplying one month by twelve. A busy month for a volume-driven cost will look large; check it against revenue.
- Notice dates are counted from the end of the month under review.

## Want this running on your own numbers every month?

The agent is free. Connecting it to your ERP, bank and billing systems, setting it up on your chart of accounts,
and running it with a finance lead who reviews every output is what
[Vantage Rock Financial](https://www.vantagerockfinancial.com) does.
[Book a short call](https://www.vantagerockfinancial.com/#book).
