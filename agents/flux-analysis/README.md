# Flux Analysis Agent

> **What changed in the P&L, why, and is it a problem?**

Compares a month with the prior month and with budget, flags every line that moved past your thresholds, finds the vendors and entries behind each move in GL detail, and carries forward reviewer corrections so next month's narrative starts where this month's review ended.

Part of the free, open-source [Vantage Rock finance agents](../../README.md). It runs on CSV or Excel exports from
any accounting system, on your own machine. Nothing is sent anywhere unless you use it inside Claude.

## Sample run

On the fictional sample company in [`sample-data/acme`](../../sample-data/acme):

**Lines flagged:** 4 · **With drivers found:** 4 / 4 · **Gross margin:** 73.6% (-3.7 pts) · **Reviewer corrections to apply:** 4

Full output: [`examples/flux/report.md`](examples/flux/report.md).

## Quick start

From the repository root, with Python 3.10+ and `pip install -r requirements.txt`:

```bash
python agents/flux-analysis/scripts/flux.py --balances sample-data/acme/gl_balances.csv --budget sample-data/acme/budget.csv --detail sample-data/acme/gl_detail.csv --notes sample-data/acme/notes.csv --out out/flux
```

Then open `report.md` in the output folder.

## Inputs

| Flag | Required | What it is | Sample file |
| --- | --- | --- | --- |
| `--balances` | Yes | Monthly P&L balances: `period, account, category, amount` (+ `account_name`, `department`). Needs the month and the month before it | `gl_balances.csv` |
| `--budget` | No | Budget in the same layout | `budget.csv` |
| `--detail` | No | GL detail lines: `period, account, amount` (+ `vendor`, `memo`, `department`) | `gl_detail.csv` |
| `--notes` | No | Past explanations and reviewer corrections: `account, note` (+ `period`, `type`) | `notes.csv` |

The exact layouts, with examples, are in [docs/data-formats.md](../../docs/data-formats.md). Add `--quiet` to stop
the report printing to the terminal; without `--out` nothing is written to disk.

## Options

- `--period`: Month to analyse (default: the latest month in the balances)
- `--pct`, `--abs`: Thresholds. A line is flagged when it differs from the prior month, or from budget, by at least both (default 5 and 10000)
- `--by-department`: Analyse each account by department instead of each account in total

## Outputs

- `report.md`: P&L summary, flagged lines with drivers and past notes, corrections to apply
- `flagged_lines.csv`: One row per flagged line, with an empty `explanation` column to fill
- `all_lines.csv`: Every line with its variances

Every report ends with a **review gate** that names who has to review it before it is used: here, the FP&A lead.

## Use it in Claude

This folder is a Claude skill (`SKILL.md` plus `scripts/`).

- **Claude apps (claude.ai, desktop):** zip this folder, or download `flux-analysis.zip` from the
  [latest release](../../../../releases/latest), and add it under Settings > Capabilities > Skills. Then attach your
  exports and ask, for example, "What changed in the P&L, why, and is it a problem?"
- **Claude Code:** copy this folder into `~/.claude/skills/` or your project's `.claude/skills/`.

Claude maps your columns, runs the script, and writes the commentary from the script's numbers:

1. Write one or two sentences per flagged line: what moved, why (only from the drivers and notes in the report), and whether it needs action.
2. Apply every reviewer correction the report lists, for example how a line should be described.
3. Fill the `explanation` column of `flagged_lines.csv` and present the narrative with the review gate.
4. After the reviewer edits the narrative, offer to add the edits to the notes file as `correction` rows (`period, account, type, note`) so next month starts from them.

## Limits

- Thresholds apply to each line, not to the total. Many small moves in one area can still add up, so read the P&L summary too.
- Drivers come from GL detail. Without a detail file the agent can say what moved but not why.
- Reviewer corrections are carried forward from the prior month only. Older notes appear under the line they belong to.

## Want this running on your own numbers every month?

The agent is free. Connecting it to your ERP, bank and billing systems, setting it up on your chart of accounts,
and running it with a finance lead who reviews every output is what
[Vantage Rock Financial](https://www.vantagerockfinancial.com) does.
[Book a short call](https://www.vantagerockfinancial.com/#book).
