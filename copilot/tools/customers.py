"""Looking up one customer: who they are, what they said, what their account shows and what suits them."""
from __future__ import annotations

from datetime import timedelta

from .. import repo
from ..domain import actions, messaging, nba, rules as suitability
from ..domain.calc import age_on, emi, rupees
from ..domain.catalogue import PRODUCTS, QUESTION
from ..domain.likelihood import CATEGORY_WORDS, purpose_payments, score
from ..domain.signals import ended_emis
from .leads import LEFT_OUT_WORDS, headline, source
from .registry import Context, ToolError, tool

ID = {"customer_id": {"type": "string", "description": "From find_customer or find_leads"}}
TIERS = {"1": "High value", "2": "Mid value", "3": "Standard", "insufficient_history": "New customer"}


@tool("find_customer", "Look up a customer in the RM's portfolio by name, to get the customer_id.",
      {"name": {"type": "string"}}, ["name"],
      title="Looked up the customer", summary=lambda d: f"{len(d['matches'])} match")
def find_customer(ctx: Context, name: str) -> dict:
    return {"matches": repo.find_by_name(ctx.conn, ctx.portfolios, name)}


@tool("get_customer_profile",
      "Profile of one customer: work, value tier, holdings, open applications, promises and recent conversations.",
      ID, ["customer_id"],
      title="Read the customer profile")
def get_customer_profile(ctx: Context, customer_id: str) -> dict:
    c = ctx.customer(customer_id)
    held = [d for d in c.deposits if d.closed_on is None]
    return {"customer_id": c.id, "name": c.name, "age": age_on(c.dob, ctx.now.date()), "work_type": c.work_type,
            "value_tier": TIERS[c.tier], "relationship_value": rupees(c.relationship_value or 0), "language": c.language,
            "fixed_deposits": [{"amount": rupees(d.amount), "ownership": "sole" if d.sole else "joint", "lien": d.lien,
                                "matures_on": d.matures_on} for d in held],
            "held_elsewhere": {"reviewed_on": c.holdings_reviewed_on,
                               "items": [{"what": h.label, "amount": rupees(h.amount) if h.amount else None,
                                          "source": "Credit check" if h.source == "credit_bureau" else "Told the RM",
                                          "recorded_on": h.recorded_on} for h in c.elsewhere]},
            "open_applications": c.open_applications,
            "promises": [{"what": p.what, "due_on": p.due_on} for p in c.promises],
            "conversations": repo.interactions(ctx.conn, c.id, ctx.now, 6),
            "unconfirmed_statements": [{"quote": f.quote, "product": f.product, "kind": f.kind}
                                       for f in c.facts if f.status == "proposed"]}


@tool("get_transaction_insights",
      "What the customer's account transactions show: income pattern, repayments, finished loans and larger payments "
      "that may sit behind a plan. A pattern is a prompt for a question, never proof of a need.",
      ID, ["customer_id"],
      title="Read account activity", summary=lambda d: f"{len(d['larger_payments'])} larger payments, {len(d['finished_repayments'])} finished repayments")
def get_transaction_insights(ctx: Context, customer_id: str) -> dict:
    c, today = ctx.customer(customer_id), ctx.now.date()
    recent = [p for p in c.payments if (today - p.posted_on).days <= 92]
    income = [p for p in recent if p.category in ("salary", "business_income", "professional_fees")]
    emis = [p for p in recent if p.category == "emi" and (today - p.posted_on).days <= 40]
    larger = purpose_payments(c.payments, today, ctx.rules["likelihood"]["payment_days"])
    return {"customer_id": c.id, "has_transaction_data": bool(c.payments),
            "income_last_3_months": {"credits": len(income),
                                     "average": rupees(sum(p.amount for p in income) / len(income)) if income else None},
            "current_repayments": [{"to": p.counterparty, "amount": rupees(-p.amount)} for p in emis],
            "finished_repayments": [{"what": name, "last_paid": day} for name, day in ended_emis(c.payments, today)],
            "larger_payments": [{"date": p.posted_on, "amount": rupees(-p.amount), "payee": p.counterparty,
                                 "category": CATEGORY_WORDS[p.category]} for p in larger[:8]]}


def _suitable(data: dict) -> str:
    ready = [p["name"] for p in data["products"] if p["status"] == "recommendable"]
    return "Suitable now: " + ", ".join(ready) if ready else "Nothing to pitch"


@tool("recommend_products",
      "Run the suitability rules for all products for one customer. Returns what to discuss first, what is blocked or "
      "needs information, every rule checked, and private notes for the RM. Use for 'what should I discuss with X'.",
      ID, ["customer_id"],
      title="Checked product rules", summary=_suitable)
