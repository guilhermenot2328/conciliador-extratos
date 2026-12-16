"""Painel do contabilista: rever e aprovar as propostas do conciliador.

    streamlit run app.py -- --db conciliacao.db
"""

from __future__ import annotations

import argparse
import json
import sys

import pandas as pd
import streamlit as st

from conciliador import db
from conciliador.matching import eur

CATEGORY_LABELS = {
    "sem_fatura": "Pagamento sem fatura",
    "recebimento_sem_fatura": "Recebimento sem fatura emitida",
    "fatura_em_aberto": "Fatura em aberto",
    "despesa_bancaria": "Despesa bancária",
}
KIND_LABELS = {"full": "Valor total", "partial": "Pagamento parcial", "multi": "Várias faturas", "fee_tolerance": "Diferença de valor"}
FLAG_LABELS = {
    "ambiguo": "Ambíguo",
    "parcial": "Parcial",
    "diferenca_valor": "Diferença de valor",
    "referencia_aproximada": "Referência com erro",
    "varias_faturas": "Várias faturas",
}


def db_path() -> str:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="conciliacao.db")
    args, _ = ap.parse_known_args(sys.argv[1:])
    return args.db


st.set_page_config(page_title="Conciliação bancária", page_icon="🧾", layout="wide")
st.markdown(
    """
    <style>
      .block-container {padding-top: 1.6rem; max-width: 1280px;}
      .pill {display:inline-block; padding:2px 10px; border-radius:999px; font-size:0.78rem;
             margin-right:6px; background:#FFF3CD; color:#7A5B00; border:1px solid #F0D98A}
      .pill.ok {background:#E7F6EC; color:#1E6B3A; border-color:#B8E2C6}
      .muted {color:#6B7280; font-size:0.85rem}
      .amount {font-variant-numeric: tabular-nums; font-weight:600}
    </style>
    """,
    unsafe_allow_html=True,
)

con = db.connect(db_path())
run = con.execute("SELECT * FROM runs ORDER BY id DESC LIMIT 1").fetchone()
if not run:
    st.info("Ainda não há conciliações. Corra primeiro: `python -m conciliador --extrato ... --faturas ...`")
    st.stop()

with st.sidebar:
    st.header("Sessão")
    user = st.text_input("Contabilista", value="Ana Ferreira (demo)")
    st.caption(f"Conciliação #{run['id']} · importada em {run['started_at'][:16].replace('T', ' ')} UTC")
    st.caption("Ficheiros: " + ", ".join(p.split("/")[-1] for p in json.loads(run["source_files"])))
    st.divider()
    st.caption("Os dados desta demonstração são fictícios.")

st.title("Conciliação bancária")
st.markdown(f"**{run['client']}** · período {run['period'] or '—'}")

matches = pd.read_sql_query(
    "SELECT m.*, t.date, t.description, t.amount FROM matches m "
    "JOIN transactions t ON t.id = m.transaction_id AND t.run_id = m.run_id WHERE m.run_id = ?",
    con, params=(run["id"],),
)
exceptions = pd.read_sql_query("SELECT * FROM exceptions WHERE run_id = ?", con, params=(run["id"],))
invoices = pd.read_sql_query("SELECT * FROM invoices WHERE run_id = ?", con, params=(run["id"],)).set_index("number")
n_tx = con.execute("SELECT COUNT(*) FROM transactions WHERE run_id = ?", (run["id"],)).fetchone()[0]

done = matches["status"].isin(["auto", "approved"]).sum() + (exceptions["category"] == "despesa_bancaria").sum()
pending = matches[matches["status"] == "review"]
missing = exceptions[exceptions["category"] == "sem_fatura"]

c1, c2, c3, c4 = st.columns(4)
open_inv = exceptions[exceptions["category"] == "fatura_em_aberto"]
c1.metric("Movimentos conciliados", f"{done} de {n_tx}")
c1.caption(f"{done / n_tx:.0%} do extrato, incluindo despesas bancárias")
c2.metric("Propostas para rever", len(pending))
c2.caption("Precisam da decisão do contabilista")
c3.metric("Pagamentos sem fatura", len(missing))
c3.caption(f"{eur(abs(missing['amount'].sum()))} a justificar")
c4.metric("Faturas em aberto", len(open_inv))
c4.caption(f"{eur(open_inv['amount'].sum())} por receber ou pagar")

tab_review, tab_done, tab_exc, tab_audit = st.tabs(
    [f"Para rever ({len(pending)})", "Conciliados", f"Exceções ({len(exceptions)})", "Registo de auditoria"]
)

