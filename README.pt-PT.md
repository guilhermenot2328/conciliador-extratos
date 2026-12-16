# Conciliação de extratos bancários e faturas, com pontuação explicada

[English](README.md) · Python · SQL (SQLite) · Streamlit · SAF-T (PT)

Projeto de demonstração para gabinetes de contabilidade: todos os meses, cruzar o extrato
bancário de cada cliente com as suas faturas, conciliar automaticamente os casos óbvios e
enviar ao contabilista apenas os duvidosos, **com o motivo de cada proposta por escrito**.

> Todos os dados deste repositório são fictícios (empresas, pessoas, NIF e valores).

![Painel de revisão](docs/screenshots/01-painel-revisao.png)

## O que faz

| Passo | O que acontece |
|---|---|
| Importar | CSV do banco nos dois formatos habituais em Portugal (montante com sinal, ou colunas de débito e crédito; separador `;`, vírgula decimal), CSV de faturas e faturas de venda lidas diretamente do **SAF-T (PT) 1.04** (documentos anulados ignorados). |
| Pontuar | Cada par movimento × fatura recebe de 0 a 100 pontos com quatro sinais: **valor** (40), **número da fatura na descrição** (30, tolera erros de digitação), **NIF ou nome da entidade** (20) e **data face à emissão e ao vencimento** (10). |
| Atribuir | Melhores pares primeiro, um para um. Deteta também **pagamentos parciais**, **um pagamento para várias faturas** (soma dentro da mesma entidade), **pequenas diferenças** (comissões) e casos **ambíguos** (dois candidatos com pontuação quase igual). |
| Decidir | 85 pontos ou mais e nada ambíguo: conciliado automaticamente. Entre 50 e 84, parciais, várias faturas ou diferenças: proposta para rever. Abaixo de 50: exceção. |
| Exceções | Pagamentos sem fatura (entrada do [fluxo de pedido de documentos](../cobranca-documentos-n8n)), recebimentos sem fatura emitida, faturas em aberto, comissões e imposto do selo. Inclui pistas como "a FT G/2210 está em aberto por 421,20 €, o pagamento foi de 412,20 €". |
| Rever | Painel em Streamlit: movimento e fatura lado a lado, pontuação, motivos, aprovar ou rejeitar com nota. Cada decisão fica no **registo de auditoria**. |

## Arquitetura

```mermaid
flowchart LR
    A[CSV do banco<br/>2 formatos] --> L[loaders.py]
    B[CSV de faturas<br/>e-Fatura / faturação] --> L
    C[SAF-T PT XML] --> L
    L --> M[matching.py<br/>pontuar · atribuir · explicar]
    M --> D[(SQLite<br/>runs · matches · exceptions · audit_log)]
    D --> P[Painel Streamlit<br/>aprovar / rejeitar]
    P --> D
    D -- v_missing_documents --> N[Fluxo n8n<br/>pedir a fatura em falta ao cliente]
```

## Como correr

```bash
python -m venv .venv && source .venv/bin/activate
make install
make test        # 26 testes
make app         # concilia o mês de exemplo e abre o painel em http://localhost:8501
```

Com ficheiros próprios:

```bash
python -m conciliador --extrato extrato.csv --perfil debito_credito \
  --faturas faturas.csv --saft saft.xml --cliente "Cliente, Lda." --periodo 2026-11 \
  --db conciliacao.db --exportar propostas.csv
```

## Escolhas de desenho

* **Explicável.** Quem assina a contabilidade é o contabilista, por isso cada proposta mostra os factos em que se baseia. Limiares e pesos estão no topo de `matching.py`.
* **Prudente.** Parciais, diferenças de valor, pagamentos de várias faturas e tudo o que for ambíguo vão sempre para revisão humana. Uma conciliação automática errada custa mais do que um clique.
* **SQL simples.** SQLite na demonstração; o esquema e as vistas correm em PostgreSQL sem alterações.
* **Sem LLM de propósito.** Cruzar dados estruturados deve ser determinístico e auditável. Os LLM entram onde ajudam: ler os PDF e fotografias que os clientes enviam (ver o projeto n8n associado).

## RGPD e alojamento

O motor corre localmente ou em qualquer servidor na UE e não envia dados a terceiros. Em produção, a base de dados e o n8n ficariam alojados na UE, guardando apenas o necessário para a conciliação, com o painel atrás do login do gabinete e o registo de auditoria mantido durante o prazo legal.

---

Desenvolvido por Guilherme Alves Nunes como projeto de demonstração. Licença MIT.
