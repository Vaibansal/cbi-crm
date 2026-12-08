"""Finding and ranking leads."""
from __future__ import annotations

import time
from datetime import date

from .. import repo
from ..domain import actions, ranking, rules as suitability
from ..domain.messaging import PURPOSE_WORDS
from .registry import Context, ToolError, tool

LEFT_OUT_WORDS = {
    "open_application": "Application already in progress", "no_whatsapp_permission": "Has not agreed to WhatsApp",
    "no_approved_template": "No approved wording for this reason", "income_stale": "Needs recent salary slips",
    "income_year_missing": "One year of income is missing", "score_stale": "Credit check is out of date",
    "use_unknown": "Unclear if the money is for the business", "term_too_long": "Term runs past the age limit",
    "amount_unaffordable": "Amount is too high for their income", "amount_above_limit": "Amount is above the possible limit",
    "needed_after_period": "Needs the money later", "customer_refused": "Declined", "customer_deferred": "Asked to wait",
    "prefers_secured": "Prefers borrowing against a deposit", "business_use": "Money is for the business",
    "no_need": "No current need", "score_low": "Credit score below the minimum", "late_payment": "Late payment on record",
    "income_low": "Income below the minimum", "age_limit": "Outside the age limits", "debt_high": "Existing repayments are too high",
    "history_short": "Not long enough in business", "not_resident": "Not a resident", "tier_2": "Outside high value",
    "tier_3": "Outside high value", "tier_insufficient_history": "Too new to be ranked by value", "below_top_n": "Qualifies, just below the cut",
    "work_type": "Different work type", "below_band": "Interest is not recent enough", "kyc_expired": "KYC has expired",
    "lump_sum_unknown": "Lump sum not confirmed", "no_eligible_deposit": "No deposit to borrow against",
}
# Ordered so the cases closest to qualifying come first.
LEFT_OUT_ORDER = ["below_top_n", "open_application", "no_whatsapp_permission", "no_approved_template", "income_stale",
                  "income_year_missing", "score_stale", "use_unknown", "term_too_long", "amount_unaffordable",
                  "tier_2", "needed_after_period"]


def when(day: date, today: date) -> str:
    return {0: "today", 1: "tomorrow", -1: "yesterday"}.get((day - today).days, f"{day.day} {day:%B}")


def headline(result, today: date) -> str:
    """One line saying why this customer, built from records rather than written by a model."""
    basis = result.basis
    purpose = PURPOSE_WORDS.get(basis.purpose if basis else None, "a personal need").replace("your ", "their ")
    if result.promise:
        timing = "overdue since" if result.promise.due_on < today else "due"
        return f"You promised: {result.promise.what} ({timing} {when(result.promise.due_on, today)})"
    if result.reason == "recent_interest" and basis:
        return f"Asked about {purpose}, {when(basis.stated_at.date(), today)}"
    if result.product == "TD" and basis:
        term = f" for {basis.term_months} months" if basis.term_months else ""
        return f"Wants to place a lump sum{term}"
    if result.product == "OD" and result.reason == "matching_need":
        return "Needs money, and holds a deposit it could be borrowed against"
    if result.reason == "prefers_secured":
        return "Said they would rather borrow against their deposit"
    if result.reason == "deposit_matured_to_savings":
        return "A term deposit matured into savings"
    if basis and basis.needed_on:
        return f"Needs money for {purpose} by {when(basis.needed_on, today)}"
    return f"Mentioned {purpose}"


def source(fact, today: date) -> dict | None:
    if not fact:
        return None
    channel = {"call": "Call", "whatsapp": "WhatsApp", "branch": "Branch visit", "email": "Email"}[fact.channel]
    return {"quote": fact.quote, "channel": channel, "date": f"{fact.stated_at.day} {fact.stated_at:%B}", "fact_id": fact.id,
            "interaction_id": fact.interaction_id}


def search(ctx: Context, filters: ranking.Filters) -> dict:
    """Reads the RM's customers with their accounts and transactions, then applies the bank's rules and ranks them."""
    started = time.perf_counter()
    customers = repo.customers(ctx.conn, ctx.portfolios, ctx.now)
    read_ms = round((time.perf_counter() - started) * 1000)
    outcome = ranking.rank(customers, filters, ctx.rules, ctx.templates, ctx.now)
    outcome["stages"] = stages(customers, filters, outcome["funnel"], read_ms)
    return outcome


def stages(customers: list, filters: ranking.Filters, funnel: dict, read_ms: int) -> list[dict]:
    """The steps inside a search, with what survived each, so the RM can follow how the list was made."""
    payments = sum(len(c.payments) for c in customers)
    said = sum(f.status == "confirmed" for c in customers for f in c.facts)
    product = {"PL": "a personal loan", "TD": "a term deposit", "OD": "an overdraft"}[filters.product]
    who = ["high value (top tenth by relationship value)" if filters.tier else "any value"]
    if filters.work_types:
        who.append(" or ".join(w.replace("_", " ") for w in filters.work_types))
    out = [{"label": "Retrieve customer and transaction data", "count": funnel["in_portfolio"],
            "detail": f"{funnel['in_portfolio']} customers, {payments:,} transactions and {said} things customers have told you"},
           {"label": "Identify high-value customers" if filters.tier else "Apply your filters",
            "count": funnel["after_value_filter"], "detail": f"{funnel['after_value_filter']} are {', '.join(who)}"},
           {"label": "Check product suitability", "count": funnel["suitable"],
            "detail": f"{funnel['suitable']} pass the rules for {product} and have a current reason"}]
    if filters.channel == "whatsapp":
        out.append({"label": "Check contact permission", "count": funnel["reachable"],
                    "detail": f"{funnel['reachable']} may be messaged on WhatsApp"})
    out.append({"label": "Estimate likelihood and rank", "count": funnel["returned"],
                "detail": f"Top {funnel['returned']}, most likely first"})
    return out


