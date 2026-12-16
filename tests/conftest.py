import pytest

from flightrec.config import Config
from flightrec.store import Store


@pytest.fixture
def config(tmp_path) -> Config:
    return Config(db_path=tmp_path / "flightrec.db")


@pytest.fixture
def store(config) -> Store:
    return Store(config.db_path)
