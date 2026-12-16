import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SAMPLE = ROOT / "data" / "sample"

from conciliador.loaders import load_invoices, load_statement  # noqa: E402
from conciliador.matching import reconcile  # noqa: E402


@pytest.fixture(scope="session")
def sample():
    tx = load_statement(SAMPLE / "extrato_novembro_2026.csv")
    inv = load_invoices(SAMPLE / "faturas.csv")
    return tx, inv, reconcile(tx, inv)
