from pathlib import Path

import pytest

from devvault.analyze import analyze_directory
from devvault.models import Graph

ROOT = Path(__file__).resolve().parents[1]
TINY_SHOP = ROOT / "examples" / "tiny_shop"


@pytest.fixture(scope="session")
def tiny_shop_path() -> Path:
    return TINY_SHOP


@pytest.fixture(scope="session")
def tiny_shop_graph(tiny_shop_path: Path) -> Graph:
    return analyze_directory(tiny_shop_path)
