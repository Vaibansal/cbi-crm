"""The RM's whole book in one read: what the dashboard and the customer table show and filter.

It applies the same rules and likelihood points as the assistant, so the screens can never disagree with the chat."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from . import repo
from .domain import messaging, rules as suitability
from .domain.calc import age_on
from .domain.rules import salary_credit_months
from .domain.likelihood import CATEGORY_WORDS, purpose_payments, score
from .tools.leads import LEFT_OUT_WORDS, headline
from .tools.registry import Context


def relationship(series: dict[str, dict[str, float]], months: list[str]) -> dict:
    """series: month -> kind of product -> balance. Value today is everything held plus everything owed to the bank."""
    held = lambda m: series.get(m, {}).get("deposit", 0) + series.get(m, {}).get("investment", 0)
    now = series.get(months[-1], {}) if months else {}
    recent = [held(m) for m in months[-3:] if m in series]
    return {"relationship_value": sum(now.values()), "deposits": now.get("deposit", 0), "investments": now.get("investment", 0),
            "loans": now.get("loan", 0), "cards": now.get("card", 0),
            "average_balance": sum(recent) / len(recent) if recent else 0}


def by_customer(rows: list[dict]) -> dict:
    out = defaultdict(lambda: defaultdict(dict))
    for row in rows:
        out[row["customer_id"]][row["month_end"].isoformat()][row["kind"]] = row["balance"]
    return out


def overview(ctx: Context) -> dict:
    today = ctx.now.date()
    customers = repo.customers(ctx.conn, ctx.portfolios, ctx.now)
    history = by_customer(repo.balance_history(ctx.conn, [c.id for c in customers]))
    months = sorted({m for series in history.values() for m in series})[-12:]

    rows = []
    for c in customers:
        products = {}
        for product in suitability.RECOMMENDABLE:
            result = suitability.assess(c, product, ctx.rules, ctx.now, ctx.period_end)
            item = {"status": result.disposition, "band": result.band, "points": None,
                    "reason": headline(result, today) if result.disposition == "recommendable"
                    else LEFT_OUT_WORDS.get(result.reason, result.reason)}
            if result.disposition == "recommendable":
                item["points"] = score(c, result, ctx.rules, ctx.now).total
                # The same two tests a search applies: wanted within the month, and a message may be sent.
                item["this_month"] = not (result.basis and result.basis.needed_on and result.basis.needed_on > ctx.period_end)
                item["reachable"] = messaging.route(c, result, ctx.rules, ctx.templates, ctx.now)[1] is None
            products[product] = item
        spend = defaultdict(float)
        for payment in purpose_payments(c.payments, today, 90):
            spend[CATEGORY_WORDS[payment.category]] -= payment.amount
        maturing = sorted((d for d in c.deposits if d.closed_on is None and d.matures_on
                           and today <= d.matures_on <= today + timedelta(days=60)), key=lambda d: d.matures_on)
        rows.append({
            "customer_id": c.id, "name": c.name, "age": age_on(c.dob, today), "work_type": c.work_type,
            "segment": c.segment, "tier": c.tier, **relationship(history[c.id], months), "credit_score": c.credit_score or None,
            "whatsapp": bool(c.permissions.get("marketing")),
            "days_since_contact": (today - c.last_contact.date()).days if c.last_contact else None,
            "products": products, "spend": spend,
            "balances": [sum(history[c.id].get(m, {}).values()) for m in months],
            "promise": min((p.due_on for p in c.promises), default=None),
            "maturity": {"on": maturing[0].matures_on, "amount": maturing[0].amount} if maturing else None,
        })
    return {"months": months, "customers": rows, "today": today, "rule_version": ctx.rule_version}


def customer_360(ctx: Context, customer_id: str) -> dict:
    """What the 360 view adds to the assistant's tools: the records behind them."""
    c, today = ctx.customer(customer_id), ctx.now.date()
    history = by_customer(repo.balance_history(ctx.conn, [c.id]))[c.id]
    months = sorted(history)[-12:]
    credits = salary_credit_months(c, today)
    drafts = ctx.conn.execute("""SELECT d.draft_id, d.status, d.route, d.created_at, coalesce(d.edited_body, d.body) AS message
        FROM crm.message_draft d JOIN crm.recommendation r USING (recommendation_id) JOIN crm.query_run q USING (run_id)
        WHERE r.customer_id = %s AND q.rm_id = %s ORDER BY d.created_at DESC, d.ctid DESC LIMIT 5""",
                              [c.id, ctx.rm["rm_id"]]).fetchall()
    return {
        "money": {**relationship(history, months), "tier": c.tier, "salary_credit_months": credits, "credit_score": c.credit_score or None,
                  "credit_checked_on": c.credit_checked_on if c.credit_score else None, "monthly_debt": c.monthly_debt,
                  "salary_net_monthly": c.salary_net_monthly, "salary_verified_on": c.salary_verified_on,
                  "owner_income": c.owner_income, "business_since": c.business_since, "kyc_valid_until": c.kyc_valid_until,
                  "segment": c.segment},
        "permissions": c.permissions,
        "holdings": repo.holdings(ctx.conn, c.id),
        "balances": [{"month": m, "balance": sum(history[m].values()),
                      "held": history[m].get("deposit", 0) + history[m].get("investment", 0)} for m in months],
        "transactions": repo.transactions(ctx.conn, c.id, ctx.now),
        "statements": [{"quote": f.quote, "kind": f.kind, "product": f.product, "status": f.status,
                        "channel": f.channel, "said_at": f.stated_at}
                       for f in sorted(c.facts, key=lambda f: f.stated_at, reverse=True)],
        "messages": drafts, "today": today,
        "can_message": {p: messaging.route(c, suitability.assess(c, p, ctx.rules, ctx.now, ctx.period_end),
                                           ctx.rules, ctx.templates, ctx.now)[1] is None
                        for p in suitability.RECOMMENDABLE},
    }
