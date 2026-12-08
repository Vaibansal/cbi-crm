"""The agent loop: planning, tool use and memory across turns. Runs with the keyword planner, so no key is needed."""
from copilot.agent.graph import ask

QUESTION = ("Give me a list of the top 5 high-value customers who have a likelihood to buy a personal loan this month, "
            "and create a personalized WhatsApp message for them.")


def run(session, question, rm="RM01"):
    events = list(ask(rm, session, question, use_ai=False))
    tools = [e["tool"] for e in events if e["type"] == "step"]
    results = {e["tool"]: e["data"] for e in events if e["type"] == "result"}
    return tools, results, events[-1]


def test_the_main_request_is_decomposed_into_tool_calls():
    tools, results, answer = run("t1", QUESTION)
    assert tools == ["find_leads", "draft_messages"]
    assert len(results["find_leads"]["leads"]) == 5 == len(results["draft_messages"]["drafts"])
    assert answer["run"]["tool_calls"] == 2 and answer["text"]


def test_a_follow_up_keeps_the_context():
    run("t2", QUESTION)
    tools, results, _ = run("t2", "Only business owners")
    assert tools == ["find_leads", "draft_messages"], "drafts are carried over"
    filters = results["find_leads"]["filters"]
    assert filters["work_types"] == ["business_owner"] and filters["product"] == "PL" and filters["tier"] == "1"
    assert all(lead["work_type"] == "business_owner" for lead in results["find_leads"]["leads"])


def test_a_customer_question_uses_rules_and_transactions():
    tools, results, _ = run("t3", "What should I discuss with Rohan Mehta?")
    assert tools == ["find_customer", "recommend_products", "get_transaction_insights"]
    assert results["recommend_products"]["products"][0]["product"] == "PL"
    tools, _, _ = run("t3", "Draft a message for them")
    assert "draft_messages" in tools


def test_another_rms_customers_are_refused():
    _, results, answer = run("t4", "Show me Arjun Rao's high-value customers who want a personal loan.")
    assert not results and "only see your own" in answer["text"]


def test_every_run_is_recorded(conn):
    _, _, answer = run("t5", "What are my tasks today?")
    row = conn.execute("SELECT * FROM crm.agent_run WHERE run_id = %s", [answer["run"]["run_id"]]).fetchone()
    assert row["rm_id"] == "RM01" and row["steps"][0]["tool"] == "get_todays_tasks" and row["cost_usd"] == 0
