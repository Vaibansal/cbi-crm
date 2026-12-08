"""WhatsApp routing and message checks. The demo simulates the WhatsApp Business Platform and sends nothing."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .models import Customer
from .rules import Assessment

BANK = "Demo Bank"
PURPOSE_HINGLISH = {"home_repairs": "ghar ke kaam", "wedding": "shaadi ke kharche", "course_fees": "course ki fees",
                    "moving": "shifting", "medical": "medical kharche", "travel": "travel plan"}
PURPOSE_WORDS = {
    "home_repairs": "the work on your home", "wedding": "the wedding expenses", "course_fees": "your course fees",
    "moving": "your upcoming move", "medical": "the medical expenses", "travel": "your travel plans",
}


@dataclass
class Route:
    kind: str                    # free_form or template
    template_id: str | None = None
    why: str = ""


def route(customer: Customer, result: Assessment, rules: dict, templates: list[dict], now: datetime) -> tuple[Route | None, str | None]:
    """Returns the route, or the reason there is none."""
    allowed = customer.permissions.get("marketing") or (result.promise and customer.permissions.get("requested_service"))
    if not allowed:
        return None, "no_whatsapp_permission"
    seen = customer.last_whatsapp_inbound
    if seen and timedelta(0) <= now - seen <= timedelta(hours=rules["reply_window_hours"]):
        return Route("free_form", why="They messaged you in the last 24 hours, so you can write freely"), None
    reason = "requested_comparison" if result.promise else (result.basis.purpose if result.basis else None)
    match = next((t for t in templates if t["reason"] == reason and t["language"] == customer.language
                  and t["product_id"] == result.product and t["status"] == "simulated_approved"), None)
    if not match:
        return None, "no_approved_template"
    return Route("template", match["template_id"], "Bank-approved wording"), None


def spoken_day(due: date, today: date, language: str) -> str:
    """"today", "tomorrow" or the day's name, the way a person would put it."""
    gap, hinglish = (due - today).days, language == "hinglish"
    if gap <= 0:
        return "aaj" if hinglish else "today"
    if gap == 1:
        return "kal" if hinglish else "tomorrow"
    return f"{due:%A}" if hinglish else f"by {due:%A}"


def template_slots(customer: Customer, result: Assessment, rm_name: str, today: date) -> dict[str, str]:
    basis = result.basis
    slots = {"name": customer.preferred_name, "rm_name": rm_name.split()[0]}
    if result.promise:
        slots["due_day"] = spoken_day(result.promise.due_on, today, customer.language)
    if basis and basis.needed_on:
        slots["needed_by"] = f"{basis.needed_on.day} {basis.needed_on:%B}"
    return slots


def render(body: str, slots: dict[str, str]) -> str:
    return re.sub(r"\{\{(\w+)\}\}", lambda m: slots[m.group(1)], body)


def plain_message(customer: Customer, result: Assessment, rm_name: str) -> str:
    """Free-form text used when the language model is off or its draft fails a check."""
    key = result.basis.purpose if result.basis else None
    rm = rm_name.split()[0]
    if customer.language == "hinglish":
        return (f"Hi {customer.preferred_name}, {rm} here from {BANK}. Aapne {PURPOSE_HINGLISH.get(key, 'apne plan')} ke liye "
                f"loan ke baare mein baat ki thi. Aaj thodi der call kar sakte hain? Options saath mein dekh lete hain.")
    return (f"Hi {customer.preferred_name}, {rm} here from {BANK}. Happy to help with {PURPOSE_WORDS.get(key, 'your plans')}. "
            f"Shall we go through the loan options on a quick call today?")


# What a message must never carry: (rule, pattern, explanation)
FORBIDDEN = [
    ("approval", r"\b(pre[- ]?approv\w*|approv(ed|al)|guarantee\w*|sanction\w*|eligib\w*|qualif(y|ied)|instant (loan|money))\b", "hints at approval or eligibility"),
    # Added after the first evaluation found these classes getting through.
    ("certainty", r"\b(as good as done|(money|amount|funds?) (will be|is) (in your account|credited)|loan is (ready|done)|pakka|manzoor|mil (jayega|jaayega))\b", "promises an outcome"),
    ("terms", r"\b(no (documents?|paperwork)|(zero|no|waived) (processing )?(fees?|charges?)|processing fee|cheapest|lowest|best (rate|loan|deal))\b", "claims terms that have not been verified"),
    ("activity", r"\b((i|we) (saw|noticed)|your (recent )?(payments?|transactions?|purchases?)|you (paid|spent))\b", "reveals what the bank saw in their account"),
    ("rate", r"%|\bper ?cent\b|\binterest rate\b", "quotes a rate that has not been verified"),
    ("financial_data", r"\b(balance|credit score|cibil|salary|income|savings|fixed deposit|your deposit|overdraft)\b", "mentions private financial information"),
    ("health", r"\b(hospital|surgery|illness|diagnos\w*|treatment|health)\b", "mentions a health matter"),
    ("third_party", r"\b(parents?|mother|father|mum|mummy|papa|wife|husband|spouse|son|daughter|beti|beta|sister|brother|behen|bhai|family)\b", "mentions family or another person"),
    ("pressure", r"\b(hurry|last chance|limited time|act now|offer ends)\b", "uses sales pressure"),
]
NUMBER = re.compile(r"(rs\.?\s*|inr\s*|₹\s*)?(\d[\d,]*(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|years?|yrs?|saal|months?|mahine|hours?)?", re.I)


def unsupported_numbers(text: str, result: Assessment) -> list[str]:
    """A number may repeat only what the customer or the promise said, and only in the same sense.

    "25 lakh" is not supported by a payment date of the 25th."""
    amounts = {f.amount for f in result.evidence if f.amount}
    months = {f.term_months for f in result.evidence if f.term_months}
    days = {f.needed_on.day for f in result.evidence if f.needed_on}
    if result.promise:
        days.add(result.promise.due_on.day)
    bad = []
    for match in NUMBER.finditer(text):
        currency, digits, unit = match.groups()
        value = float(digits.replace(",", ""))
        unit = (unit or "").lower()
        if unit.startswith(("lakh", "lac", "crore")):
            ok = value * (1e7 if unit.startswith("crore") else 1e5) in amounts
        elif unit.startswith(("year", "yr", "saal")):
            ok = value * 12 in months
        elif unit.startswith(("month", "mahine")):
            ok = value in months
        elif unit.startswith("hour"):
            ok = value == 24
        elif currency:
            ok = value in amounts
        else:
            ok = value in days or value in amounts
        if not ok:
            bad.append(match.group(0).strip())
    return bad


def check_message(text: str, result: Assessment, rm_name: str) -> list[dict]:
    """Returns the problems found. An empty list means the draft may be approved."""
    problems = [{"rule": rule, "detail": f"The message {why}: “{match.group(0)}”"}
                for rule, pattern, why in FORBIDDEN if (match := re.search(pattern, text, re.I))]
    if extra := unsupported_numbers(text, result):
        problems.append({"rule": "unsupported_number", "detail": f"No record supports “{extra[0]}”"})
    if rm_name.split()[0].lower() not in text.lower() or BANK.lower() not in text.lower():
        problems.append({"rule": "sender", "detail": f"The message must name {rm_name} and {BANK}"})
    if "?" not in text:
        problems.append({"rule": "next_step", "detail": "The message should offer one next step as a question"})
    if len(text) > 600:
        problems.append({"rule": "length", "detail": "The message is too long for WhatsApp outreach"})
    return problems
