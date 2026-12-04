# Vantage Rock finance agents

**Free, open-source FP&A agents for finance teams.** Each one answers a question a CFO asks every month, runs on CSV
or Excel exports from any accounting system, and ends with a review gate that names who has to review the output
before anything is used.

Each agent is a [Claude skill](https://docs.claude.com/en/docs/agents-and-tools/agent-skills/overview) backed by a
deterministic Python script. The script does the math, so the numbers are the same on every run and can be audited
line by line. Claude does the rest: it maps your export into the right layout, runs the script, and writes the
commentary from the script's numbers. You can also run every script on its own, with no AI at all.

Release 1 is the **FP&A and planning** team: eight agents. Close and control, cash and treasury, and reporting
agents will follow.

## The agents

| Agent | Answers | On the sample company |
| --- | --- | --- |
| [Flux Analysis Agent](agents/flux-analysis) | What changed in the P&L, why, and is it a problem? | 4 lines flagged, gross margin down 3.7 pts on a services-heavy month, a $41K one-off migration traced to its vendor, 4 reviewer corrections carried forward |
| [Rolling Forecast Agent](agents/rolling-forecast) | Is the forecast built on this week's numbers, and what moved since the last version? | EBITDA $146K below the last version, bridged step by step; flags that gross margin and the opex run-rate were recalculated from recent months that may hold a one-off |
| [Scenario Agent](agents/scenario-planning) | What happens to cash and covenants if the biggest assumptions go the wrong way? | 4 cases side by side; net leverage peaks at 2.0x against a 3.0x covenant in the downside (headroom 1.5x), no cash-floor or covenant breach |
| [Plan vs. Actual Agent](agents/plan-vs-actual) | Where did we miss plan, and was it timing, volume, price or cost? | Revenue 0.7% under plan year to date, split into timing, volume and price; full-year EBITDA outlook $62K under plan |
| [Budget Reallocation Agent](agents/budget-reallocation) | Where is budget sitting unused, and where would it earn more? | $243K of budget unlikely to be spent and $208K of projected overruns; proposes moving $60K from events to paid search ($2.40 of pipeline per $1 against a plan of $1.10) |
| [Headcount Planning Agent](agents/headcount-planning) | What does the hiring plan really cost, and what if start dates slip? | 4 of 9 open roles slipping ($45K less spend this year), 6-month payback on new account executives, and a $9.2K/month payroll gap against the roster |
| [Unit Economics Agent](agents/unit-economics) | Which customers, products and channels actually make money? | Margin and CAC payback for 4 segments; 2 products below a 20% margin once support is counted |
| [Expense Agent](agents/expense-analysis) | Which costs are trending up, and which ones need my attention? | 3 cost lines moved, a $41K one-off kept apart from run-rate changes, 5 decisions including 3 contract notice dates |

The sample company, Acme Cloud Co., is fictional. Its data in [`sample-data/acme`](sample-data/acme) has a few
stories planted in it (a services-heavy month, a one-off systems migration, new software seats, two renewals that
slipped, an under-spent events budget) so you can see what each agent finds. The findings above are taken from the
committed example reports.

## Try it in two minutes

```bash
git clone https://github.com/VantageRockFinancial/finance-agents.git
cd finance-agents
pip install -r requirements.txt
python agents/flux-analysis/scripts/flux.py \
  --balances sample-data/acme/gl_balances.csv --budget sample-data/acme/budget.csv \
  --detail sample-data/acme/gl_detail.csv --notes sample-data/acme/notes.csv --out out/flux
```

You need Python 3.10 or later. The report prints to the terminal and is saved, with its CSV outputs, in the `--out`
folder. Each agent's README has its own quick start, inputs, options and limits. Example output for every agent is
committed under `agents/<agent>/examples/`.

## Use them in Claude

- **Claude apps (claude.ai, desktop):** download an agent's zip from the [latest release](../../releases/latest), or
  build the zips yourself with `python tools/package_skills.py`, and add it under Settings > Capabilities > Skills.
  Attach your exports and ask the agent's question.
- **Claude Code:** copy the agent folders into `~/.claude/skills/` or your project's `.claude/skills/`.

Each agent folder works on its own: it carries its own copy of the shared code.

## Your data

Export from your ERP or accounting system (QuickBooks, Xero, NetSuite, Sage Intacct and so on) as CSV or Excel. The
layouts are in [docs/data-formats.md](docs/data-formats.md). Amounts are positive for revenue and for costs, and
periods are months. The scripts run on your machine and make no network calls. Data leaves your machine only if you
use an agent inside an AI tool, under that tool's terms.

## How it fits together

```
agents/
  _shared/            shared code (copied into each agent by tools/sync_shared.py)
  flux-analysis/      SKILL.md, README.md, scripts/, examples/
  rolling-forecast/   ...one folder per agent
sample-data/acme/     fictional company used in examples and tests
docs/                 data formats
tools/                sample-data generator, shared-code sync, skill packaging
tests/                pytest suite
```

Several agents feed each other. Headcount Planning writes `new_hire_cost.csv`, which the Rolling Forecast and
Scenario agents read. Scenario runs on the same driver model as the forecast. Flux Analysis and Expense findings tell
you when a forecast driver calculated from recent actuals is carrying a one-off.

## Free to use, and help if you want it

Everything here is free under the [Apache License 2.0](LICENSE): use it, change it, run it for clients. Please keep the
[NOTICE](NOTICE) file with copies.

The agents are the easy part. The work is getting them onto your chart of accounts, connected to your ERP, bank,
billing and payroll, running on a schedule, and reviewed every month by someone who knows what the numbers mean.
That is what [Vantage Rock Financial](https://www.vantagerockfinancial.com) does, as a fractional CFO team.
[Book a short call](https://www.vantagerockfinancial.com/#book).

## Contributing

Issues and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md). Never commit real company data.
