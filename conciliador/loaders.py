"""Importers for bank statements (CSV), invoices (CSV) and SAF-T (PT) sales invoices.

Portuguese banks export CSVs with ``;`` as separator, decimal comma
(``1.234,56``) and dates as ``dd-mm-yyyy`` or ``dd/mm/yyyy``. Some put money
in and out in one signed column, others in separate debit/credit columns.
The profiles below cover both layouts; add one per bank as needed.
"""

from __future__ import annotations

import csv
import hashlib
import re
import xml.etree.ElementTree as ET
from datetime import date, datetime
from pathlib import Path

from .models import Invoice, Transaction

BANK_PROFILES: dict[str, dict] = {
    # One signed amount column: Data;Descrição;Montante;Saldo
    "generico": {
        "date": "Data",
        "description": "Descrição",
        "amount": "Montante",
    },
    # Separate debit and credit columns: Data Mov.;Data Valor;Descritivo;Débito;Crédito;Saldo
    "debito_credito": {
        "date": "Data Mov.",
        "description": "Descritivo",
        "debit": "Débito",
        "credit": "Crédito",
    },
}


def parse_amount(raw: str | float | int | None) -> float:
    """Parse ``1.234,56``, ``1234.56``, ``-89,90 €`` or ``(12,00)`` into a float."""
    if raw is None:
        return 0.0
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip().replace("€", "").replace("EUR", "").replace(" ", "").replace(" ", "")
    if not s:
        return 0.0
    negative = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if "," in s and "." in s:
        # whichever separator comes last is the decimal one
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    value = float(s)
    return -value if negative else value


def parse_date(raw: str) -> date:
    raw = raw.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(raw, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Data não reconhecida: {raw!r}")


def _sniff_delimiter(path: Path) -> str:
    sample = path.read_text(encoding="utf-8-sig")[:2048]
    return ";" if sample.count(";") >= sample.count(",") else ","


def load_statement(path: str | Path, profile: str = "generico") -> list[Transaction]:
    """Read a bank statement CSV into transactions with stable ids."""
    path = Path(path)
    cols = BANK_PROFILES[profile]
    out: list[Transaction] = []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for i, row in enumerate(csv.DictReader(fh, delimiter=_sniff_delimiter(path)), start=1):
            if "amount" in cols:
                amount = parse_amount(row[cols["amount"]])
            else:
                amount = parse_amount(row.get(cols["credit"])) - abs(parse_amount(row.get(cols["debit"])))
            d = parse_date(row[cols["date"]])
            desc = " ".join(row[cols["description"]].split())
            # id is stable across re-imports of the same file
            digest = hashlib.sha1(f"{d}|{desc}|{amount:.2f}|{i}".encode()).hexdigest()[:8]
            out.append(Transaction(id=f"MOV-{i:03d}-{digest}", date=d, description=desc, amount=round(amount, 2)))
    return out


def load_invoices(path: str | Path) -> list[Invoice]:
    """Read invoices exported from the billing software / e-Fatura as CSV."""
    path = Path(path)
    out: list[Invoice] = []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh, delimiter=_sniff_delimiter(path)):
            out.append(
                Invoice(
                    number=row["numero"].strip(),
                    kind=row["tipo"].strip().lower(),
                    issue_date=parse_date(row["data"]),
                    due_date=parse_date(row["vencimento"]),
                    counterparty=row["contraparte"].strip(),
                    counterparty_nif=re.sub(r"\D", "", row["nif_contraparte"]),
                    total=round(parse_amount(row["total"]), 2),
                )
            )
    return out


def load_saft_sales(path: str | Path, payment_terms_days: int = 30) -> list[Invoice]:
    """Read sales invoices (FT/FR/FS) from a SAF-T (PT) 1.04 XML file.

    Only the fields reconciliation needs are read: document number, date,
    customer tax id and name, and gross total. Cancelled documents
    (``InvoiceStatus`` = A) are skipped.
    """
    tree = ET.parse(path)
    root = tree.getroot()
    ns = {"s": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {"s": ""}
    p = (lambda tag: f"s:{tag}") if ns["s"] else (lambda tag: tag)

    customers = {}
    for c in root.iterfind(f".//{p('MasterFiles')}/{p('Customer')}", ns):
        customers[c.findtext(p("CustomerID"), namespaces=ns)] = (
            c.findtext(p("CompanyName"), default="", namespaces=ns),
            c.findtext(p("CustomerTaxID"), default="", namespaces=ns),
        )

    out: list[Invoice] = []
    for inv in root.iterfind(f".//{p('SalesInvoices')}/{p('Invoice')}", ns):
        status = inv.findtext(f"{p('DocumentStatus')}/{p('InvoiceStatus')}", default="N", namespaces=ns)
        if status == "A":
            continue
        issue = parse_date(inv.findtext(p("InvoiceDate"), namespaces=ns))
        name, nif = customers.get(inv.findtext(p("CustomerID"), namespaces=ns), ("", ""))
        gross = parse_amount(inv.findtext(f"{p('DocumentTotals')}/{p('GrossTotal')}", namespaces=ns))
        out.append(
            Invoice(
                number=inv.findtext(p("InvoiceNo"), namespaces=ns),
                kind="emitida",
                issue_date=issue,
                due_date=date.fromordinal(issue.toordinal() + payment_terms_days),
                counterparty=name,
                counterparty_nif=nif,
                total=round(gross, 2),
            )
        )
    return out