def recommend_products(ctx: Context, customer_id: str) -> dict:
    c, today = ctx.customer(customer_id), ctx.now.date()
    names = repo.product_names(ctx.conn)
    results = {p: suitability.assess(c, p, ctx.rules, ctx.now, ctx.period_end) for p in PRODUCTS}
    band_order = {"high": 0, "medium": 1, "low": 2, None: 3}
    ranked = sorted(results.values(), key=lambda r: (r.disposition != "recommendable", not r.promise, band_order[r.band]))
    products = []
    for r in ranked:
        basis, raised = r.basis, suitability.on_record(c, r.product, r.signals)
        item = {"product": r.product, "name": names[r.product], "status": r.disposition, "band": r.band, "intent": r.intent,
                "ask": QUESTION[r.product] if r.intent == "likely" else None,
                "raised": bool(r.evidence) or raised,
                "reason": headline(r, today) if r.disposition == "recommendable" else LEFT_OUT_WORDS.get(r.reason, r.reason),
                "evidence": source(basis, today),
                "checks": [{"rule": k.name, "passed": k.passed, "detail": k.detail} for k in r.checks]}
        if r.disposition == "recommendable":
            points = score(c, r, ctx.rules, ctx.now)
            item["points"], item["breakdown"] = points.total, points.parts
            blocked = messaging.blocked_reason(c, r, ctx.rules, ctx.now)
            if basis and basis.needed_on and basis.needed_on > ctx.period_end:
                blocked = "needed_after_period"
            item["held_back"] = LEFT_OUT_WORDS.get(blocked, blocked) if blocked else None
            held_code = blocked
        else:
            # Advice is worth showing only where the customer has actually raised the product.
            held_code = r.reason if raised and r.reason != "no_need" else None
        if held_code:
            item["next_best"] = actions.explain(c, held_code, r, ctx.rules, ctx.now, ctx.rm["name"])
        if r.product == "PL" and r.disposition == "recommendable" and basis and basis.amount and basis.term_months:
            rate = ctx.rules["PL"]["illustration_rate_pct"]
            item["illustration"] = {"amount": rupees(basis.amount), "months": basis.term_months, "annual_rate_pct": rate,
                                    "emi": rupees(emi(basis.amount, basis.term_months, rate)),
                                    "note": "Illustration, not an approval"}
        products.append(item)
    # A due promise is shown first even when the product cannot be pitched.
    due = [{"what": p.what, "due_on": p.due_on, "product": p.product} for p in c.promises
           if p.due_on <= today + timedelta(days=1)]
    return {"customer_id": c.id, "name": c.name, "promises_due": due, "products": products,
            "next_actions": nba.next_actions(c, results, ctx.rules, ctx.now, ctx.rm["name"]),
            "rm_notes": suitability.rm_notes(c, results, ctx.now), "rule_version": ctx.rule_version}


@tool("search_notes", "Search the words in notes and call transcripts of the RM's own customers.",
      {"words": {"type": "string", "description": "Words to look for, for example: kitchen renovation"}}, ["words"],
      title="Searched notes", summary=lambda d: f"{len(d['matches'])} notes found")
def search_notes(ctx: Context, words: str) -> dict:
    return {"matches": repo.search_notes(ctx.conn, ctx.portfolios, words, ctx.now)}


@tool("get_relationships", "Family, employer and business links of a customer that may be used in a sales conversation.",
      ID, ["customer_id"],
      title="Looked at relationships")
def get_relationships(ctx: Context, customer_id: str) -> dict:
    c = ctx.customer(customer_id)
    return {"customer_id": c.id, "name": c.name, "links": repo.relationships(ctx.conn, ctx.portfolios, c.id),
            "note": "Context only. A link never makes anyone eligible and is never mentioned in a message."}


@tool("get_todays_tasks", "The RM's open promises and follow-ups, most urgent first.",
      title="Checked your tasks", summary=lambda d: f"{len(d['tasks'])} open")
def get_todays_tasks(ctx: Context) -> dict:
    today = ctx.now.date()
    return {"tasks": [{**t, "urgency": "overdue" if t["due_on"] < today else "due_today" if t["due_on"] == today else "upcoming"}
                      for t in repo.tasks(ctx.conn, ctx.rm["rm_id"], ctx.now)]}


@tool("calculate_emi", "Monthly instalment for an illustration. Always use this instead of working it out yourself.",
      {"amount": {"type": "number"}, "months": {"type": "integer"}}, ["amount", "months"],
      title="Calculated the EMI")
def calculate_emi(ctx: Context, amount: float, months: int) -> dict:
    limits = ctx.rules["PL"]
    if not (limits["min_amount"] <= amount <= limits["max_amount"]
            and limits["min_term_months"] <= months <= limits["max_term_months"]):
        raise ToolError("out_of_range", f"Amount {rupees(limits['min_amount'])} to {rupees(limits['max_amount'])}, "
                                        f"term {limits['min_term_months']} to {limits['max_term_months']} months.")
    rate = limits["illustration_rate_pct"]
    value = emi(amount, months, rate)
    return {"emi": rupees(value), "total_repaid": rupees(value * months), "annual_rate_pct": rate,
            "note": "Illustration, not an approval"}
