"""What the screens rely on: visible stages, carried context, reopening a conversation, and one set of rules everywhere."""
import json

from fastapi.testclient import TestClient

from copilot.agent import graph
from copilot.api import app

client = TestClient(app)
NEHA, ARJUN = {"X-RM-ID": "RM01"}, {"X-RM-ID": "RM02"}
TOP = "Top 5 high-value customers for a personal loan with WhatsApp messages"


def events(question, session):
    response = client.post("/api/ask", headers=NEHA, json={"session_id": session, "question": question, "use_ai": False})
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


def test_a_search_reports_each_stage_it_went_through():
    step = next(e for e in events(TOP, "stages") if e["type"] == "step" and e["tool"] == "find_leads")
    labels = [s["label"] for s in step["stages"]]
    assert labels == ["Retrieve customer and transaction data", "Identify high-value customers",
                      "Check product suitability", "Check contact permission", "Estimate likelihood and rank"]
    counts = [s["count"] for s in step["stages"]]
    assert counts == sorted(counts, reverse=True) and counts[-1] == 5


def test_a_follow_up_says_what_it_carried_over_even_after_a_restart():
    events(TOP, "carry")
    graph.GRAPH = graph.build()          # what a restart does: the in-memory conversation is gone
    found = events("Only business owners", "carry")
    context = next(e for e in found if e["type"] == "context")
    assert any(item.startswith("Last search: personal loan, high value") for item in context["items"])
    search = next(e for e in found if e["type"] == "result" and e["tool"] == "find_leads")
    assert search["data"]["filters"]["work_types"] == ["business_owner"]


def test_a_conversation_can_be_reopened_with_what_it_produced_and_only_by_its_owner():
    drafted = next(e for e in events(TOP, "reopen") if e["type"] == "result" and e["tool"] == "draft_messages")
    free = next(d for d in drafted["data"]["drafts"] if d["status"] == "draft")
    client.post(f"/api/drafts/{free['draft_id']}", headers=NEHA, json={"action": "simulate_send"})
    assert any(c["session_id"] == "reopen" for c in client.get("/api/conversations", headers=NEHA).json())
    turns = client.get("/api/conversations/reopen", headers=NEHA).json()
    assert [r["tool"] for r in turns[0]["results"]] == ["find_leads", "draft_messages"]
    now = {d["draft_id"]: d["status"] for d in turns[0]["results"][1]["data"]["drafts"]}
    assert now[free["draft_id"]] == "simulated_sent"
    assert client.get("/api/conversations/reopen", headers=ARJUN).status_code == 404


def test_why_someone_is_not_listed_comes_from_the_rules():
    answer = events("Why isn't Karan Malhotra on my loan list?", "why")[-1]["text"]
    assert "salary" in answer.lower()


def test_the_dashboard_agrees_with_the_assistant():
    leads = next(e for e in events(TOP, "agree") if e["type"] == "result" and e["tool"] == "find_leads")["data"]["leads"]
    book = {c["customer_id"]: c for c in client.get("/api/portfolio", headers=NEHA).json()["customers"]}
    for lead in leads:
        shown = book[lead["customer_id"]]["products"]["PL"]
        assert (shown["status"], shown["band"], shown["points"]) == ("recommendable", lead["band"], lead["points"])


def test_the_dashboard_funnel_matches_the_search_funnel():
    funnel = next(e for e in events(TOP, "funnel") if e["type"] == "result" and e["tool"] == "find_leads")["data"]["funnel"]
    book = client.get("/api/portfolio", headers=NEHA).json()["customers"]
    suitable = [c["products"]["PL"] for c in book if c["tier"] == "1" and c["products"]["PL"].get("this_month")]
    assert (len(suitable), sum(p["reachable"] for p in suitable)) == (funnel["suitable"], funnel["reachable"])


def test_the_customer_view_holds_the_records_behind_the_advice():
    view = client.get("/api/customers/C01", headers=NEHA).json()
    assert view["holdings"] and view["transactions"] and view["statements"] and view["money"]["credit_score"]
