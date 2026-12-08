"""Next best action: the one thing to do for a customer now, with why, how and what to press.

A fixed order, so the same records always give the same advice and the RM can predict it.
Service comes before selling."""
from __future__ import annotations

from calendar import monthrange
from datetime import datetime, timedelta

from . import actions
from .calc import rupees
from .catalogue import NOUN, QUESTION, a
from .likelihood import score
from .messaging import blocked_reason
from .models import Customer

ORDER = ("promise", "application", "renewal", "asked", "unblock", "likely", "check_in")
GROUP = {"promise": "Keep a promise", "application": "Finish an application", "renewal": "Renewal due",
         "asked": "They asked", "unblock": "Get what is missing", "likely": "Likely: ask a question",
         "check_in": "Check in"}
# Held back for these reasons, there is nothing for the RM to fetch or fix.
NOTHING_TO_DO = ("messaged_recently", "needed_after_period", "prefers_secured")


def next_actions(c: Customer, results: dict, rules: dict, now: datetime, rm_name: str,
                 limit: int = 3) -> list[dict]:
    today, found = now.date(), []

    def add(kind: str, title: str, why: list[str], how: str, product: str | None = None, weight: float = 0,
            buttons: list | None = None, say: str | None = None) -> None:
        found.append({"kind": kind, "group": GROUP[kind], "title": title, "why": why, "how": how, "product": product,
                      "weight": weight, "buttons": buttons or [], "say": say})

    for p in c.promises:
        if p.due_on <= today + timedelta(days=1):
            late = "overdue since" if p.due_on < today else "due"
            add("promise", f"Keep your promise: {p.what}", [f"You told them, {late} {actions.day(p.due_on)}."], "call", p.product,
                weight=(today - p.due_on).days)
    for app in c.open_applications:
        step = app["next_action"] or "Follow up"
        add("application", f"{step} for the {NOUN.get(app['product'], 'open')} application",
            [f"Opened {actions.day(app['opened_on'])}, with {app['case_owner']}."], "call", app["product"],
            buttons=[actions._remind("Remind me today", f"{step}: {NOUN.get(app['product'], 'open')} application", today)])
    if c.kyc_valid_until and c.kyc_valid_until <= today + timedelta(days=30):
        verb = "expired" if c.kyc_valid_until < today else "expires"
        add("renewal", "Renew KYC", [f"KYC {verb} {actions.day(c.kyc_valid_until)}."], "call",
            buttons=[actions._remind("Remind me today", "Renew KYC", today)])
    for d in c.deposits:
        if d.closed_on is None and d.matures_on and today <= d.matures_on <= today + timedelta(days=30):
            add("renewal", f"Talk about the deposit maturing {actions.day(d.matures_on)}", [f"{rupees(d.amount)} is due back."],
                "call", "TD", weight=d.amount, buttons=[actions._remind("Remind me today", "Discuss renewing the deposit", today)])

    promised = {p.product for p in c.promises}
    open_for = {x["product"] for x in c.open_applications}
    for product, result in results.items():
        if product in open_for:
            continue
        if result.disposition == "recommendable":
            blocked = blocked_reason(c, result, rules, now)
            if result.basis and result.basis.needed_on and result.basis.needed_on > today.replace(day=monthrange(today.year, today.month)[1]):
                blocked = "needed_after_period"
            how = "call" if blocked else "message"
            points = score(c, result, rules, now)
            if blocked == "messaged_recently":
                continue
            if result.intent == "likely":
                why = [f"{p['label']}: {p['detail']}" for p in points.parts]
                add("likely", f"Ask: {QUESTION[product]}", why, how, product, weight=points.total,
                    buttons=[actions._remind("Remind me today", f"Ask about {a(product)}", today)])
            elif blocked is None and product not in promised:
                basis = result.basis
                add("asked", f"Discuss {a(product)}", [f"They said: “{basis.quote}”"] if basis else [], how, product,
                    weight=points.total, buttons=[actions._remind("Remind me today", f"Discuss {a(product)}", today)])
            elif blocked and blocked not in NOTHING_TO_DO:
                told = actions.explain(c, blocked, result, rules, now, rm_name)
                add("unblock", told["next"], told["facts"], "call", product, weight=points.total,
                    buttons=told["buttons"], say=told["say"])
        elif result.disposition == "needs_information" and (result.evidence or result.intent):
            told = actions.explain(c, result.reason, result, rules, now, rm_name)
            if result.evidence:
                add("unblock", told["next"], told["facts"], "call", product, buttons=told["buttons"], say=told["say"])
    quiet = (today - c.last_contact.date()).days if c.last_contact else None
    if quiet is not None and quiet >= 90:
        add("check_in", "Call to check in", [f"No contact for {quiet} days."], "call", weight=quiet,
            buttons=[actions._remind("Remind me today", "Call to check in", today)])

    found.sort(key=lambda x: (ORDER.index(x["kind"]), -x["weight"]))
    return found[:limit]
