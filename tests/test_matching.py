"""Golden tests: each sample line was written to exercise one case."""

from collections import defaultdict

import pytest

from conciliador.matching import AUTO_THRESHOLD


def match_for(result, transactions, text):
    tx = next(t for t in transactions if text in t.description)
    return next((m for m in result.matches if m.transaction_id == tx.id), None)


@pytest.mark.parametrize(
    "description, invoices, status, kind",
    [
        ("MOAGEM RIBEIRO", ["FTA 2026/3381"], "auto", "full"),  # exact + reference
        ("REF FT 2026/118", ["FT 2026/118"], "auto", "full"),
        ("FT2026/191", ["FT 2026/119"], "auto", "full"),  # reference typo
        ("ENERGIA ATLANTICA", ["FAC 2026/91877"], "auto", "full"),
        ("513066543 CAFE", ["FT 2026/125"], "auto", "full"),  # NIF in description
        ("LACTICINIOS", ["FT M/4410"], "auto", "full"),  # unique candidate bonus
        ("1A PREST", ["FT 2026/120"], "review", "partial"),
        ("COLEGIO MONTE VERDE", ["FT 2026/121", "FT 2026/122"], "review", "multi"),
        ("HOTEL MIRADOURO LDA", None, "review", "fee_tolerance"),  # checked below
        ("GRANDE VALE", ["FS 0981/22871"], "review", "full"),  # only part of the name
    ],
)
def test_expected_proposals(sample, description, invoices, status, kind):
    tx, _, result = sample
    candidates = [t for t in tx if description in t.description]
    matches = [m for m in result.matches if m.transaction_id in {t.id for t in candidates}]
    m = next(m for m in matches if m.kind == kind)
    assert m.status == status
    if invoices:
        assert m.invoice_numbers == invoices


def test_fee_difference_goes_to_review(sample):
    _, _, result = sample
    fee = [m for m in result.matches if m.kind == "fee_tolerance"]
    assert len(fee) == 1 and fee[0].invoice_numbers == ["FT 2026/123"] and fee[0].status == "review"


def test_same_amount_twice_is_flagged_ambiguous(sample):
    _, _, result = sample
    telecom = [m for m in result.matches if m.invoice_numbers[0].startswith("FR 2026/")]
    assert len(telecom) == 2
    assert all("ambiguo" in m.flags and m.status == "review" for m in telecom)


def test_exceptions(sample):
    tx, _, result = sample
    by_cat = defaultdict(set)
    for e in result.exceptions:
        by_cat[e.category].add(e.ref)
    desc = {t.id: t.description for t in tx}
    missing = {desc[r] for r in by_cat["sem_fatura"]}
    assert any("CANALIZACOES" in d for d in missing)
    assert any("BYTEFIX" in d for d in missing)
    assert any("GRAFICA" in d for d in missing)  # 412,20 paid for a 421,20 invoice: not forced
    assert by_cat["fatura_em_aberto"] == {"FT 2026/120", "FT 2026/124", "FT G/2210"}
    assert len(by_cat["despesa_bancaria"]) == 2
    assert len(by_cat["recebimento_sem_fatura"]) == 1


def test_hint_for_digit_swap(sample):
    _, _, result = sample
    grafica = next(e for e in result.exceptions if e.category == "sem_fatura" and "GRAFICA" in e.detail)
    assert "FT G/2210" in grafica.detail and "9,00 €" in grafica.detail


def test_invariants(sample):
    tx, inv, result = sample
    # every bank line is used once: either in one match or in one exception
    used = [m.transaction_id for m in result.matches] + [e.ref for e in result.exceptions if e.ref.startswith("MOV-")]
    assert sorted(used) == sorted(t.id for t in tx)
    # no invoice receives more money than its total
    paid = defaultdict(float)
    totals = {i.number: i.total for i in inv}
    for m in result.matches:
        if len(m.invoice_numbers) == 1:
            paid[m.invoice_numbers[0]] += m.allocated
        else:
            for n in m.invoice_numbers:
                paid[n] += totals[n]
    assert all(paid[n] <= totals[n] + 0.005 for n in paid)
    assert all(m.score >= AUTO_THRESHOLD for m in result.matches if m.status == "auto")
