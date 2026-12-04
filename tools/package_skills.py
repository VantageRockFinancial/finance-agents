"""Zip each agent folder into dist/<agent>.zip, ready to upload to Claude as a skill.

    python tools/package_skills.py
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from sync_shared import NEEDS, main as sync  # noqa: E402


def main() -> None:
    sync()
    dist = ROOT / "dist"
    dist.mkdir(exist_ok=True)
    for agent in NEEDS:
        src = ROOT / "agents" / agent
        out = dist / f"{agent}.zip"
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(src.rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts and "examples" not in f.parts:
                    z.write(f, Path(agent) / f.relative_to(src))
        print(f"{out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
