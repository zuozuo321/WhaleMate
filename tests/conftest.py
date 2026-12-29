import pytest

from database.store import Store

START = 1704067200


@pytest.fixture
def s(tmp_path):
    db = Store(tmp_path / "qa.sqlite", clock=lambda: START, mode="demo")
    yield db
    db.db.close()
