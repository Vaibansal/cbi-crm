"""Leads from records (Likely), next best actions and outcomes: the promises the design document makes."""
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from copilot import repo
from copilot.api import app
from copilot.domain import messaging, nba, rules as suitability, signals
from copilot.domain.catalogue import PRODUCTS
from copilot.tools import context, run_tool

client = TestClient(app)
NEHA, ARJUN = {"X-RM-ID": "RM01"}, {"X-RM-ID": "RM02"}


def leads(ctx, product, limit=5):
    return run_tool(ctx, "find_leads", {"product": product, "limit": limit, "whatsapp_reachable_only": True})["data"]["leads"]


@pytest.mark.parametrize("product", PRODUCTS)
def test_every_likely_lead_has_enough_signals_and_is_never_high(conn, product):
    ctx = context(conn, "RM01")
    for lead in leads(ctx, product, limit=20):
        if lead["intent"] != "likely":
            continue
        result = suitability.assess(ctx.customer(lead["customer_id"]), product, ctx.rules, ctx.now, ctx.period_end)
        assert signals.enough(result.signals), lead["name"]
        assert lead["band"] in ("medium", "low") and lead["evidence"] is None and lead["ask"]


@pytest.mark.parametrize("product", PRODUCTS)
def test_a_message_to_a_likely_lead_never_says_what_we_saw(conn, product):
    ctx = context(conn, "RM01")
    ids = [x["customer_id"] for x in leads(ctx, product) if x["intent"] == "likely"]
    if not ids:
        pytest.skip("no likely lead for this product in this book")
    for draft in run_tool(ctx, "draft_messages", {"customer_ids": ids, "product": product})["data"]["drafts"]:
        assert draft["status"] == "draft", draft
        assert not re.search(messaging.REVEALS, draft["message"], re.I), draft["message"]


def test_wording_that_hints_at_a_pattern_is_blocked(conn):
    ctx = context(conn, "RM01")
    lead = next(x for x in leads(ctx, "AL") if x["intent"] == "likely")
    text = f"Hi, {ctx.rm['name'].split()[0]} from CBI Bank. I saw you paid a car dealer. Shall we talk?"
    data = run_tool(ctx, "check_message", {"customer_id": lead["customer_id"], "text": text, "product": "AL"})["data"]
    assert "reveals_pattern" in [p["rule"] for p in data["problems"]]


def test_no_second_offer_within_the_gap(conn):
    ctx = context(conn, "RM01")
    lead = next(x for x in leads(ctx, "AL"))
    customer = ctx.customer(lead["customer_id"])
    result = suitability.assess(customer, "AL", ctx.rules, ctx.now, ctx.period_end)
    gap = ctx.rules["offer_gap_days"]
    customer.last_offer = ctx.now.date() - timedelta(days=gap - 1)
    assert messaging.blocked_reason(customer, result, ctx.rules, ctx.now) == "messaged_recently"
    customer.last_offer = ctx.now.date() - timedelta(days=gap + 1)
    assert messaging.blocked_reason(customer, result, ctx.rules, ctx.now) is None


def test_not_interested_takes_the_product_off_the_list(conn):
    ctx = context(conn, "RM01")
    lead = leads(ctx, "AL")[0]
    assert repo.save_outcome(conn, "RM02", lead["recommendation_id"], "not_interested", ctx.now) is None
    assert repo.save_outcome(conn, "RM01", lead["recommendation_id"], "not_interested", ctx.now)
    assert lead["customer_id"] not in [x["customer_id"] for x in leads(ctx, "AL", limit=20)]


def test_next_actions_follow_the_fixed_order(conn):
    ctx = context(conn, "RM01")
    for c in repo.customers(conn, ctx.portfolios, ctx.now):
        results = {p: suitability.assess(c, p, ctx.rules, ctx.now, ctx.period_end) for p in PRODUCTS}
        kinds = [a["kind"] for a in nba.next_actions(c, results, ctx.rules, ctx.now, ctx.rm["name"])]
        assert kinds == sorted(kinds, key=nba.ORDER.index), (c.id, kinds)


def test_the_day_plan_is_ordered_and_no_kind_fills_it(conn):
    plan = run_tool(context(conn, "RM01"), "plan_my_day", {"limit": 20})["data"]
    kinds = [a["kind"] for a in plan["actions"]]
    assert kinds[0] == "promise" and kinds == sorted(kinds, key=nba.ORDER.index)
    assert all(kinds.count(k) <= 3 for k in kinds)


def test_outcomes_are_recorded_only_for_your_own_suggestions():
    found = client.post("/api/ask", headers=NEHA, json={"session_id": "outcome", "question": "Top auto loan leads", "use_ai": False})
    rec = re.search(r'"recommendation_id": ?"([^"]+)"', found.text).group(1)
    url = f"/api/recommendations/{rec}/outcome"
    assert client.post(url, headers=ARJUN, json={"outcome": "spoke"}).status_code == 404
    assert client.post(url, headers=NEHA, json={"outcome": "maybe"}).status_code == 400
    assert client.post(url, headers=NEHA, json={"outcome": "spoke"}).json() == {"done": "Recorded: spoken to"}
