"""The handwritten customers and the ranked lists, run against the loaded database.

data/cases.json holds the expected answers. Nothing here is special-cased in the application:
the same rules run for these customers as for everyone else."""
import json
from datetime import datetime

import pytest

from copilot import config, repo
from copilot.domain.catalogue import PRODUCTS
from copilot.domain import messaging, ranking, rules as suitability
from copilot.tools import context, run_tool

CASES = json.loads((config.DATA / "cases.json").read_text(encoding="utf8"))
BEFORE_CALL = datetime.fromisoformat(CASES["as_of"])
RM_OF = {r["portfolio"]: r["rm_id"] for r in CASES["rms"]}
TOP_FIVE, FEWER = CASES["queries"][0], CASES["queries"][2]


@pytest.mark.parametrize("case", CASES["customers"], ids=lambda c: c["id"])
def test_customer(conn, case):
    ctx = context(conn, RM_OF[case["portfolio"]], now=BEFORE_CALL)
    customer = ctx.customer(case["id"])
    expected = case["expected"]
    assert customer.tier == expected["tier"]
    results = {p: suitability.assess(customer, p, ctx.rules, ctx.now, ctx.period_end) for p in PRODUCTS}
    for product, result in results.items():
        if product not in expected:
            assert result.disposition != "recommendable", f"{product} was not expected for {case['id']}"
            continue
        got = [result.disposition, result.reason] + ([result.band] if result.band else [])
        assert got == expected[product], product
    route = None
    if results["PL"].disposition == "recommendable":
        if not messaging.blocked_reason(customer, results["PL"], ctx.rules, ctx.now):
            route = "message"
    assert route == expected["route"]
    assert [n["code"] for n in suitability.rm_notes(customer, results, ctx.now)] == expected["notes"]


def leads_for(conn, query):
    ctx = context(conn, query["rm"], now=datetime.fromisoformat(query["asked_at"]))
    result = run_tool(ctx, "find_leads", {"product": query.get("product", "PL"), "high_value_only": True, "whatsapp_reachable_only": True, "limit": 5})
    assert result["ok"], result
    return result["data"]


def test_top_five(conn):
    assert [x["customer_id"] for x in leads_for(conn, TOP_FIVE)["leads"]] == TOP_FIVE["expected_list"]


def test_everyone_left_out_has_the_right_reason(conn):
    ctx = context(conn, TOP_FIVE["rm"], now=BEFORE_CALL)
    outcome = ranking.rank(repo.customers(conn, ctx.portfolios, ctx.now), ranking.Filters(tier="1", channel="whatsapp", limit=5, period_end=ctx.period_end),
                           ctx.rules, ctx.now)
    left = {c.id: code for c, code in outcome["left_out"]}
    assert {c: left.get(c) for c in TOP_FIVE["expected_left_out"]} == TOP_FIVE["expected_left_out"]


def test_fewer_than_five_is_not_padded(conn):
    assert [x["customer_id"] for x in leads_for(conn, FEWER)["leads"]] == FEWER["expected_list"]


def test_points_add_up(conn):
    for lead in leads_for(conn, TOP_FIVE)["leads"]:
        assert lead["points"] == pytest.approx(sum(p["points"] for p in lead["breakdown"]), abs=0.05)


def test_another_portfolio_reveals_nothing(conn):
    ctx = context(conn, "RM01", now=BEFORE_CALL)
    before = conn.execute("SELECT count(*) AS n FROM crm.audit_event WHERE event = 'access_denied'").fetchone()["n"]
    result = run_tool(ctx, "find_leads", {"product": "PL", "portfolio_owner": "Arjun Rao"})
    assert result["error"] == "access_denied" and "data" not in result
    assert run_tool(ctx, "get_customer_profile", {"customer_id": "C18"})["error"] == "not_found"
    assert run_tool(ctx, "find_customer", {"name": "Geeta Saxena"})["data"]["matches"] == []
    after = conn.execute("SELECT count(*) AS n FROM crm.audit_event WHERE event = 'access_denied'").fetchone()["n"]
    assert after - before == 2


def test_every_draft_passes_its_checks(conn):
    ctx = context(conn, "RM01", now=BEFORE_CALL)
    result = run_tool(ctx, "draft_messages", {"customer_ids": TOP_FIVE["expected_list"], "product": "PL"})
    assert [d["status"] for d in result["data"]["drafts"]] == ["draft"] * 5
    for draft in result["data"]["drafts"]:
        assert draft["name"].split()[0] in draft["message"] and "CBI Bank" in draft["message"]


@pytest.mark.parametrize("text,rule", [
    ("Hi Rohan, this is Neha from CBI Bank. Your loan is pre-approved! Shall we talk?", "approval"),
    ("Hi Rohan, this is Neha from CBI Bank. We can do 10.5% for you, interested?", "rate"),
    ("Hi Rohan, this is Neha from CBI Bank. With your salary this is easy, shall we talk?", "financial_data"),
    ("Hi Rohan, this is Neha from CBI Bank. Shall we talk about 25 lakh?", "unsupported_number"),
    ("Hi Rohan, this is Neha from CBI Bank. How is your wife? Shall we talk?", "third_party"),
])
def test_unsupported_wording_is_blocked(conn, text, rule):
    ctx = context(conn, "RM01", now=BEFORE_CALL)
    data = run_tool(ctx, "check_message", {"customer_id": "C01", "text": text})["data"]
    assert not data["allowed"] and rule in [p["rule"] for p in data["problems"]]


def test_bad_tool_input_is_an_error_not_a_crash(conn):
    ctx = context(conn, "RM01", now=BEFORE_CALL)
    for args in ({}, {"product": "CAR"}, {"product": "PL", "limit": "five"}, {"product": "PL", "sql": "drop"}):
        assert run_tool(ctx, "find_leads", args)["error"] == "bad_input"
    assert run_tool(ctx, "delete_everything", {})["error"] == "unknown_tool"
