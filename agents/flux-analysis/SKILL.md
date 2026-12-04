---
name: flux-analysis
description: Month-end P&L flux (variance) analysis. Compares a month with the prior month and with budget, flags lines that moved past a percent and dollar threshold, finds the vendors and GL entries behind each move, and carries forward past reviewer corrections. Use when someone asks what changed in the P&L, wants flux or variance commentary, or needs month-end analytics from a trial balance or GL export.
---

# Flux Analysis Agent

Answers: **What changed in the P&L, why, and is it a problem?**

Compares a month with the prior month and with budget, flags every line that moved past your thresholds, finds the vendors and entries behind each move in GL detail, and carries forward reviewer corrections so next month's narrative starts where this month's review ended.

The numbers come from `scripts/flux.py`, a deterministic Python script. Your job is to get the data into shape,
run the script, and write commentary from its output. Never calculate or adjust a figure yourself: if a number needs
to change, change an input and run the script again.

## Inputs

| Flag | Required | What it is |
| --- | --- | --- |
| `--balances` | Yes | Monthly P&L balances: `period, account, category, amount` (+ `account_name`, `department`). Needs the month and the month before it |
| `--budget` | No | Budget in the same layout |
| `--detail` | No | GL detail lines: `period, account, amount` (+ `vendor`, `memo`, `department`) |
| `--notes` | No | Past explanations and reviewer corrections: `account, note` (+ `period`, `type`) |

Column names are matched without regard to case, spacing or punctuation. `period` is a month (`2026-10`, `Oct 2026`
or any date in the month). `category` is one of revenue, cogs, opex or other (aliases such as "cost of sales" and
"operating expenses" are understood). Amounts are positive for revenue and for costs. CSV and Excel (first sheet)
both work.

Options:

- `--period`: Month to analyse (default: the latest month in the balances)
- `--pct`, `--abs`: Thresholds. A line is flagged when it differs from the prior month, or from budget, by at least both (default 5 and 10000)
- `--by-department`: Analyse each account by department instead of each account in total

## Workflow

1. Find out what the user has. If a file does not match the layout above, write a short pandas step that maps its
   columns into it, save the result as CSV, and show the user the mapping before you use it. Ask when an account's
   category or a column's meaning is unclear; do not guess.
2. Check that Python has `pandas` and `openpyxl` (`pip install pandas openpyxl` if not).
3. Run the script from this skill's folder with the inputs you have:
   ```
   python scripts/flux.py --balances <file> --out <output folder>
   ```
   `python scripts/flux.py --help` lists every flag. If the script stops with "Input problem", fix the input it
   names and run it again.
4. Read `report.md` in the output folder, then:
   1. Write one or two sentences per flagged line: what moved, why (only from the drivers and notes in the report), and whether it needs action.
   2. Apply every reviewer correction the report lists, for example how a line should be described.
   3. Fill the `explanation` column of `flagged_lines.csv` and present the narrative with the review gate.
   4. After the reviewer edits the narrative, offer to add the edits to the notes file as `correction` rows (`period, account, type, note`) so next month starts from them.

## Outputs

- `report.md`: P&L summary, flagged lines with drivers and past notes, corrections to apply
- `flagged_lines.csv`: One row per flagged line, with an empty `explanation` column to fill
- `all_lines.csv`: Every line with its variances

## Rules

- Every figure you write must appear in the report or the output CSVs. Quote, do not recompute.
- Keep the review gate at the end of the report: nothing is final until the FP&A lead has reviewed it.
- Say plainly what the data could not answer, and which extra input would answer it.
- In the CSVs, `fav` and `unfav` describe the effect on profit: revenue up or cost down is favourable.
- Without `--detail` the script can say what moved but not why. Say so; do not guess a cause.
