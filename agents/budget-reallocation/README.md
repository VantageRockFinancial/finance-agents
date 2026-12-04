# Budget Reallocation Agent

> **Where is budget sitting unused, and where would it earn more?**

Projects each operating expense line to the end of the period from commitments and recent run-rate, finds budget that will not be spent, finds lines returning well above plan, and proposes moves between them with the trade-off written out. It moves nothing: the output is a proposal for a decision.

Part of the free, open-source [Vantage Rock finance agents](../../README.md). It runs on CSV or Excel exports from
any accounting system, on your own machine. Nothing is sent anywhere unless you use it inside Claude.

## Sample run

On the fictional sample company in [`sample-data/acme`](../../sample-data/acme):

**Lines scanned:** 16 · **Likely unused budget:** $243K · **Projected overruns:** $208K · **Moves proposed:** 1 ($60K) · **EBITDA impact of moves:** $0 (spend-neutral)

Full output: [`examples/reallocation/report.md`](examples/reallocation/report.md).

## Quick start

From the repository root, with Python 3.10+ and `pip install -r requirements.txt`:

```bash
python agents/budget-reallocation/scripts/reallocate.py --actuals sample-data/acme/gl_balances.csv --budget sample-data/acme/budget.csv --commitments sample-data/acme/commitments.csv --performance sample-data/acme/performance.csv --out out/reallocation
```

Then open `report.md` in the output folder.

## Inputs

| Flag | Required | What it is | Sample file |
| --- | --- | --- | --- |
| `--actuals` | Yes | Monthly P&L balances: `period, account, category, amount` (+ `account_name`, `department`) | `gl_balances.csv` |
| `--budget` | Yes | Budget in the same layout, through the end of the window | `budget.csv` |
| `--commitments` | No | Committed spend not yet in actuals: `account, committed_remaining` (+ `department`) | `commitments.csv` |
| `--performance` | No | Return per line: `account, plan_return, actual_return` (+ `department`, `metric`, `max_additional_spend`). Needed to get moves | `performance.csv` |

The exact layouts, with examples, are in [docs/data-formats.md](../../docs/data-formats.md). Add `--quiet` to stop
the report printing to the terminal; without `--out` nothing is written to disk.

## Options

- `--start`, `--through`: Budget window, YYYY-MM (default: January to December of the latest actual month's year)
- `--min-unused`: Smallest unused amount, or overrun, worth listing (default 10000)
- `--min-uplift`: A receiving line must return at least this multiple of plan (default 1.5)

## Outputs

- `report.md`: Unused budget, lines heading over budget, returns, proposed moves
- `proposed_moves.csv`: One row per move with its trade-off
- `lines.csv`: Every line with its projection

Every report ends with a **review gate** that names who has to review it before it is used: here, the CFO.

## Use it in Claude

This folder is a Claude skill (`SKILL.md` plus `scripts/`).

- **Claude apps (claude.ai, desktop):** zip this folder, or download `budget-reallocation.zip` from the
  [latest release](../../../../releases/latest), and add it under Settings > Capabilities > Skills. Then attach your
  exports and ask, for example, "Where is budget sitting unused, and where would it earn more?"
- **Claude Code:** copy this folder into `~/.claude/skills/` or your project's `.claude/skills/`.

Claude maps your columns, runs the script, and writes the commentary from the script's numbers:

1. Check each donor line with its owner: nothing contracted, nothing planned that is not in the books.
2. Present the moves as a decision for the budget holder, with the trade-off, and with the alternative of releasing the budget to EBITDA.
3. Repeat any caution in the trade-off, for example a receiving line that is already heading over its own budget.
4. Never describe a move as done.

## Limits

- Only operating expense lines are scanned.
- Return figures come from your performance file. The agent does not measure marketing or sales returns itself.
- Expected spend is the larger of commitments and the last three months' run-rate, so a one-off in those months overstates a projected overrun.
- Payroll lines often show unused budget because of planned hires. Exclude them or check with the hiring plan before moving anything.

## Want this running on your own numbers every month?

The agent is free. Connecting it to your ERP, bank and billing systems, setting it up on your chart of accounts,
and running it with a finance lead who reviews every output is what
[Vantage Rock Financial](https://www.vantagerockfinancial.com) does.
[Book a short call](https://www.vantagerockfinancial.com/#book).
