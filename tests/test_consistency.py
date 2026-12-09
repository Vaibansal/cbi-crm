"""The demo world must agree with itself: dates, money, reasons and wording, for every customer the demo RMs can open."""
import re

from copilot import config, repo
from copilot.domain import actions, ranking, rules as suitability
from copilot.tools import context, run_tool

TODAY = config.now().date()
CODE = re.compile(r"[a-z]+_[a-z]+|\bTier \d\b")     # internal codes that must never reach an RM


def books(conn):
    for rm_id in ("RM01", "RM02"):
        ctx = context(conn, rm_id)
        yield ctx, repo.customers(conn, ctx.portfolios, ctx.now)


def test_nothing_is_dated_in_the_future(conn):
    for table, column in [("bank.txn", "posted_on"), ("crm.interaction", "occurred_at"), ("bank.application", "opened_on"),
                          ("bank.month_end_balance", "month_end"), ("bank.salary_record", "verified_on"),
                          ("bank.credit_check", "checked_on"), ("bank.contact_permission", "recorded_at"), ("crm.fact", "stated_at")]:
        latest = conn.execute(f"SELECT max({column})::date AS d FROM {table}").fetchone()["d"]
        assert latest <= TODAY, (table, latest)


def test_monthly_repayments_have_an_account_behind_them(conn):
    for _, customers in books(conn):
        owing = {r["party_id"] for r in conn.execute("""SELECT h.party_id FROM bank.account_holder h
                 JOIN bank.account a USING (account_id) JOIN config.product p USING (product_id) WHERE p.kind IN ('loan','card')""")}
        assert [c.name for c in customers if c.monthly_debt and c.id not in owing] == []


def test_relationship_value_is_everything_held_and_owed(conn):
    for ctx, customers in books(conn):
        for c in customers[:60]:
            total = sum(a["balance"] or 0 for a in repo.holdings(conn, c.id) if a["role"] == "primary" and not a["closed_on"])
            if c.relationship_value is not None:
                assert abs(total - c.relationship_value) < 1, c.name


def test_someone_paid_into_our_account_is_never_asked_to_prove_salary(conn):
    for ctx, customers in books(conn):
        for c in customers:
            result = suitability.assess(c, "PL", ctx.rules, ctx.now, ctx.period_end)
            if result.reason == "income_stale":
                assert suitability.salary_credit_months(c, TODAY) == 0, c.name


def test_every_held_back_customer_has_a_reason_and_a_next_step_in_plain_words(conn):
    for ctx, customers in books(conn):
        found = ranking.rank(customers, ranking.Filters(tier="1", channel="whatsapp", limit=5, period_end=ctx.period_end), ctx.rules, ctx.now)
        for c, code in found["left_out"]:
            result = suitability.assess(c, "PL", ctx.rules, ctx.now, ctx.period_end)
            told = actions.explain(c, code, result, ctx.rules, ctx.now, ctx.rm["name"])
            assert told["next"], (c.name, code)
            shown = " ".join([told["next"], *told["facts"], told["say"] or "", *(b["label"] for b in told["buttons"])])
            assert not CODE.search(shown), (c.name, code, shown)


def test_messages_read_like_a_person_wrote_them(conn):
    ctx = context(conn, "RM01")
    found = run_tool(ctx, "find_leads", {"product": "PL", "high_value_only": True, "whatsapp_reachable_only": True, "limit": 5})["data"]
    drafted = run_tool(ctx, "draft_messages", {"customer_ids": [x["customer_id"] for x in found["leads"]], "product": "PL"})["data"]
    for d in drafted["drafts"]:
        assert d["status"] == "draft", d
        assert "STOP" not in d["message"] and "{{" not in d["message"] and "Neha Kapoor" not in d["message"]
        assert not CODE.search(d["message"] + " ".join(d["based_on"]))


def listed(ctx, conn):
    customers = repo.customers(conn, ctx.portfolios, ctx.now)
    found = ranking.rank(customers, ranking.Filters(tier="1", channel="whatsapp", period_end=ctx.period_end, limit=20), ctx.rules, ctx.now)
    return {lead.customer.name for lead in found["leads"]}


def test_recording_consent_or_salary_slips_puts_the_customer_on_the_list(conn):
    ctx = context(conn, "RM01")
    assert not {"Sunita Rao", "Karan Malhotra"} & listed(ctx, conn)
    repo.record_whatsapp_consent(conn, "C08", "on a call", ctx.rm["name"], ctx.now)
    repo.record_salary_proof(conn, "C09", ctx.now)
    assert {"Sunita Rao", "Karan Malhotra"} <= listed(ctx, conn)
