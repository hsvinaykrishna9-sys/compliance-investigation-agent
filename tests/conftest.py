import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("EMBEDDINGS", "local")


@pytest.fixture(scope="session", autouse=True)
def seeded_db():
    """Make sure the synthetic DB exists before any test touches it."""
    from scripts.seed_db import DEFAULT_DB, seed

    if not DEFAULT_DB.exists():
        seed(DEFAULT_DB)
    yield
