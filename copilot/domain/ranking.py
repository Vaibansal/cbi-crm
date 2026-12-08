"""Turns a request for leads into a ranked list, and says why everyone else was left out."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime

from .likelihood import CATEGORY_WORDS, Score, purpose_payments, score
from .signals import ended_emis, enough
from .messaging import blocked_reason
from .models import Customer
from .rules import Assessment, assess, rm_notes


@dataclass
class Filters:
    product: str = "PL"
    tier: str | None = "1"        # "high value" means tier 1; None means any tier
    period_end: date | None = None
    limit: int = 5
    channel: str | None = "whatsapp"
    work_types: list[str] | None = None
    min_band: str | None = None   # "high" keeps only the high band

    def as_dict(self) -> dict:
        return {k: (v.isoformat() if isinstance(v, date) else v) for k, v in asdict(self).items()}


@dataclass
class Lead:
    customer: Customer
    result: Assessment
    score: Score
    notes: list[dict]


def rank(customers: list[Customer], filters: Filters, rules: dict, now: datetime) -> dict:
    period_end = filters.period_end
    qualified: list[Lead] = []
    left_out: list[tuple[Customer, str]] = []
    funnel = {"in_portfolio": len(customers), "after_value_filter": 0, "suitable": 0, "likely": 0, "reachable": 0, "returned": 0}

    for c in customers:
        wrong_tier = filters.tier and c.tier != filters.tier
        wrong_work = filters.work_types and c.work_type not in filters.work_types
        if not wrong_tier and not wrong_work:
            funnel["after_value_filter"] += 1
        result = assess(c, filters.product, rules, now, period_end)
        # Only people with a reason on record for this product are worth explaining.
        on_record = (any(f.product == filters.product for f in c.facts)
                     or any(a["product"] == filters.product for a in c.open_applications) or enough(result.signals))

        reason = None
        if wrong_work:
            reason = "work_type"
        elif wrong_tier:
            reason = f"tier_{c.tier}"
        elif result.disposition != "recommendable":
            reason = result.reason
        elif filters.min_band == "high" and result.band != "high":
            reason = "below_band"
        elif result.basis and result.basis.needed_on and result.basis.needed_on > period_end:
            reason = "needed_after_period"
        if reason:
            if on_record:
                left_out.append((c, reason))
            continue
        funnel["suitable"] += 1
        funnel["likely"] += result.intent == "likely"

        if filters.channel == "whatsapp":
            if blocked := blocked_reason(c, result, rules, now):
                left_out.append((c, blocked))
                continue
        funnel["reachable"] += 1
        everything = {p: result if p == filters.product else assess(c, p, rules, now, period_end) for p in ("PL", "TD")}
        qualified.append(Lead(c, result, score(c, result, rules, now), rm_notes(c, everything, now)))

    qualified.sort(key=lambda l: (-l.score.total,
                                  l.result.promise.due_on if l.result.promise else date.max,
                                  -(l.result.basis.stated_at.timestamp() if l.result.basis else 0),
                                  -max((s.on.toordinal() for s in l.result.signals if s.on), default=0),
                                  -(l.customer.relationship_value or 0),
                                  l.customer.id))
    leads = qualified[:filters.limit]
    left_out += [(l.customer, "below_top_n") for l in qualified[filters.limit:]]
    funnel["returned"] = len(leads)
    return {"leads": leads, "left_out": left_out, "funnel": funnel}


DISCOVERY = {
    "home_improvement": "Is there work going on at home that you are planning to pay for?",
    "wedding_services": "Is there a family occasion coming up that you are planning for?",
    "jewellery": "Is there a family occasion coming up that you are planning for?",
    "education": "Are there study costs coming up this year?",
    "moving_services": "Are you moving soon?",
    "medical": "Ask how things are. Do not raise the payment or suggest a product.",
    "travel": "Any bigger travel plans this year?",
}


def worth_exploring(customers: list[Customer], rules: dict, now: datetime, period_end: date, limit: int = 5) -> list[dict]:
    """High-value customers with no stated need. A question to ask, never a pitch."""
    today, rows = now.date(), []
    for c in customers:
        if c.tier != "1" or assess(c, "PL", rules, now, period_end).disposition != "no_current_recommendation":
            continue
        payments = purpose_payments(c.payments, today, rules["likelihood"]["payment_days"])
        payments = [p for p in payments if p.category != "medical"]
        ended = ended_emis(c.payments, today)
        if payments:
            signal = f"Paid {payments[0].counterparty} ({CATEGORY_WORDS[payments[0].category]}) on {payments[0].posted_on.day} {payments[0].posted_on:%B}"
            question, strength = DISCOVERY[payments[0].category], 2
        elif ended:
            signal, question, strength = f"{ended[0][0]} ended after {ended[0][1]:%B}", "Now that the repayment is done, are there other plans?", 1
        else:
            signal, question, strength = "No recent signal", "How are your plans for the year looking?", 0
        quiet = (today - c.last_contact.date()).days if c.last_contact else 999
        rows.append((strength, quiet, {"customer_id": c.id, "name": c.name, "signal": signal, "question": question, "days_since_contact": quiet}))
    rows.sort(key=lambda r: (-r[0], -r[1]))
    return [r[2] for r in rows[:limit]]