@tool("find_leads",
      "Rank the signed-in RM's own customers for one product using the bank's rules. Returns a ranked list with the reason "
      "and points for each, the funnel, and who was left out and why. Use this for any request for a list of customers.",
      {"product": {"type": "string", "enum": ["PL", "TD", "OD"],
                   "description": "PL personal loan, TD term deposit, OD overdraft against deposit"},
       "limit": {"type": "integer", "description": "How many to return, 1 to 20. Default 5."},
       "high_value_only": {"type": "boolean", "description": "Tier 1 only. Default true."},
       "work_types": {"type": "array", "items": {"type": "string", "enum": ["salaried", "professional", "business_owner"]},
                      "description": "Restrict to these kinds of work"},
       "only_high_likelihood": {"type": "boolean", "description": "Keep the high band only"},
       "whatsapp_reachable_only": {"type": "boolean", "description": "Only customers who can be messaged on WhatsApp. Default true."},
       "needed_by": {"type": "string", "description": "Last date of the period, YYYY-MM-DD. Default: end of this month."},
       "portfolio_owner": {"type": "string", "description": "Set only if the user names another relationship manager's customers"}},
      ["product"])
def find_leads(ctx: Context, product: str, limit: int = 5, high_value_only: bool = True, work_types: list | None = None,
               only_high_likelihood: bool = False, whatsapp_reachable_only: bool = True, needed_by: str | None = None,
               portfolio_owner: str | None = None) -> dict:
    if portfolio_owner and portfolio_owner.strip().lower() not in ctx.rm["name"].lower():
        repo.audit(ctx.conn, ctx.now, ctx.rm["rm_id"], "access_denied", {"asked_for": portfolio_owner, "question": ctx.question})
        raise ToolError("access_denied", "You can only see your own customers. The request has been logged.")
    try:
        period_end = date.fromisoformat(needed_by) if needed_by else ctx.period_end
    except ValueError:
        raise ToolError("bad_input", "needed_by must be a date, YYYY-MM-DD")
    filters = ranking.Filters(product=product, tier="1" if high_value_only else None, period_end=period_end,
                              limit=max(1, min(limit, 20)), channel="whatsapp" if whatsapp_reachable_only else None,
                              work_types=work_types or None, min_band="high" if only_high_likelihood else None)
    outcome = search(ctx, filters)

    query_id = repo.save_query(ctx.conn, ctx.rm["rm_id"], ctx.now, ctx.question, filters.as_dict(), ctx.rule_version, ctx.model)
    today = ctx.now.date()
    leads = []
    for position, lead in enumerate(outcome["leads"], 1):
        c, result = lead.customer, lead.result
        rec_id = repo.save_recommendation(ctx.conn, query_id, c.id, result, position, [n["code"] for n in lead.notes],
                                          score=lead.score)
        leads.append({
            "rank": position, "customer_id": c.id, "name": c.name, "work_type": c.work_type, "tier": c.tier,
            "language": c.language, "product": product, "band": result.band, "why": headline(result, today),
            "points": lead.score.total, "breakdown": lead.score.parts, "evidence": source(result.basis, today),
            "notes": lead.notes, "route": lead.route.why if lead.route else None,
            "route_kind": lead.route.kind if lead.route else None, "recommendation_id": rec_id,
        })
    order = lambda item: (LEFT_OUT_ORDER.index(item[1]) if item[1] in LEFT_OUT_ORDER else 99, item[0].name)
    left_out = []
    for c, code in sorted(outcome["left_out"], key=order):
        item = {"customer_id": c.id, "name": c.name, "code": code, "reason": LEFT_OUT_WORDS.get(code, code), "product": product}
        if len(left_out) < 12:
            result = suitability.assess(c, product, ctx.rules, ctx.now, ctx.period_end)
            item |= actions.explain(c, code, result, ctx.rules, ctx.now, ctx.rm["name"])
        left_out.append(item)
    return {"query_id": query_id, "filters": filters.as_dict(), "rule_version": ctx.rule_version, "funnel": outcome["funnel"],
            "leads": leads, "left_out": left_out[:12], "left_out_total": len(left_out), "stages": outcome["stages"]}


@tool("find_worth_exploring",
      "High-value customers with no stated need, with a discovery question for each. Use when the user wants more names "
      "than qualify, or asks who else to speak to. These are not leads and must not be pitched.",
      {"limit": {"type": "integer"}})
def find_worth_exploring(ctx: Context, limit: int = 5) -> dict:
    customers = repo.customers(ctx.conn, ctx.portfolios, ctx.now)
    return {"customers": ranking.worth_exploring(customers, ctx.rules, ctx.now, ctx.period_end, max(1, min(limit, 20)))}
