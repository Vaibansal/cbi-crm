"""WhatsApp permission, message wording and message checks. The demo sends nothing."""
from __future__ import annotations

import re
from datetime import date, datetime

from .catalogue import NOUN, a
from .models import Customer
from .rules import Assessment

BANK = "CBI Bank"
PURPOSE_HINGLISH = {"home_repairs": "ghar ke kaam", "wedding": "shaadi ke kharche", "course_fees": "course ki fees",
                    "moving": "shifting", "medical": "medical kharche", "travel": "travel plan"}
PURPOSE_WORDS = {
    "home_repairs": "the work on your home", "wedding": "the wedding expenses", "course_fees": "your course fees",
    "moving": "your upcoming move", "medical": "the medical expenses", "travel": "your travel plans",
}


def blocked_reason(customer: Customer, result: Assessment, rules: dict, now: datetime) -> str | None:
    """Why this customer may not be messaged now, or None if they may."""
    allowed = customer.permissions.get("marketing") or (result.promise and customer.permissions.get("requested_service"))
    if not allowed:
        return "no_whatsapp_permission"
    # No second offer soon after one. A promised reply is service, not an offer.
    if not result.promise and customer.last_offer and (now.date() - customer.last_offer).days < rules["offer_gap_days"]:
        return "messaged_recently"
    return None


def spoken_day(due: date, today: date, language: str) -> str:
    """"today", "tomorrow" or the day's name, the way a person would put it."""
    gap, hinglish = (due - today).days, language == "hinglish"
    if gap <= 0:
        return "aaj" if hinglish else "today"
    if gap == 1:
        return "kal" if hinglish else "tomorrow"
    return f"{due:%A}" if hinglish else f"by {due:%A}"


# What a pattern may suggest talking about: the occasion, never the record that pointed to it. (English, Hinglish)
OCCASIONS = {
    "home improvement": ("doing up your home", "ghar ko naya look dene"), "wedding services": ("wedding plans", "shaadi ki tayyari"),
    "jewellery": ("a special occasion", "kisi khaas mauke"), "education": ("plans for further studies", "aage ki padhai"),
    "moving": ("settling into a new place", "nayi jagah shift hone"),
    "card_balance_high": ("keeping your monthly outgoings simple", "mahine ke kharche aasaan karne"),
    "loan_finished": ("something new you have been putting off", "kisi naye plan"),
    "car_dealer_payment": ("a new car", "nayi gaadi"), "vehicle_loan_finished": ("your next car", "agli gaadi"),
    "cab_spend": ("making the daily commute easier", "roz ka safar aasaan karne"),
    "property_payment": ("a home of your own", "apne ghar"), "rent_regular": ("a home of your own", "apne ghar"),
    "other_bank_card": ("a card that gives you more back", "zyada fayde wale card"),
    "travel_spend": ("your next trip", "agli trip"),
    "uncovered_exposure": ("making sure your plans are protected", "apne plans ko surakshit rakhne"),
}


def occasion(result: Assessment, language: str = "en") -> str | None:
    """The occasion behind a Likely lead, in words fit for the customer."""
    for signal in result.signals:
        key = signal.label.removeprefix("Large payments for ") if signal.code == "spend_for_plans" else signal.code
        if key in OCCASIONS:
            return OCCASIONS[key][language == "hinglish"]
    if result.product in ("TD", "OD") and result.signals:
        return "paisa aside rakhne" if language == "hinglish" else "putting some money aside"
    return None


def plain_message(customer: Customer, result: Assessment, rm_name: str, today: date) -> str:
    """Built from this customer's own facts. Used when the language model is off or its draft fails a check."""
    hinglish = customer.language == "hinglish"
    name, rm, noun, basis = customer.preferred_name, rm_name.split()[0], NOUN[result.product], result.basis
    hello = f"Hi {name}, {rm} here from {BANK}."
    if result.promise:
        day = spoken_day(result.promise.due_on, today, customer.language)
        return (f"{hello} Jaisa bola tha, {noun} ki details {day} aapko bhej rahe hain. Kis time baat karna theek rahega?" if hinglish
                else f"{hello} As promised, you will have the {noun} details from me {day}. What time suits you to go through them?")
    if basis:
        what = (PURPOSE_HINGLISH if hinglish else PURPOSE_WORDS).get(basis.purpose)
        by = f"{basis.needed_on.day} {basis.needed_on:%B}" if basis.needed_on and basis.needed_on >= today else None
        if hinglish:
            return (f"{hello} Aapne {what + ' ke liye ' if what else ''}{noun} ki baat ki thi"
                    f"{f', {by} tak chahiye tha' if by else ''}. Options aaj bhej doon?")
        return (f"{hello} You spoke to me about {a(result.product)}{f' for {what}' if what else ''}"
                f"{f', with {by} in mind' if by else ''}. Shall I send you the options today?")
    topic = occasion(result, customer.language)
    if hinglish:
        lead = f"{topic[0].upper()}{topic[1:]} ka soch rahe hain toh" if topic else "Aapke aage ke plans ke liye"
        return f"{hello} {lead} {noun} se kaafi madad ho sakti hai. Kya main details bhej doon?"
    lead = f"If you have been thinking about {topic}" if topic else "If you have something new in mind"
    return f"{hello} {lead}, I can show you how {a(result.product)} could work for you. Shall I send the details?"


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


# Words that would tell a customer what we noticed, for a lead that rests on a pattern.
REVEALS = (r"\b(rent|salary|raise|bonus|payments?|spend\w*|booking|builder|dealer|cabs?|matured|card (bill|dues)|statement"
           r"|(i|we) (see|think|know) (you|that))\b")
PRODUCT_NAMES = {"TD": r"(fixed|term) deposit", "OD": r"overdraft|against a deposit|your deposit"}


def check_message(text: str, result: Assessment, rm_name: str) -> list[dict]:
    """Returns the problems found. An empty list means the draft may be approved."""
    # Naming the product being offered is not revealing anything about the customer.
    own = PRODUCT_NAMES.get(result.product)
    without_product = re.sub(own, " ", text, flags=re.I) if own else text
    problems = [{"rule": rule, "detail": f"The message {why}: “{match.group(0)}”"}
                for rule, pattern, why in FORBIDDEN
                if (match := re.search(pattern, without_product if rule == "financial_data" else text, re.I))]
    if result.intent == "likely" and (match := re.search(REVEALS, text, re.I)):
        problems.append({"rule": "reveals_pattern", "detail": f"The message hints at what was seen in their records: “{match.group(0)}”"})
    if extra := unsupported_numbers(text, result):
        problems.append({"rule": "unsupported_number", "detail": f"No record supports “{extra[0]}”"})
    if rm_name.split()[0].lower() not in text.lower() or BANK.lower() not in text.lower():
        problems.append({"rule": "sender", "detail": f"The message must name {rm_name} and {BANK}"})
    if "?" not in text:
        problems.append({"rule": "next_step", "detail": "The message should offer one next step as a question"})
    if len(text) > 600:
        problems.append({"rule": "length", "detail": "The message is too long for WhatsApp outreach"})
    return problems
