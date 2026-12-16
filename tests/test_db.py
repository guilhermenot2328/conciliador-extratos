from conciliador import db


def test_decisions_are_logged_and_rejections_reopen(sample, tmp_path):
    _, _, result = sample
    con = db.connect(tmp_path / "t.db")
    run_id = db.save_run(con, result, "Cliente teste", "2026-11", ["a.csv"])
    pending = con.execute("SELECT * FROM v_pending_review").fetchall()
    assert len(pending) == sum(m.status == "review" for m in result.matches)

    before = con.execute("SELECT COUNT(*) FROM v_missing_documents").fetchone()[0]
    db.decide(con, pending[0]["id"], True, "ana", "ok")
    db.decide(con, pending[1]["id"], False, "ana", "não é desta fatura")

    statuses = {r["id"]: r["status"] for r in con.execute("SELECT id, status FROM matches WHERE run_id = ?", (run_id,))}
    assert statuses[pending[0]["id"]] == "approved"
    assert statuses[pending[1]["id"]] == "rejected"
    actions = [r["action"] for r in con.execute("SELECT action FROM audit_log ORDER BY id")]
    assert actions == ["conciliacao_executada", "match_approved", "match_rejected"]
    after = con.execute("SELECT COUNT(*) FROM exceptions WHERE run_id = ? AND detail LIKE '%rejeitada%'", (run_id,)).fetchone()[0]
    assert after == 1 and before >= 4
