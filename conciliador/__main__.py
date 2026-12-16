"""Command line: ``python -m conciliador --extrato ... --faturas ... --db conciliacao.db``."""

from __future__ import annotations

import argparse
import csv
import sys

from . import db
from .loaders import BANK_PROFILES, load_invoices, load_saft_sales, load_statement
from .matching import eur, reconcile

LABELS = {
    "conciliados_auto": "Conciliados automaticamente",
    "para_rever": "Propostas para rever",
    "sem_fatura": "Pagamentos sem fatura",
    "recebimento_sem_fatura": "Recebimentos sem fatura emitida",
    "fatura_em_aberto": "Faturas em aberto",
    "despesa_bancaria": "Despesas bancárias",
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="conciliador", description="Concilia um extrato bancário com faturas.")
    ap.add_argument("--extrato", required=True, help="CSV do banco")
    ap.add_argument("--perfil", default="generico", choices=sorted(BANK_PROFILES), help="formato do CSV do banco")
    ap.add_argument("--faturas", help="CSV de faturas (emitidas e recebidas)")
    ap.add_argument("--saft", help="SAF-T (PT) com as faturas de venda")
    ap.add_argument("--db", default="conciliacao.db")
    ap.add_argument("--cliente", default="Cliente de exemplo")
    ap.add_argument("--periodo", default="")
    ap.add_argument("--exportar", help="CSV com as propostas, para abrir no Excel")
    args = ap.parse_args(argv)

    transactions = load_statement(args.extrato, args.perfil)
    invoices = load_invoices(args.faturas) if args.faturas else []
    if args.saft:
        known = {i.number for i in invoices}
        invoices += [i for i in load_saft_sales(args.saft) if i.number not in known]
    if not invoices:
        ap.error("indique --faturas e/ou --saft")

    result = reconcile(transactions, invoices)
    con = db.connect(args.db)
    sources = [p for p in (args.extrato, args.faturas, args.saft) if p]
    run_id = db.save_run(con, result, args.cliente, args.periodo, sources)

    s = result.summary()
    print(f"\nConciliação #{run_id} · {args.cliente} · {s['movimentos']} movimentos, {s['faturas']} faturas\n")
    for key, label in LABELS.items():
        print(f"  {label:<34} {s.get(key, 0):>3}")
    tx = {t.id: t for t in transactions}
    print("\nPropostas (pontuação · estado · movimento → faturas):")
    for m in sorted(result.matches, key=lambda m: -m.score):
        t = tx[m.transaction_id]
        print(f"  {m.score:>3} · {m.status:<6} · {t.date:%d/%m} {eur(t.amount):>12}  {t.description[:42]:<42} → {', '.join(m.invoice_numbers)}")
    print(f"\nResultados gravados em {args.db}. Para rever: streamlit run app.py\n")

    if args.exportar:
        with open(args.exportar, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["movimento", "data", "descricao", "valor", "faturas", "pontuacao", "estado", "tipo", "motivos"])
            for m in result.matches:
                t = tx[m.transaction_id]
                w.writerow([t.id, t.date, t.description, f"{t.amount:.2f}".replace(".", ","), " + ".join(m.invoice_numbers),
                            m.score, m.status, m.kind, " | ".join(m.reasons)])
    return 0


if __name__ == "__main__":
    sys.exit(main())
