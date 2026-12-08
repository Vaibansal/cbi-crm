"""Likelihood as points that add up, with the reason for each. Not a probability.

A trained model could replace `score` without changing anything else: it only has to
return a total and the parts that explain it."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime

from . import signals as patterns
from .models import Customer, Payment
from .rules import Assessment
from .signals import ended_emis

CATEGORY_WORDS = {
    "home_improvement": "home improvement", "wedding_services": "wedding services", "jewellery": "jewellery",
    "education": "education", "moving_services": "moving", "medical": "medical bills", "travel": "travel",
}


STRENGTH = {"open_promise": "They asked, and you promised a reply", "recent_interest": "They asked about it recently",
            "matching_need": "They told you of a need", "prefers_secured": "They said what they prefer",
            "deposit_matured_to_savings": "A deposit has just matured"}


@dataclass
class Score:
    total: float
    parts: list[dict]


def purpose_payments(payments: list[Payment], today: date, days: int, categories: list[str] | None = None) -> list[Payment]:
    wanted = categories if categories is not None else list(CATEGORY_WORDS)
    return sorted((p for p in payments if p.category in wanted and p.amount < 0 and 0 <= (today - p.posted_on).days <= days),
                  key=lambda p: p.posted_on, reverse=True)


def score(customer: Customer, result: Assessment, rules: dict, now: datetime) -> Score:
    w, today = rules["likelihood"], now.date()
    if result.intent == "likely":
        # Points for each pattern, up to the cap, so a pattern never outranks a recent request.
        room, parts = w["likely_cap"], []
        for signal in result.signals:
            worth = min(room, patterns.points(signal, rules))
            room -= worth
            parts.append({"label": signal.label, "points": worth, "detail": signal.detail})
        return Score(round(sum(p["points"] for p in parts), 1), parts)
    parts = [{"label": STRENGTH.get(result.reason, "A current need"), "points": w["band_points"][result.band], "detail": ""}]
    if result.promise:
        due_now = result.promise.due_on <= today
        parts.append({"label": "Promise due now" if due_now else "Promise due soon",
                      "points": w["promise_due_now" if due_now else "promise_due_later"],
                      "detail": f"{result.promise.what}, by {result.promise.due_on.day} {result.promise.due_on:%B}"})
    basis = result.basis
    if basis:
        age = (today - basis.stated_at.date()).days
        points = round(w["recency_points"] * max(0.0, 1 - age / w["recency_days"]), 1)
        parts.append({"label": "How recent", "points": points, "detail": "said today" if age == 0 else f"said {age} days ago"})

    support = []
    categories = w["purpose_categories"].get(basis.purpose, []) if basis else []
    if matched := purpose_payments(customer.payments, today, w["payment_days"], categories) if categories else []:
        support.append({"label": "Matching payments", "points": w["matching_payment"],
                        "detail": f"{len(matched)} payments for {CATEGORY_WORDS[matched[0].category]}, latest {matched[0].posted_on.day} {matched[0].posted_on:%B}"})
    if result.product == "PL" and (ended := ended_emis(customer.payments, today)):
        support.append({"label": "Repayment finished", "points": w["emi_ended"],
                        "detail": f"{ended[0][0]} ended after {ended[0][1]:%B}"})
    room = w["payment_cap"]
    for part in support:
        part["points"] = min(part["points"], room)
        room -= part["points"]
    parts += support
    return Score(round(sum(p["points"] for p in parts), 1), parts)
