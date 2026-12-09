"""The two most likely extensions, done without touching existing code."""
from copilot import db
from copilot.domain import rules as suitability
from copilot.tools import context, registry, run_tool


def test_a_new_tool_is_one_decorated_function(database, monkeypatch):
    monkeypatch.setattr(registry, "TOOLS", dict(registry.TOOLS))   # forget it again afterwards

    @registry.tool("count_customers", "How many customers the RM has.", title="Counted your customers",
                   summary=lambda data: f"{data['total']} in all")
    def count_customers(ctx):
        return {"total": len(ctx.book())}

    assert "count_customers" in [s["name"] for s in registry.specs()]   # the model is offered it
    with db.connect() as conn:
        result = run_tool(context(conn, "RM01"), "count_customers", {})
    assert result["ok"] and result["data"]["total"] > 0


def test_a_new_loan_needs_settings_only(database):
    with db.connect() as conn:
        ctx = context(conn, "RM01")
        gold = {**ctx.rules["AL"], "signals": [{"code": "salary_rise", "strength": "strong", "rise": 0.1}]}
        results = [suitability.assess(c, "GOLD", {**ctx.rules, "GOLD": gold}, ctx.now, ctx.period_end) for c in ctx.book()]
    assert any(r.disposition == "recommendable" and r.intent == "likely" for r in results)
    assert any(r.disposition == "exclude" for r in results)      # the same bank rules apply to it


def test_nothing_is_assumed_about_a_list(database):
    """A plain request is not narrowed to high value or WhatsApp, and says so in its filters."""
    with db.connect() as conn:
        ctx = context(conn, "RM01")
        plain = run_tool(ctx, "find_leads", {"product": "AL"})["data"]
        asked = run_tool(ctx, "find_leads", {"product": "AL", "high_value_only": True, "whatsapp_reachable_only": True})["data"]
    assert plain["filters"]["tier"] is None and plain["filters"]["channel"] is None
    assert plain["funnel"]["after_value_filter"] == plain["funnel"]["in_portfolio"]
    assert asked["filters"]["tier"] == "1" and asked["filters"]["channel"] == "whatsapp"
    assert plain["funnel"]["suitable"] > asked["funnel"]["suitable"]
    assert "left_out_total" not in plain