with tab_review:
    if pending.empty:
        st.success("Não há nada para rever. Bom trabalho!")
    for _, m in pending.sort_values("score", ascending=False).iterrows():
        nums = json.loads(m["invoices"])
        with st.container(border=True):
            left, mid, right = st.columns([4, 4, 2])
            with left:
                st.markdown("**Movimento bancário**")
                st.markdown(f"<span class='amount'>{eur(m['amount'])}</span> · {pd.to_datetime(m['date']):%d/%m/%Y}", unsafe_allow_html=True)
                st.markdown(f"<span class='muted'>{m['description']}</span>", unsafe_allow_html=True)
            with mid:
                st.markdown("**Fatura proposta**" if len(nums) == 1 else f"**{len(nums)} faturas propostas**")
                for n in nums:
                    inv = invoices.loc[n]
                    st.markdown(
                        f"{n} · <span class='amount'>{eur(inv['total'])}</span><br>"
                        f"<span class='muted'>{inv['counterparty']} · {inv['kind']} · {pd.to_datetime(inv['issue_date']):%d/%m/%Y}</span>",
                        unsafe_allow_html=True,
                    )
            with right:
                st.markdown(f"**Pontuação {m['score']}**")
                st.progress(int(m["score"]) / 100)
                st.markdown(
                    "".join(f"<span class='pill'>{FLAG_LABELS.get(f, f)}</span>" for f in json.loads(m["flags"]))
                    or f"<span class='pill'>{KIND_LABELS[m['kind']]}</span>",
                    unsafe_allow_html=True,
                )
            with st.expander("Porquê esta proposta?", expanded=bool(m["score"] < 75)):
                for r in json.loads(m["reasons"]):
                    st.markdown(f"- {r}")
            note = st.text_input("Nota (opcional)", key=f"note-{m['id']}", label_visibility="collapsed", placeholder="Nota para o registo (opcional)")
            b1, b2, _ = st.columns([1, 1, 6])
            if b1.button("Aprovar", key=f"ok-{m['id']}", type="primary"):
                db.decide(con, int(m["id"]), True, user, note)
                st.rerun()
            if b2.button("Rejeitar", key=f"no-{m['id']}"):
                db.decide(con, int(m["id"]), False, user, note)
                st.rerun()

with tab_done:
    ok = matches[matches["status"].isin(["auto", "approved"])].copy()
    ok["Data"] = pd.to_datetime(ok["date"]).dt.strftime("%d/%m/%Y")
    ok["Valor"] = ok["amount"].map(eur)
    ok["Faturas"] = ok["invoices"].map(lambda s: " + ".join(json.loads(s)))
    ok["Como"] = ok["status"].map({"auto": "Automático", "approved": "Aprovado"}) + ok["decided_by"].map(lambda u: "" if u == "motor" else f" por {u}")
    st.dataframe(
        ok[["Data", "description", "Valor", "Faturas", "score", "Como"]].rename(columns={"description": "Descrição", "score": "Pontuação"}),
        hide_index=True, use_container_width=True,
    )

with tab_exc:
    for cat, label in CATEGORY_LABELS.items():
        rows = exceptions[exceptions["category"] == cat]
        if rows.empty:
            continue
        st.subheader(f"{label} ({len(rows)})")
        if cat == "sem_fatura":
            st.caption("Estes pagamentos seguem para o fluxo de pedido de documentos (n8n), com aprovação antes de cada e-mail.")
        view = rows.assign(Valor=rows["amount"].map(eur))[["ref", "Valor", "detail", "status"]]
        st.dataframe(view.rename(columns={"ref": "Referência", "detail": "Detalhe", "status": "Estado"}), hide_index=True, use_container_width=True)

with tab_audit:
    audit = pd.read_sql_query("SELECT at AS 'Quando (UTC)', actor AS Quem, action AS Ação, entity AS Entidade, detail AS Detalhe FROM audit_log ORDER BY id DESC", con)
    audit["Ação"] = audit["Ação"].map({
        "conciliacao_executada": "Conciliação executada", "match_approved": "Proposta aprovada", "match_rejected": "Proposta rejeitada",
    }).fillna(audit["Ação"])
    audit["Quando (UTC)"] = audit["Quando (UTC)"].str[:19].str.replace("T", " ")
    audit["Detalhe"] = audit["Detalhe"].fillna("")
    st.dataframe(audit, hide_index=True, use_container_width=True)
