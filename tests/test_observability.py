"""Every answer can be reconstructed afterwards: what was called, and why each customer was shown."""
from copilot import db, observability
from copilot.agent import graph

QUESTION = "Top 5 personal loan leads with WhatsApp messages"


def test_a_run_can_be_replayed_with_its_reasons(database):
    answer = list(graph.ask("RM01", "observe", QUESTION, use_ai=False))[-1]
    with db.connect() as conn:
        found = observability.run(conn, answer["run"]["run_id"])
        totals = observability.summary(conn)

    tools = [e["tool"] for e in found["trace"] if e["type"] == "step"]
    assert tools == ["find_leads", "draft_messages"]
    assert [e["type"] for e in found["trace"]][0] == "thought"

    first = found["customers"][0]
    assert first["position"] == 1 and first["explanation"]["points"] > 0
    assert first["explanation"]["checks"] and first["evidence"][0]["quote"]
    assert first["draft_status"] == "draft" and first["message"]
    assert totals["questions"] >= 1 and totals["tool_calls"] >= 2
