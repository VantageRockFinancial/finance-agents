import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "sample-data" / "acme"


def load_agent(agent: str, script: str):
    """Import an agent script as a module (its scripts/ folder goes on sys.path)."""
    folder = ROOT / "agents" / agent / "scripts"
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
    spec = importlib.util.spec_from_file_location(f"{agent.replace('-', '_')}_{script[:-3]}", folder / script)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def sample():
    return SAMPLE


def s(name: str) -> str:
    return str(SAMPLE / name)
