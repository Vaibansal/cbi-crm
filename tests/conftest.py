import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from copilot import db  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    db.use_scratch("copilot_test")


@pytest.fixture()
def conn():
    """A connection whose writes are rolled back, so tests don't affect each other."""
    with db.connect() as connection:
        yield connection
        connection.rollback()
