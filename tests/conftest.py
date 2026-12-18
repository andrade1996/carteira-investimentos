import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(autouse=True)
def pasta_dados_temporaria(tmp_path, monkeypatch):
    monkeypatch.setenv("CARTEIRA_DADOS", str(tmp_path / "dados"))
    yield tmp_path / "dados"
