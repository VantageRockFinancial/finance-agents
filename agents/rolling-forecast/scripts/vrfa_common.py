# GENERATED COPY of agents/_shared/vrfa_common.py. Edit the original, then run tools/sync_shared.py.
"""Shared helpers for the Vantage Rock finance agents.

This file is the single source of truth. tools/sync_shared.py copies it into each
agent's scripts/ folder so every skill folder works on its own (for example when
you upload one skill to Claude). Edit it here, then run the sync tool.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Iterable

import pandas as pd

VERSION = "0.1.0"

REVENUE = "revenue"
COGS = "cogs"
OPEX = "opex"
OTHER = "other"
CATEGORIES = (REVENUE, COGS, OPEX, OTHER)


class InputError(ValueError):
    """Raised when an input file is missing columns or has bad values."""


# --------------------------------------------------------------------------- loading

def _norm(col: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(col).strip().lower()).strip("_")


def load_table(path: str | Path, required: Iterable[str], optional: Iterable[str] = (),
               sheet: str | int | None = None, name: str | None = None) -> pd.DataFrame:
    """Load a CSV or Excel file, normalise column names, and check required columns.

    Column names are matched case-insensitively with spaces and punctuation folded to
    underscores, so "Account Name" matches account_name.
    """
    p = Path(path)
    label = name or p.name
    if not p.exists():
        raise InputError(f"{label}: file not found at {p}")
    if p.suffix.lower() in (".xlsx", ".xlsm", ".xls"):
        df = pd.read_excel(p, sheet_name=sheet if sheet is not None else 0)
    else:
        df = pd.read_csv(p)
    df.columns = [_norm(c) for c in df.columns]
    df = df.dropna(how="all")
    if "period" in required and "period" not in df.columns and "date" in df.columns:
        df["period"] = df["date"]
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise InputError(
            f"{label}: missing column(s) {', '.join(missing)}. "
            f"Found: {', '.join(df.columns)}. See docs/data-formats.md."
        )
    keep = [c for c in list(required) + list(optional) if c in df.columns]
    extra = [c for c in df.columns if c not in keep]
    df = df[keep + extra].copy()
    try:
        if "period" in df.columns:
            df["period"] = df["period"].map(to_period)
        if "category" in df.columns:
            df["category"] = df["category"].map(to_category)
    except InputError as e:
        raise InputError(f"{label}: {e}") from e
    for c in ("amount", "budget", "actual"):
        if c in df.columns:
            df[c] = to_number(df[c], f"{label}.{c}")
    for c in ("account", "department"):
        if c in df.columns:
            df[c] = as_text(df[c])
    return df.reset_index(drop=True)


def as_text(s: pd.Series) -> pd.Series:
    """Read codes such as account numbers as text: 4000 and 4000.0 both become '4000',
    blanks become ''."""
    return (s.map(lambda v: "" if pd.isna(v) else str(v).strip())
            .str.replace(r"^(-?\d+)\.0+$", r"\1", regex=True))


def to_number(s: pd.Series, label: str = "value", blank: float | None = 0.0) -> pd.Series:
    """Read a column as numbers. Accepts '$', thousands commas and (1,234) for negatives.
    Blank cells become `blank` (0 by default; pass None to keep them empty)."""
    if pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s):
        out = pd.to_numeric(s, errors="coerce").astype(float)
    else:
        text = s.map(lambda v: "" if pd.isna(v) else str(v))
        cleaned = (text.str.replace(r"[,$\s]", "", regex=True)
                   .str.replace(r"^\((.*)\)$", r"-\1", regex=True)
                   .str.replace(r"^-$", "", regex=True))
        out = pd.to_numeric(cleaned.where(cleaned != ""), errors="coerce").astype(float)
        bad = out.isna() & (cleaned != "")
        if bad.any():
            raise InputError(f"{label}: {int(bad.sum())} value(s) are not numbers, e.g. {s[bad].iloc[0]!r}")
    return out if blank is None else out.fillna(blank)


def to_dates(s: pd.Series, label: str = "date") -> pd.Series:
    """Read a column as dates; blanks stay blank, anything unreadable is an InputError."""
    try:
        return pd.to_datetime(s.replace("", pd.NA))
    except (ValueError, TypeError) as e:
        raise InputError(f"{label}: cannot read every value as a date ({e})") from e


def to_period(v) -> str:
    """Return a period as 'YYYY-MM' from a date, a 'YYYY-MM' string, or 'Mon YYYY'."""
    if pd.isna(v):
        raise InputError("period: blank value")
    if isinstance(v, (pd.Timestamp,)) or hasattr(v, "year"):
        return f"{v.year:04d}-{v.month:02d}"
    s = str(v).strip()
    m = re.fullmatch(r"(\d{4})[-/]?(\d{1,2})", s)
    if m and len(s) != 5:
        if not 1 <= int(m.group(2)) <= 12:
            raise InputError(f"period: {s!r} is not a valid month")
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    try:
        ts = pd.to_datetime(s)
    except (ValueError, TypeError, OverflowError) as e:
        raise InputError(f"period: cannot read {s!r} as a month (use YYYY-MM)") from e
    if pd.isna(ts):
        raise InputError("period: blank value")
    return f"{ts.year:04d}-{ts.month:02d}"


_CAT_ALIASES = {
    "revenue": REVENUE, "income": REVENUE, "sales": REVENUE,
    "cogs": COGS, "cost_of_sales": COGS, "cost_of_revenue": COGS, "cost_of_goods_sold": COGS,
    "opex": OPEX, "operating_expense": OPEX, "operating_expenses": OPEX, "expense": OPEX, "expenses": OPEX,
    "other": OTHER, "other_income_expense": OTHER, "below_the_line": OTHER,
}


def to_category(v) -> str:
    key = _norm(v)
    if key not in _CAT_ALIASES:
        raise InputError(f"category: {v!r} is not one of revenue, cogs, opex, other")
    return _CAT_ALIASES[key]


# --------------------------------------------------------------------------- periods

def add_months(period: str, n: int) -> str:
    y, m = map(int, period.split("-"))
    idx = y * 12 + (m - 1) + n
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def months_between(a: str, b: str) -> int:
    """Number of months from a to b (b - a)."""
    ya, ma = map(int, a.split("-"))
    yb, mb = map(int, b.split("-"))
    return (yb * 12 + mb) - (ya * 12 + ma)


def period_range(start: str, end: str) -> list[str]:
    return [add_months(start, i) for i in range(months_between(start, end) + 1)]


def latest_period(df: pd.DataFrame) -> str:
    if df.empty:
        raise InputError("no rows to read a period from")
    return max(df["period"])


def plural(n: int, word: str, plural_word: str | None = None) -> str:
    return f"{n} {word if n == 1 else (plural_word or word + 's')}"


# --------------------------------------------------------------------------- P&L helpers

def profit_sign(category: str) -> int:
    """Amounts are stored positive for revenue and for costs. This returns the sign
    each category carries in profit."""
    return 1 if category == REVENUE else -1


def pnl_summary(df: pd.DataFrame, value: str = "amount") -> dict[str, float]:
    by = df.groupby("category")[value].sum()
    rev = float(by.get(REVENUE, 0.0))
    cogs = float(by.get(COGS, 0.0))
    opex = float(by.get(OPEX, 0.0))
    gp = rev - cogs
    return {
        "revenue": rev,
        "cogs": cogs,
        "gross_profit": gp,
        "gross_margin_pct": (gp / rev * 100) if rev else 0.0,
        "opex": opex,
        "ebitda": gp - opex,
    }


# --------------------------------------------------------------------------- formatting

def money(x: float, short: bool = False, signed: bool = False) -> str:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "n/a"
    if abs(x) < 0.5:
        x = 0.0
    sign = "-" if x < 0 else ("+" if signed and x > 0 else "")
    a = abs(x)
    if short:
        if a >= 1_000_000:
            body = f"${a / 1_000_000:.1f}M"
        elif a >= 10_000:
            body = f"${a / 1_000:.0f}K"
        elif a >= 1_000:
            body = f"${a / 1_000:.1f}K"
        else:
            body = f"${a:,.0f}"
    else:
        body = f"${a:,.0f}"
    return sign + body


def pct(x: float, digits: int = 1, signed: bool = False) -> str:
    if x is None or pd.isna(x) or x in (float("inf"), float("-inf")):
        return "n/a"
    if round(x, digits) == 0:
        return f"{0:.{digits}f}%"
    return f"{x:+.{digits}f}%" if signed else f"{x:.{digits}f}%"


def md_table(df: pd.DataFrame, formats: dict | None = None, max_rows: int | None = None,
             labels: dict | None = None) -> str:
    """Render a DataFrame as a GitHub-flavoured Markdown table without extra packages.

    `formats` maps a column to a function that renders its values. `labels` maps a
    column to the heading shown in the report, so CSV outputs can keep plain column
    names while the report reads cleanly.
    """
    formats = formats or {}
    labels = labels or {}
    if max_rows is not None:
        df = df.head(max_rows)
    if df.empty:
        return "_None._"
    cols = list(df.columns)
    head = "| " + " | ".join(str(labels.get(c, c)) for c in cols) + " |"
    sep = "| " + " | ".join("---:" if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c])
                            else "---" for c in cols) + " |"
    rows = []
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            f = formats.get(c)
            if f is not None:
                cells.append(f(v))
            elif isinstance(v, float):
                cells.append(f"{v:,.2f}")
            else:
                cells.append("" if pd.isna(v) else str(v).replace("|", "/"))
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join([head, sep, *rows])


class Report:
    """A small Markdown report builder. Every agent ends with a review gate."""

    def __init__(self, title: str, agent: str):
        self.agent = agent
        self.parts: list[str] = [f"# {title}", ""]
        self.tables: dict[str, pd.DataFrame] = {}

    def line(self, text: str = "") -> "Report":
        self.parts.append(text)
        return self

    def h2(self, text: str) -> "Report":
        while self.parts and self.parts[-1] == "":
            self.parts.pop()
        self.parts += ["", f"## {text}", ""]
        return self

    def bullets(self, items: Iterable[str]) -> "Report":
        self.parts += [f"- {i}" for i in items]
        return self

    def table(self, df: pd.DataFrame, formats: dict | None = None, max_rows: int | None = None,
              labels: dict | None = None) -> "Report":
        if self.parts and self.parts[-1] != "":
            self.parts.append("")
        self.parts.append(md_table(df, formats, max_rows, labels))
        return self

    def tiles(self, tiles: dict[str, str]) -> "Report":
        self.parts.append(" · ".join(f"**{k}:** {v}" for k, v in tiles.items()))
        return self

    def attach(self, name: str, df: pd.DataFrame) -> "Report":
        self.tables[name] = df
        return self

    def gate(self, what: str, who: str) -> "Report":
        self.h2("Review gate")
        self.line(f"**{what}.** Nothing here should be published or acted on until the {who} has reviewed it.")
        self.line("")
        self.line(f"_Generated by {self.agent} v{VERSION}, part of the free Vantage Rock finance agents "
                  "(Apache 2.0). Figures are computed by the script; any narrative must be checked against them._")
        return self

    def text(self) -> str:
        return "\n".join(self.parts).rstrip() + "\n"

    def write(self, out_dir: str | Path | None) -> str:
        md = self.text()
        if out_dir:
            out = Path(out_dir)
            out.mkdir(parents=True, exist_ok=True)
            (out / "report.md").write_text(md, encoding="utf-8")
            for name, df in self.tables.items():
                df.round(4).to_csv(out / f"{name}.csv", index=False)
        return md


# --------------------------------------------------------------------------- CLI

def base_parser(description: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--out", help="Folder to write report.md and CSV outputs to.")
    p.add_argument("--quiet", action="store_true", help="Do not print the report to the terminal.")
    return p


def run_cli(main) -> None:
    """Run an agent's main(), turning input problems into a readable message."""
    try:
        main()
    except InputError as e:
        print(f"Input problem: {e}", file=sys.stderr)
        sys.exit(2)


def emit(report: Report, args) -> str:
    md = report.write(getattr(args, "out", None))
    if not getattr(args, "quiet", False):
        print(md)
    return md
