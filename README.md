# Bank statement ↔ invoice reconciliation, with explainable scoring

[Português (PT)](README.pt-PT.md) · Python · SQL (SQLite) · Streamlit · SAF-T (PT)

A demo project for accounting firms: every month, match each client's bank statement
against their invoices, reconcile the obvious cases automatically and send only the
doubtful ones to the accountant, **with the reason for every proposal written out**.

> All data in this repository is fictitious (companies, people, NIFs and amounts).

![Review panel](docs/screenshots/01-painel-revisao.png)

## What it does

| Step | What happens |
|---|---|
| Import | Bank CSV in the two common Portuguese layouts (signed amount, or debit/credit columns; `;` separator, decimal comma), invoices CSV, and sales invoices straight from a **SAF-T (PT) 1.04** file (cancelled documents skipped). |
| Score | Every transaction × invoice pair gets 0-100 points from four signals: **amount** (40), **invoice number in the description** (30, typo-tolerant), **counterparty NIF or name** (20) and **date vs. issue/due date** (10). |
| Assign | Best pairs first, one-to-one. Also detects **partial payments**, **one payment for several invoices** (subset sum within the same counterparty), **small differences** (bank fees) and **ambiguous** cases (two candidates with almost the same score). |
| Decide | ≥ 85 points and nothing ambiguous: reconciled automatically. 50-84, partial, multi-invoice or differences: proposed for review. Below 50: becomes an exception. |
| Exceptions | Payments without an invoice (input for the [document-request workflow](../cobranca-documentos-n8n)), money received with no invoice issued, open invoices, bank fees and stamp duty. Includes hints such as "invoice FT G/2210 is open for 421,20 €, payment was 412,20 €". |
| Review | Streamlit panel: side-by-side transaction and invoice, score, the reasons, approve/reject with a note. Every decision goes to an **audit log**. |

### Sample run (19 bank lines, 15 invoices)

```
$ make demo
  Conciliados automaticamente            6
  Propostas para rever                   6
  Pagamentos sem fatura                  4
  Recebimentos sem fatura emitida        1
  Faturas em aberto                      3
  Despesas bancárias                     2

  100 · auto   · 02/11  -1 845,60 €  TRF SEPA P/ MOAGEM RIBEIRO FILHOS FTA 2026 → FTA 2026/3381
   88 · auto   · 10/11     486,15 €  TRF SEPA DE CAFE CENTRAL DA SE PAG FT2026/ → FT 2026/119   (typo: 191)
   85 · auto   · 27/11      92,25 €  TRF 513066543 CAFE CENTRAL                 → FT 2026/125   (by NIF)
   74 · review · 12/11   1 000,00 €  TRF SEPA DE RESTAURANTE O LAGAR LDA 1A PRE → FT 2026/120   (partial)
   70 · review · 24/11     500,00 €  TRF SEPA DE COLEGIO MONTE VERDE NOVEMBRO   → FT 2026/121, FT 2026/122
   60 · review · 28/11   1 103,30 €  TRF SEPA DE HOTEL MIRADOURO LDA            → FT 2026/123   (1 € short)
   ...
```

Every line in `data/sample/` is a deliberate test case; see `scripts/generate_sample_data.py`.

## Architecture

```mermaid
flowchart LR
    A[Bank CSV<br/>2 layouts] --> L[loaders.py]
    B[Invoices CSV<br/>e-Fatura / billing export] --> L
    C[SAF-T PT XML] --> L
    L --> M[matching.py<br/>score · assign · explain]
    M --> D[(SQLite<br/>runs · matches · exceptions · audit_log)]
    D --> P[Streamlit panel<br/>approve / reject]
    P --> D
    D -- v_missing_documents --> N[n8n workflow<br/>ask the client for the missing invoice]
```

```
conciliador/
  loaders.py    CSV and SAF-T importers, PT number and date formats
  matching.py   scoring, assignment, exceptions (the core, ~300 lines)
  nif.py        NIF check-digit validation, NIF detection in descriptions
  db.py         schema, views, decisions and audit log
  __main__.py   command line
app.py          review panel
tests/          26 tests: parsing, every sample case, invariants, database
```

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
make install
make test        # 26 passed
make app         # reconciles the sample month and opens the panel on http://localhost:8501
```

Your own files:

```bash
python -m conciliador --extrato extrato.csv --perfil debito_credito \
  --faturas faturas.csv --saft saft.xml --cliente "Cliente, Lda." --periodo 2026-11 \
  --db conciliacao.db --exportar propostas.csv
```

## Design choices

* **Explainable, not a black box.** The accountant signs the books, so each proposal lists the facts behind it. Thresholds and weights are constants at the top of `matching.py`.
* **Conservative.** Partial payments, amount differences, multi-invoice payments and anything ambiguous always go to a human, even with a high score. A wrong automatic match is worse than one more click.
* **Plain SQL.** SQLite for the demo; the schema and views run unchanged on PostgreSQL.
* **No LLM here on purpose.** Matching structured data is deterministic and auditable. LLMs are used where they help: reading the PDFs and photos that clients send back (see the companion n8n project).

## GDPR / data hosting notes

The engine runs locally or on any EU server; nothing is sent to third parties. In production I would keep the database and n8n on EU hosting, store only what reconciliation needs (no full bank exports kept after the run), restrict the panel behind the firm's login, and keep the audit log for the legal retention period.

## Screenshots

| Exceptions | Reconciled | Audit log |
|---|---|---|
| ![](docs/screenshots/02-excecoes.png) | ![](docs/screenshots/03-conciliados.png) | ![](docs/screenshots/04-auditoria.png) |

## Possible next steps

Direct import from the bank (open banking / PSD2 aggregator), e-Fatura purchase invoices import, posting the approved matches back to the accounting software, a per-client rule memory ("this direct debit is always the electricity bill").

---

Built by Guilherme Alves Nunes as a demonstration project. MIT licence.
