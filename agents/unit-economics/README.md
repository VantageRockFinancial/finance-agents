# Unit Economics Agent

> **Which customers, products and channels actually make money?**

Allocates cost of revenue by product and support cost by ticket volume down to each customer, then rolls up contribution margin, CAC and CAC payback by segment and margin by product, for the latest window and the one before it.

Part of the free, open-source [Vantage Rock finance agents](../../README.md). It runs on CSV or Excel exports from
any accounting system, on your own machine. Nothing is sent anywhere unless you use it inside Claude.

## Sample run

On the fictional sample company in [`sample-data/acme`](../../sample-data/acme):

**Segments:** 4 · **Best margin:** Mid-market 68% · **Products below 20%:** 2 · **Customers:** 450

Full output: [`examples/unit-economics/report.md`](examples/unit-economics/report.md).

## Quick start

From the repository root, with Python 3.10+ and `pip install -r requirements.txt`:

```bash
python agents/unit-economics/scripts/unit_economics.py --revenue sample-data/acme/revenue_by_customer.csv --cogs sample-data/acme/cogs_by_product.csv --support-cost sample-data/acme/support_cost.csv --tickets sample-data/acme/support_tickets.csv --sm-spend sample-data/acme/sm_spend.csv --out out/unit-economics
```

Then open `report.md` in the output folder.

## Inputs

| Flag | Required | What it is | Sample file |
| --- | --- | --- | --- |
| `--revenue` | Yes | Revenue by customer and month: `period, customer, segment, revenue` (+ `product`) | `revenue_by_customer.csv` |
| `--cogs` | No | Cost of revenue by product: `period, product, amount` | `cogs_by_product.csv` |
| `--support-cost` | No | Support cost per month: `period, amount` | `support_cost.csv` |
| `--tickets` | No | Support tickets: `period, customer, tickets`, to allocate support cost. Without it, support is allocated by revenue | `support_tickets.csv` |
| `--sm-spend` | No | Sales and marketing spend: `period, segment, amount` (segment `all` for shared spend). Needed for CAC and payback | `sm_spend.csv` |

The exact layouts, with examples, are in [docs/data-formats.md](../../docs/data-formats.md). Add `--quiet` to stop
the report printing to the terminal; without `--out` nothing is written to disk.

## Options

- `--through`: Last month to include (default: the latest month in the revenue file)
- `--window`: Months per window (default 6)
- `--target-margin`: Product margin target in percent (default 20)
- `--payback-alert`: Call out a payback that lengthened by this many months (default 3)

## Outputs

- `report.md`: Segments, payback trend, products, loss-making customers
- `segments.csv`: Margin, CAC and payback by segment for the latest window
- `segments_prior_window.csv`: The same for the window before (only with `--sm-spend` and enough history)
- `products.csv`: Margin by product after support
- `customers.csv`: Revenue and contribution by customer

Every report ends with a **review gate** that names who has to review it before it is used: here, the CFO.

## Use it in Claude

This folder is a Claude skill (`SKILL.md` plus `scripts/`).

- **Claude apps (claude.ai, desktop):** zip this folder, or download `unit-economics.zip` from the
  [latest release](../../../../releases/latest), and add it under Settings > Capabilities > Skills. Then attach your
  exports and ask, for example, "Which customers, products and channels actually make money?"
- **Claude Code:** copy this folder into `~/.claude/skills/` or your project's `.claude/skills/`.

Claude maps your columns, runs the script, and writes the commentary from the script's numbers:

1. Say which segments carry the business and which are being carried, from the share of contribution.
2. Draft the pricing and packaging questions for the next review: low-margin products, support tiers, expensive acquisition.
3. If the report has a line starting "Check:", raise it first: some cost could not be allocated.
4. Present with the review gate.

## Limits

- New customers are those whose first revenue month falls in the window. Customers already present in the first month of your data count as existing.
- Allocations are only as good as the keys. If tickets are not a fair proxy for support effort, leave out `--tickets` and support is allocated by revenue.
- CAC is spend in the window over new customers in the window, with no lag between spend and signing.
- Payback uses contribution margin (after support), so it reads longer than a gross-margin payback.

## Want this running on your own numbers every month?

The agent is free. Connecting it to your ERP, bank and billing systems, setting it up on your chart of accounts,
and running it with a finance lead who reviews every output is what
[Vantage Rock Financial](https://www.vantagerockfinancial.com) does.
[Book a short call](https://www.vantagerockfinancial.com/#book).
