"""Explainable matching between bank transactions and invoices.

Every candidate pair gets four sub-scores between 0 and 1:

* **amount**    (40 pts) exact value, small difference (bank fee) or partial payment
* **reference** (30 pts) the invoice number appears in the bank description, exactly or with a typo
* **party**     (20 pts) the counterparty's NIF or name appears in the description
* **date**      (10 pts) payment date is plausible for the invoice date and due date

The weighted total (0-100) decides the status:

* ``>= AUTO_THRESHOLD``   reconciled automatically
* ``>= REVIEW_THRESHOLD`` proposed, but the accountant must approve it
* below that              no match: the line becomes an exception (missing invoice, open invoice...)

Each sub-score writes a sentence in ``Evidence.reasons`` so the accountant
always sees *why* a pair was proposed.
"""

from __future__ import annotations

import itertools
import re
import unicodedata
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from .models import Evidence, Exception_, Invoice, Match, Transaction
from .nif import find_nifs

AUTO_THRESHOLD = 85
REVIEW_THRESHOLD = 50
MIN_CANDIDATE = 40
AMBIGUITY_MARGIN = 5
UNIQUE_BONUS = 15
FEE_TOLERANCE_EUR = 2.50

LEGAL_SUFFIXES = {"LDA", "LIMITADA", "SA", "S", "A", "UNIPESSOAL", "SOCIEDADE", "DE", "DA", "DO", "DOS", "DAS", "E", "O"}
BANK_FEE_PATTERNS = re.compile(
    r"\b(COMISSAO|COMISS|IMPOSTO DO SELO|IMPOSTO SELO|IMP SELO|JUROS DEVEDORES|MANUTENCAO DE CONTA|MANUT CONTA)\b"
)


