"""Generate the fictitious sample data in data/sample/.

All companies, people and NIFs are invented. NIFs are built with a valid
check digit so the NIF validator can be exercised, but they do not belong
to real entities on purpose (random 8-digit bodies).

Every line is a deliberate test case; see the ``case`` comments.
"""

from __future__ import annotations

import csv
import sys
from datetime import date, timedelta
from pathlib import Path
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from conciliador.nif import nif_check_digit  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "data" / "sample"


def nif(body8: str) -> str:
    return body8 + str(nif_check_digit(body8))


COMPANY = ("Pastelaria Aurora, Lda.", nif("51983402"))

P = {  # counterparties
    "miradouro": ("Hotel Miradouro, Lda.", nif("51477120")),
    "cafe": ("Café Central da Sé, Lda.", nif("51306654")),
    "lagar": ("Restaurante O Lagar, Lda.", nif("51622873")),
    "colegio": ("Colégio Monte Verde, Lda.", nif("50891346")),
    "catering": ("Catering Sabores do Tejo, Lda.", nif("51740528")),
    "moagem": ("Moagem Ribeiro & Filhos, S.A.", nif("50316479")),
    "lacticinios": ("Lacticínios Serra Verde, Lda.", nif("50752261")),
    "telecom": ("Rede Viva Comunicações, S.A.", nif("50638814")),
    "energia": ("Energia Atlântica, S.A.", nif("50944102")),
    "hiper": ("Hipermercado Grande Vale, S.A.", nif("50217735")),
    "grafica": ("Gráfica Luz do Dia, Lda.", nif("51129084")),
}

D = date.fromisoformat

INVOICES = [
    # numero, tipo, data, prazo (dias), contraparte, total
    ("FT 2026/118", "emitida", D("2026-11-03"), 30, "miradouro", 1230.00),  # case: exact + reference
    ("FT 2026/119", "emitida", D("2026-11-04"), 30, "cafe", 486.15),  # case: reference typo
    ("FT 2026/120", "emitida", D("2026-11-05"), 30, "lagar", 2460.00),  # case: partial payment
    ("FT 2026/121", "emitida", D("2026-11-10"), 30, "colegio", 312.40),  # case: one payment, two invoices
    ("FT 2026/122", "emitida", D("2026-11-12"), 30, "colegio", 187.60),
    ("FT 2026/123", "emitida", D("2026-11-17"), 15, "miradouro", 1104.30),  # case: 1 € short (fee)
    ("FT 2026/124", "emitida", D("2026-11-20"), 30, "catering", 745.00),  # case: not paid yet
    ("FT 2026/125", "emitida", D("2026-11-24"), 0, "cafe", 92.25),  # case: matched by NIF
    ("FTA 2026/3381", "recebida", D("2026-11-02"), 30, "moagem", 1845.60),  # case: supplier, exact + ref
    ("FT M/4410", "recebida", D("2026-11-06"), 15, "lacticinios", 637.82),  # case: direct debit, name only
    ("FR 2026/55102", "recebida", D("2026-10-25"), 30, "telecom", 49.99),  # case: same amount twice
    ("FR 2026/60118", "recebida", D("2026-11-25"), 30, "telecom", 49.99),
    ("FAC 2026/91877", "recebida", D("2026-11-12"), 20, "energia", 283.41),  # case: direct debit with ref
    ("FS 0981/22871", "recebida", D("2026-11-15"), 0, "hiper", 34.17),  # case: card purchase
    ("FT G/2210", "recebida", D("2026-11-19"), 30, "grafica", 421.20),  # case: paid 412,20 (digits swapped)
]

# date, description, amount (+ in, - out)
STATEMENT = [
    ("2026-11-02", "TRF SEPA P/ MOAGEM RIBEIRO FILHOS FTA 2026/3381", -1845.60),
    ("2026-11-05", "TRF SEPA DE HOTEL MIRADOURO LDA REF FT 2026/118", 1230.00),
    ("2026-11-08", f"DD REDE VIVA COMUNICACOES {P['telecom'][1]}", -49.99),
    ("2026-11-09", "TRF P/ CANALIZACOES SOUSA LDA REPARACAO FORNO", -184.50),  # missing invoice
    ("2026-11-10", "TRF SEPA DE CAFE CENTRAL DA SE PAG FT2026/191", 486.15),
    ("2026-11-12", "TRF SEPA DE RESTAURANTE O LAGAR LDA 1A PREST FT 2026/120", 1000.00),
    ("2026-11-13", "COMPRA 4521 BYTEFIX INFORMATICA LISBOA", -89.90),  # missing invoice
    ("2026-11-15", "COMPRA 4521 GRANDE VALE ODIVELAS", -34.17),
    ("2026-11-16", "TRF DE MARIA HELENA COSTA ENCOMENDA BOLO ANIV", 250.00),  # received, no invoice issued
    ("2026-11-18", "PAG SERV ENT 21455 REF 334556778", -63.12),  # missing invoice
    ("2026-11-20", "DD LACTICINIOS SERRA VERDE", -637.82),
    ("2026-11-21", "TRF P/ GRAFICA LUZ DO DIA LDA", -412.20),  # 421,20 expected
    ("2026-11-24", "TRF SEPA DE COLEGIO MONTE VERDE NOVEMBRO", 500.00),
    ("2026-11-26", "DD ENERGIA ATLANTICA FAC2026/91877", -283.41),
    ("2026-11-27", f"TRF {P['cafe'][1]} CAFE CENTRAL", 92.25),
    ("2026-11-28", "DD REDE VIVA COMUNICACOES", -49.99),
    ("2026-11-28", "TRF SEPA DE HOTEL MIRADOURO LDA", 1103.30),
    ("2026-11-30", "COMISSAO MANUTENCAO DE CONTA", -7.80),
    ("2026-11-30", "IMPOSTO DO SELO S/ COMISSAO", -0.31),
]


