---
name: unit-economics
description: Unit economics and segment profitability. Allocates cost of revenue and support cost down to each customer, then reports contribution margin, CAC and CAC payback by segment, product margins after support, and loss-making customers, for the latest window against the one before. Use for customer, segment or product profitability, CAC payback, pricing and packaging reviews, or which segments carry the business.
---

# Unit Economics Agent

Answers: **Which customers, products and channels actually make money?**

Allocates cost of revenue by product and support cost by ticket volume down to each customer, then rolls up contribution margin, CAC and CAC payback by segment and margin by product, for the latest window and the one before it.

The numbers come from `scripts/unit_economics.py`, a deterministic Python script. Your job is to get the data into shape,
run the script, and write commentary from its output. Never calculate or adjust a figure yourself: if a number needs
to change, change an input and run the script again.

## Inputs

| Flag | Required | What it is |
| --- | --- | --- |
| `--revenue` | Yes | Revenue by customer and month: `period, customer, segment, revenue` (+ `product`) |
| `--cogs` | No | Cost of revenue by product: `period, product, amount` |
| `--support-cost` | No | Support cost per month: `period, amount` |
| `--tickets` | No | Support tickets: `period, customer, tickets`, to allocate support cost. Without it, support is allocated by revenue |
| `--sm-spend` | No | Sales and marketing spend: `period, segment, amount` (segment `all` for shared spend). Needed for CAC and payback |

Column names are matched without regard to case, spacing or punctuation. `period` is a month (`2026-10`, `Oct 2026`
or any date in the month). `category` is one of revenue, cogs, opex or other (aliases such as "cost of sales" and
"operating expenses" are understood). Amounts are positive for revenue and for costs. CSV and Excel (first sheet)
both work.

Options:

- `--through`: Last month to include (default: the latest month in the revenue file)
- `--window`: Months per window (default 6)
- `--target-margin`: Product margin target in percent (default 20)
- `--payback-alert`: Call out a payback that lengthened by this many months (default 3)

## Workflow

1. Find out what the user has. If a file does not match the layout above, write a short pandas step that maps its
   columns into it, save the result as CSV, and show the user the mapping before you use it. Ask when an account's
   category or a column's meaning is unclear; do not guess.
2. Check that Python has `pandas` and `openpyxl` (`pip install pandas openpyxl` if not).
3. Run the script from this skill's folder with the inputs you have:
   ```
   python scripts/unit_economics.py --revenue <file> --out <output folder>
   ```
   `python scripts/unit_economics.py --help` lists every flag. If the script stops with "Input problem", fix the input it
   names and run it again.
4. Read `report.md` in the output folder, then:
   1. Say which segments carry the business and which are being carried, from the share of contribution.
   2. Draft the pricing and packaging questions for the next review: low-margin products, support tiers, expensive acquisition.
   3. If the report has a line starting "Check:", raise it first: some cost could not be allocated.
   4. Present with the review gate.

## Outputs

- `report.md`: Segments, payback trend, products, loss-making customers
- `segments.csv`: Margin, CAC and payback by segment for the latest window
- `segments_prior_window.csv`: The same for the window before (only with `--sm-spend` and enough history)
- `products.csv`: Margin by product after support
- `customers.csv`: Revenue and contribution by customer

## Rules

- Every figure you write must appear in the report or the output CSVs. Quote, do not recompute.
- Keep the review gate at the end of the report: nothing is final until the CFO has reviewed it.
- Say plainly what the data could not answer, and which extra input would answer it.
- Contribution is revenue less allocated cost of revenue and support. CAC payback uses contribution margin, which is stricter than gross margin; say so if the user compares it with a benchmark.
- Segments with few new customers give unstable CAC and payback. Quote the new-customer count next to them.
