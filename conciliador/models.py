"""Plain data classes shared by the engine, the database layer and the UI."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date


@dataclass(frozen=True)
class Transaction:
    """One bank statement line. ``amount`` > 0 is money in, < 0 money out."""

    id: str
    date: date
    description: str
    amount: float


@dataclass(frozen=True)
class Invoice:
    """An invoice issued (``emitida``, a sale) or received (``recebida``, a purchase)."""

    number: str
    kind: str  # "emitida" | "recebida"
    issue_date: date
    due_date: date
    counterparty: str
    counterparty_nif: str
    total: float

    @property
    def expected_sign(self) -> int:
        """Sales are paid into the account (+), purchases are paid out (-)."""
        return 1 if self.kind == "emitida" else -1


@dataclass
class Evidence:
    """Score breakdown for one transaction/invoice pair, with human-readable reasons."""

    amount: float = 0.0
    reference: float = 0.0
    party: float = 0.0
    date: float = 0.0
    reasons: list[str] = field(default_factory=list)
    flags: list[str] = field(default_factory=list)

    WEIGHTS = {"amount": 40, "reference": 30, "party": 20, "date": 10}

    @property
    def score(self) -> int:
        w = self.WEIGHTS
        raw = (
            self.amount * w["amount"]
            + self.reference * w["reference"]
            + self.party * w["party"]
            + self.date * w["date"]
        )
        return int(round(raw))


@dataclass
class Match:
    """A proposed reconciliation: one transaction ↔ one or more invoices."""

    transaction_id: str
    invoice_numbers: list[str]
    score: int
    status: str  # auto | review
    kind: str  # full | partial | multi | fee_tolerance
    reasons: list[str]
    flags: list[str]
    allocated: float


@dataclass
class Exception_:
    """A line that needs action outside matching (missing invoice, open invoice, bank fee)."""

    ref: str
    category: str  # sem_fatura | recebimento_sem_fatura | fatura_em_aberto | despesa_bancaria
    amount: float
    detail: str