def pt(value: float) -> str:
    return f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def write_invoices() -> None:
    with (OUT / "faturas.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["numero", "tipo", "data", "vencimento", "contraparte", "nif_contraparte", "total"])
        for number, kind, d, terms, key, total in INVOICES:
            name, n = P[key]
            w.writerow([number, kind, d.isoformat(), (d + timedelta(days=terms)).isoformat(), name, n, pt(total)])


def write_statement() -> None:
    balance = 8420.37
    with (OUT / "extrato_novembro_2026.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["Data", "Descrição", "Montante", "Saldo"])
        for d, desc, amount in STATEMENT:
            balance += amount
            w.writerow([date.fromisoformat(d).strftime("%d-%m-%Y"), desc, pt(amount), pt(balance)])
    # same first lines in the "debit / credit columns" layout some banks use
    with (OUT / "extrato_formato_debito_credito.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["Data Mov.", "Data Valor", "Descritivo", "Débito", "Crédito", "Saldo"])
        balance = 8420.37
        for d, desc, amount in STATEMENT[:4]:
            balance += amount
            dd = date.fromisoformat(d).strftime("%d/%m/%Y")
            w.writerow([dd, dd, desc, pt(-amount) if amount < 0 else "", pt(amount) if amount > 0 else "", pt(balance)])


def write_saft() -> None:
    """A minimal SAF-T (PT) 1.04_01 file with the sales invoices only."""
    sales = [i for i in INVOICES if i[1] == "emitida"]
    customers = sorted({i[4] for i in sales})
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<AuditFile xmlns="urn:OECD:StandardAuditFile-Tax:PT_1.04_01">',
        "  <Header>",
        "    <AuditFileVersion>1.04_01</AuditFileVersion>",
        f"    <CompanyID>{COMPANY[1]}</CompanyID>",
        f"    <TaxRegistrationNumber>{COMPANY[1]}</TaxRegistrationNumber>",
        "    <TaxAccountingBasis>F</TaxAccountingBasis>",
        f"    <CompanyName>{escape(COMPANY[0])}</CompanyName>",
        "    <FiscalYear>2026</FiscalYear>",
        "    <StartDate>2026-11-01</StartDate>",
        "    <EndDate>2026-11-30</EndDate>",
        "    <CurrencyCode>EUR</CurrencyCode>",
        "    <ProductCompanyTaxID>999999990</ProductCompanyTaxID>",
        "    <SoftwareCertificateNumber>0</SoftwareCertificateNumber>",
        "    <ProductID>Exemplo/Demo</ProductID>",
        "    <ProductVersion>1.0</ProductVersion>",
        "  </Header>",
        "  <MasterFiles>",
    ]
    for key in customers:
        name, n = P[key]
        lines += [
            "    <Customer>",
            f"      <CustomerID>{key.upper()}</CustomerID>",
            f"      <CustomerTaxID>{n}</CustomerTaxID>",
            f"      <CompanyName>{escape(name)}</CompanyName>",
            "    </Customer>",
        ]
    lines += ["  </MasterFiles>", "  <SourceDocuments>", "    <SalesInvoices>",
              f"      <NumberOfEntries>{len(sales) + 1}</NumberOfEntries>"]
    for number, _, d, _, key, total in sales + [("FT 2026/117", "emitida", D("2026-11-02"), 0, "lagar", 99.0)]:
        status = "A" if number == "FT 2026/117" else "N"  # one cancelled document, must be ignored
        net = round(total / 1.23, 2)
        lines += [
            "      <Invoice>",
            f"        <InvoiceNo>{number}</InvoiceNo>",
            "        <DocumentStatus>",
            f"          <InvoiceStatus>{status}</InvoiceStatus>",
            "        </DocumentStatus>",
            f"        <InvoiceDate>{d.isoformat()}</InvoiceDate>",
            "        <InvoiceType>FT</InvoiceType>",
            f"        <CustomerID>{key.upper()}</CustomerID>",
            "        <DocumentTotals>",
            f"          <TaxPayable>{total - net:.2f}</TaxPayable>",
            f"          <NetTotal>{net:.2f}</NetTotal>",
            f"          <GrossTotal>{total:.2f}</GrossTotal>",
            "        </DocumentTotals>",
            "      </Invoice>",
        ]
    lines += ["    </SalesInvoices>", "  </SourceDocuments>", "</AuditFile>", ""]
    (OUT / "saft_vendas_2026-11.xml").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    write_invoices()
    write_statement()
    write_saft()
    print(f"Dados de exemplo escritos em {OUT}")
