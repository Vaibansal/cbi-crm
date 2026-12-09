"""What a customer holds at other institutions, and the insight that follows: holdings elsewhere but no insurance."""
import re

from copilot import repo
from copilot.agent.graph import ask
from copilot.domain import messaging
from copilot.tools import context, run_tool


def insurance_leads(ctx, **filters):
    return run_tool(ctx, "find_leads", {"product": "INS", "limit": 20, **filters})["data"]


def test_the_profile_shows_what_they_hold_elsewhere(conn):
    ctx = context(conn, "RM01")
    held = run_tool(ctx, "get_customer_profile", {"customer_id": "C40"})["data"]["held_elsewhere"]
    assert sorted(x["what"] for x in held["items"]) == ["credit card with Harbor Bank", "mutual fund with Orion Mutual Fund"]
    assert {x["source"] for x in held["items"]} == {"Credit check", "Told the RM"} and held["reviewed_on"]


def test_holdings_elsewhere_and_no_insurance_is_a_reason_to_ask(conn):
    ctx = context(conn, "RM01")
    found = insurance_leads(ctx)
    ours = next(x for x in found["leads"] if x["customer_id"] == "C40")
    assert ours["intent"] == "likely" and ours["evidence"] is None and ours["ask"]
    assert "credit card with Harbor Bank" in ours["breakdown"][0]["detail"] and "no insurance" in ours["breakdown"][0]["detail"]


def test_someone_who_already_has_cover_is_not_offered_it(conn):
    ctx = context(conn, "RM01")
    assert "C41" not in [x["customer_id"] for x in insurance_leads(ctx)["leads"]]
    advice = run_tool(ctx, "recommend_products", {"customer_id": "C41"})["data"]["products"]
    assert next(p for p in advice if p["product"] == "INS")["status"] != "recommendable"


def test_a_customer_nobody_has_gone_through_is_not_assumed_to_have_no_cover(conn):
    ctx = context(conn, "RM02")
    advice = run_tool(ctx, "recommend_products", {"customer_id": "C42"})["data"]["products"]
    assert next(p for p in advice if p["product"] == "INS")["status"] != "recommendable"
    ctx = context(conn, "RM02")
    customer = ctx.customer("C42")
    assert customer.holdings_reviewed_on is None and [h.kind for h in customer.elsewhere] == ["credit_card"]


def test_the_message_never_says_what_they_hold_elsewhere(conn):
    ctx = context(conn, "RM01")
    drafts = run_tool(ctx, "draft_messages", {"customer_ids": ["C40"], "product": "INS"})["data"]["drafts"]
    assert drafts[0]["status"] == "draft"
    assert not re.search(messaging.REVEALS, drafts[0]["message"], re.I)
    assert not re.search(r"Harbor|Orion|other bank|elsewhere", drafts[0]["message"], re.I)


def test_the_assistant_finds_it_from_a_plain_question(conn):
    events = list(ask("RM01", "holdings", "Which of my customers hold products at other banks but have no insurance?", False))
    step = next(e for e in events if e["type"] == "step")
    assert step["tool"] == "find_leads" and step["input"] == {"product": "INS"}


def test_a_book_is_small_and_belongs_to_two_rms(conn):
    assert [len(repo.customers(conn, [p], context(conn, "RM01").now)) for p in ("P01", "P02")] == [150, 150]
    assert conn.execute("SELECT count(*) AS n FROM bank.rm").fetchone()["n"] == 2
