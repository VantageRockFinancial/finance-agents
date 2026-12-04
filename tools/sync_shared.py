"""Copy the shared modules in agents/_shared/ into each agent's scripts/ folder.

Each skill folder must work on its own (for example when uploaded to Claude as a
single skill), so the shared code is copied rather than imported from a parent.
Run this after editing anything in agents/_shared/. `--check` exits non-zero if
any copy is out of date (used by the tests).
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "agents" / "_shared"
NEEDS = {
    "flux-analysis": ["vrfa_common.py"],
    "rolling-forecast": ["vrfa_common.py", "vrfa_forecast.py"],
    "scenario-planning": ["vrfa_common.py", "vrfa_forecast.py"],
    "plan-vs-actual": ["vrfa_common.py"],
    "budget-reallocation": ["vrfa_common.py"],
    "headcount-planning": ["vrfa_common.py"],
    "unit-economics": ["vrfa_common.py"],
    "expense-analysis": ["vrfa_common.py"],
}
HEADER = "# GENERATED COPY of agents/_shared/{name}. Edit the original, then run tools/sync_shared.py.\n"


def expected(name: str) -> str:
    return HEADER.format(name=name) + (SHARED / name).read_text(encoding="utf-8")


def main() -> int:
    check = "--check" in sys.argv
    stale = []
    for agent, files in NEEDS.items():
        for name in files:
            dest = ROOT / "agents" / agent / "scripts" / name
            want = expected(name)
            have = dest.read_text(encoding="utf-8") if dest.exists() else None
            if have != want:
                stale.append(str(dest.relative_to(ROOT)))
                if not check:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(want, encoding="utf-8")
    if check and stale:
        print("Out of date:\n  " + "\n  ".join(stale))
        return 1
    print("Shared modules in sync." if not stale else f"Updated {len(stale)} file(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