# --------------------------------------------------------------------------- text helpers
def normalize(text: str) -> str:
    """Upper-case, strip accents and punctuation: 'Ação, Lda.' -> 'ACAO LDA'."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", text.upper()).split())


def compact(text: str) -> str:
    return normalize(text).replace(" ", "")


def name_tokens(name: str) -> list[str]:
    return [t for t in normalize(name).split() if t not in LEGAL_SUFFIXES and len(t) >= 3]


def eur(value: float) -> str:
    """Format as Portuguese euros: 1234.5 -> '1 234,50 €'."""
    s = f"{abs(value):,.2f}".replace(",", " ").replace(".", ",")
    return f"{'-' if value < 0 else ''}{s} €"


# --------------------------------------------------------------------------- sub-scores
def score_amount(tx: Transaction, open_balance: float, ev: Evidence) -> str | None:
    """Return the match kind ('full', 'fee_tolerance', 'partial') or None."""
    paid = abs(tx.amount)
    diff = round(open_balance - paid, 2)
    if abs(diff) <= 0.005:
        ev.amount = 1.0
        ev.reasons.append(f"Valor exato ({eur(paid)})")
        return "full"
    if 0 < diff <= max(FEE_TOLERANCE_EUR, open_balance * 0.005):
        ev.amount = 0.75
        ev.reasons.append(f"Valor quase igual: faltam {eur(diff)} (provável comissão ou arredondamento)")
        ev.flags.append("diferenca_valor")
        return "fee_tolerance"
    if 0.05 * open_balance <= paid < 0.95 * open_balance:
        ev.amount = 0.35
        ev.reasons.append(f"Pagamento parcial: {eur(paid)} de {eur(open_balance)}")
        ev.flags.append("parcial")
        return "partial"
    return None


def score_reference(tx: Transaction, inv: Invoice, ev: Evidence) -> None:
    ref = compact(inv.number)
    desc = compact(tx.description)
    if ref and ref in desc:
        ev.reference = 1.0
        ev.reasons.append(f"Referência {inv.number} encontrada na descrição")
        return
    similarity = fuzz.partial_ratio(ref, desc)
    if similarity >= 88:
        ev.reference = 0.6
        ev.reasons.append(f"Referência parecida com {inv.number} ({similarity:.0f}% igual, possível erro de digitação)")
        ev.flags.append("referencia_aproximada")


def score_party(tx: Transaction, inv: Invoice, ev: Evidence) -> None:
    if inv.counterparty_nif and inv.counterparty_nif in find_nifs(tx.description):
        ev.party = 1.0
        ev.reasons.append(f"NIF {inv.counterparty_nif} de {inv.counterparty} na descrição")
        return
    wanted = name_tokens(inv.counterparty)
    if not wanted:
        return
    desc_tokens = normalize(tx.description).split()
    found = [
        w for w in wanted
        if any(fuzz.ratio(w, t) >= 85 or (len(t) >= 4 and w.startswith(t)) for t in desc_tokens)
    ]
    if found:
        ev.party = len(found) / len(wanted)
        ev.reasons.append(f"Nome {inv.counterparty}: {len(found)} de {len(wanted)} palavras na descrição")


def score_date(tx: Transaction, inv: Invoice, ev: Evidence) -> None:
    delta = (tx.date - inv.issue_date).days
    late = (tx.date - inv.due_date).days
    if delta < -7 or delta > 120:
        ev.reasons.append(f"Data pouco provável ({delta:+d} dias face à fatura)")
        return
    if delta < 0:
        ev.date = 0.6
        ev.reasons.append(f"Pago {-delta} dias antes da data da fatura")
    elif late <= 5:
        ev.date = 1.0
        ev.reasons.append(f"Pago {delta} dias após a fatura, dentro do prazo")
    else:
        ev.date = max(0.2, 1 - late / 60)
        ev.reasons.append(f"Pago {late} dias depois do vencimento")


def score_pair(tx: Transaction, inv: Invoice, open_balance: float | None = None) -> tuple[Evidence, str | None]:
    """Score one transaction against one invoice. Returns (evidence, kind)."""
    ev = Evidence()
    if (tx.amount > 0) != (inv.expected_sign > 0):
        return ev, None
    kind = score_amount(tx, inv.total if open_balance is None else open_balance, ev)
    score_reference(tx, inv, ev)
    score_party(tx, inv, ev)
    score_date(tx, inv, ev)
    return ev, kind


# --------------------------------------------------------------------------- reconciliation
@dataclass
class ReconciliationResult:
    transactions: list[Transaction]
    invoices: list[Invoice]
    matches: list[Match] = field(default_factory=list)
    exceptions: list[Exception_] = field(default_factory=list)

    def summary(self) -> dict[str, int]:
        s = {"movimentos": len(self.transactions), "faturas": len(self.invoices)}
        s["conciliados_auto"] = sum(m.status == "auto" for m in self.matches)
        s["para_rever"] = sum(m.status == "review" for m in self.matches)
        for e in self.exceptions:
            s[e.category] = s.get(e.category, 0) + 1
        return s


def _status(score: int, kind: str, ambiguous: bool) -> str:
    if ambiguous or kind in ("partial", "fee_tolerance", "multi"):
        return "review"
    return "auto" if score >= AUTO_THRESHOLD else "review"


def reconcile(transactions: list[Transaction], invoices: list[Invoice]) -> ReconciliationResult:
    result = ReconciliationResult(transactions, invoices)
    balance = {i.number: i.total for i in invoices}
    matched_tx: set[str] = set()

    # 1. bank fees and taxes never have an invoice
    matchable = []
    for tx in transactions:
        if tx.amount < 0 and BANK_FEE_PATTERNS.search(normalize(tx.description)):
            result.exceptions.append(Exception_(tx.id, "despesa_bancaria", tx.amount, tx.description))
            matched_tx.add(tx.id)
        else:
            matchable.append(tx)

    # 2. score every plausible pair
    pairs = []
    for tx in matchable:
        for inv in invoices:
            ev, kind = score_pair(tx, inv)
            if kind and ev.score >= MIN_CANDIDATE:
                pairs.append((ev.score, -abs((tx.date - inv.issue_date).days), tx, inv, ev, kind))
    pairs.sort(key=lambda p: (p[0], p[1]), reverse=True)

    def rivals(tx: Transaction, inv: Invoice, score: int) -> list[str]:
        """Other pairs, for the same line or the same invoice, that score almost as high."""
        out = []
        for s, _, t2, i2, _, _ in pairs:
            if (t2.id == tx.id) != (i2.number == inv.number) and s >= score - AMBIGUITY_MARGIN:
                out.append(i2.number if t2.id == tx.id else f"movimento de {t2.date:%d/%m} ({eur(t2.amount)})")
        return out

    # 3. greedy one-to-one assignment, best pairs first
    for score, _, tx, inv, ev, kind in pairs:
        if tx.id in matched_tx or balance[inv.number] <= 0.005:
            continue
        if kind in ("full", "fee_tolerance") and abs(balance[inv.number] - inv.total) > 0.005:
            # invoice already partly paid: rescore against what is still open
            ev, kind = score_pair(tx, inv, balance[inv.number])
            if not kind or ev.score < REVIEW_THRESHOLD:
                continue
            score = ev.score
        if score < REVIEW_THRESHOLD:
            continue
        others = rivals(tx, inv, score)
        if others:
            ev.flags.append("ambiguo")
            ev.reasons.append("Atenção: há outra correspondência com pontuação semelhante (" + ", ".join(others[:3]) + ")")
        elif kind == "full" and ev.amount == 1.0 and ev.party >= 0.99 and ev.date >= 0.6 and score < AUTO_THRESHOLD:
            # exact amount, counterparty clearly identified, and nothing else competes
            score = min(100, score + UNIQUE_BONUS)
            ev.reasons.append(f"Único candidato: nenhuma outra fatura em aberto desta entidade com este valor (+{UNIQUE_BONUS})")
        allocated = balance[inv.number] if kind == "fee_tolerance" else abs(tx.amount)
        balance[inv.number] = round(balance[inv.number] - allocated, 2)
        matched_tx.add(tx.id)
        result.matches.append(
            Match(tx.id, [inv.number], score, _status(score, kind, bool(others)), kind, ev.reasons, ev.flags, allocated)
        )

    # 4. one payment covering several invoices of the same counterparty
    for tx in matchable:
        if tx.id in matched_tx:
            continue
        open_same_side = []
        for inv in invoices:
            if abs(balance[inv.number] - inv.total) > 0.005 or (tx.amount > 0) != (inv.expected_sign > 0):
                continue
            ev = Evidence()
            score_party(tx, inv, ev)
            if ev.party >= 0.5:
                open_same_side.append(inv)
        best = None
        for size in (2, 3):
            for combo in itertools.combinations(open_same_side, size):
                if abs(sum(i.total for i in combo) - abs(tx.amount)) <= 0.005:
                    best = combo
                    break
            if best:
                break
        if not best:
            continue
        evs = [Evidence() for _ in best]
        for ev, inv in zip(evs, best):
            score_reference(tx, inv, ev)
            score_party(tx, inv, ev)
            score_date(tx, inv, ev)
        ev = Evidence(
            amount=1.0,
            reference=sum(e.reference for e in evs) / len(evs),
            party=min(e.party for e in evs),
            date=min(e.date for e in evs),
        )
        numbers = [i.number for i in best]
        ev.reasons.append(f"Soma de {len(best)} faturas = {eur(abs(tx.amount))} ({' + '.join(eur(i.total) for i in best)})")
        for e in evs:
            ev.reasons.extend(r for r in e.reasons if r not in ev.reasons)
        for inv in best:
            balance[inv.number] = 0.0
        matched_tx.add(tx.id)
        result.matches.append(Match(tx.id, numbers, ev.score, "review", "multi", ev.reasons, ["varias_faturas"], abs(tx.amount)))

    # 5. whatever is left becomes an exception for the accountant
    for tx in matchable:
        if tx.id not in matched_tx:
            cat = "sem_fatura" if tx.amount < 0 else "recebimento_sem_fatura"
            detail = tx.description
            for inv in invoices:
                ev = Evidence()
                score_party(tx, inv, ev)
                if balance[inv.number] > 0.005 and ev.party >= 0.5 and (tx.amount > 0) == (inv.expected_sign > 0):
                    gap = abs(balance[inv.number] - abs(tx.amount))
                    detail += f" · Pista: {inv.number} de {inv.counterparty} está em aberto ({eur(balance[inv.number])}, diferença de {eur(gap)})"
                    break
            result.exceptions.append(Exception_(tx.id, cat, tx.amount, detail))
    for inv in invoices:
        if balance[inv.number] > 0.005:
            paid = inv.total - balance[inv.number]
            detail = f"{inv.counterparty} · {inv.kind} · vence {inv.due_date:%d/%m/%Y}"
            if paid > 0.005:
                detail += f" · pago parcialmente ({eur(paid)}), em falta {eur(balance[inv.number])}"
            result.exceptions.append(Exception_(inv.number, "fatura_em_aberto", balance[inv.number], detail))

    result.matches.sort(key=lambda m: m.transaction_id)
    return result
