"""Why a customer is held back, what the records show, and the next best thing to do about it.

Fixed rules, so the same records always give the same advice. A button is offered only when the
RM can truly do that step from here: set a reminder, or record something the customer has done."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from .calc import add_months, age_on, emi, rupees
from .catalogue import NOUN, a
from .models import Customer
from .rules import Assessment, eligible_deposits


def day(d: date) -> str:
    return f"{d.day} {d:%B %Y}" if d.year != 2026 else f"{d.day} {d:%B}"


def remind(label: str, task: str, due: date) -> dict:
    return {"kind": "task", "label": label, "task": task, "due_on": due.isoformat()}


def _largest_amount(room: float, months: int, rate: float) -> int:
    """The largest round amount whose instalment fits in the monthly room."""
    if room <= 0:
        return 0
    return int(room / emi(100000, months, rate)) * 100000


def explain(c: Customer, code: str, result: Assessment, rules: dict, now: datetime, rm_name: str) -> dict:
    """{facts: what the records show, next: what to do, buttons: steps possible from here, say: words to copy}"""
    today, product = now.date(), result.product
    name, rm = c.preferred_name, rm_name.split()[0]
    basis = result.basis or max((f for f in c.facts if f.product == product), key=lambda f: f.stated_at, default=None)
    facts, buttons, say = [], [], None
    today_task = lambda task: remind("Remind me today", task, today)
    if basis:
        facts.append(f"On {day(basis.stated_at.date())} they said: “{basis.quote}”")
    elif result.signals:
        facts += [f"{s.label}: {s.detail}." for s in result.signals]
    check = next((k.detail for k in result.checks if k.name == code), None)
    hello = f"Hi {name}, {rm} here from CBI Bank."

    if code == "open_application":
        app = next(a for a in c.open_applications if a["product"] == product)
        step = (app["next_action"] or "follow up").lower()
        facts.insert(0, f"A {NOUN[product]} application was opened on {day(app['opened_on'])}. It is with {app['case_owner']}.")
        facts.insert(1, f"Waiting on: {step}.")
        next_step = f"Don't offer another one. Help finish the application in progress: {step}."
        buttons.append(today_task(f"{app['next_action'] or 'Follow up'}: {NOUN[product]} application"))
    elif code == "no_whatsapp_permission":
        when = c.permission_dates.get("marketing")
        facts.insert(0, f"WhatsApp offers were declined{f' on {day(when)}' if when else ''}." if c.permissions.get("marketing") is False
                     else "There is no consent for WhatsApp offers on record.")
        next_step = ("Call instead of messaging. If they agree on the call to WhatsApp messages, record it here; "
                     "they can then be messaged.")
        buttons += [remind("Plan a call today", f"Call about the {NOUN[product]} (no WhatsApp consent)", today),
                    {"kind": "consent", "label": "They agreed to WhatsApp"}]
    elif code == "income_stale":
        on = day(c.salary_verified_on) if c.salary_verified_on else None
        facts.insert(0, "Their salary is not credited to an account with us.")
        facts.insert(1, f"The latest salary proof we hold is dated {on}; the rules need one from the last six months." if on
                     else "We hold no salary proof.")
        next_step = f"Ask for the last three salary slips. Once they are on file the {NOUN[product]} can be considered."
        say = f"{hello} To work out your options I need your latest three salary slips. Could you share them this week?"
        buttons += [remind("Remind me in two days", "Collect the last three salary slips", today + timedelta(days=2)),
                    {"kind": "salary_proof", "label": "I have received the slips"}]
    elif code == "income_year_missing":
        needed = rules["PL"]["owner"]["required_tax_years"]
        missing = [y for y in needed if y not in c.owner_income]
        facts.insert(0, f"Tax returns on file: {', '.join(sorted(c.owner_income)) or 'none'}. Missing: {', '.join(missing)}.")
        next_step = f"Ask for the {' and '.join(missing)} income tax return."
        say = f"{hello} One paper is pending for your loan: your {' and '.join(missing)} income tax return. Could you send it across?"
        buttons.append(remind("Remind me in two days", f"Collect the {', '.join(missing)} tax return", today + timedelta(days=2)))
    elif code == "score_stale":
        facts.insert(0, f"The last credit check is dated {day(c.credit_checked_on)}.")
        next_step = "Ask for their consent and run a fresh credit check."
        buttons.append(today_task("Run a fresh credit check, with consent"))
    elif code == "use_unknown":
        facts.insert(0, "They run a business and have not said what the money is for.")
        next_step = "Ask whether this is for themselves or for the business. Business money goes to business banking."
        say = f"{hello} Is this loan for you personally, or for the business?"
        buttons.append(today_task("Ask whether the loan is personal or for the business"))
    elif code == "term_too_long":
        limit = rules["PL"]["salaried" if c.work_type == "salaried" else "owner"]["max_age_at_end"]
        longest = max((m for m in range(rules["PL"]["min_term_months"], rules["PL"]["max_term_months"] + 1, 12)
                       if age_on(c.dob, add_months(today, m)) <= limit), default=0)
        facts.append(f"They are {age_on(c.dob, today)}. The loan must end by age {limit}.")
        next_step = f"Offer a shorter term: up to {longest} months fits."
        buttons.append(today_task(f"Discuss a loan of up to {longest} months"))
    elif code == "amount_unaffordable":
        monthly = c.salary_net_monthly if c.work_type == "salaried" else min(c.owner_income.values(), default=0) / 12
        room = (monthly or 0) * rules["PL"]["max_debt_share"] - c.monthly_debt
        months = basis.term_months or rules["PL"]["max_term_months"]
        fits = _largest_amount(room, months, rules["PL"]["illustration_rate_pct"])
        facts.append(f"They already repay {rupees(c.monthly_debt)} a month. Room left for a new instalment: {rupees(max(0, room))}.")
        next_step = f"About {rupees(fits)} over {months} months fits. Discuss a smaller amount." if fits else "No new instalment fits at present."
        if fits:
            buttons.append(today_task(f"Discuss about {rupees(fits)} over {months} months"))
    elif code == "needed_after_period":
        when = basis.needed_on
        facts.append(f"The money is needed on {day(when)}, after this month.")
        remind_on = max(today, when - timedelta(days=30))
        next_step = f"No offer yet. Come back on {day(remind_on)}."
        buttons.append(remind("Set that reminder", f"Return to their {NOUN[product]} need", remind_on))
    elif code == "customer_deferred":
        until = max((f.defer_until for f in c.facts if f.kind == "deferral" and f.defer_until), default=None)
        next_step = f"They asked to wait. Come back on {day(until)}." if until else "They asked to wait."
        if until:
            buttons.append(remind("Set that reminder", f"Return to their {NOUN[product]} need", until))
    elif code == "customer_refused":
        refusal = max((f for f in c.facts if f.product == product and f.kind == "refusal"), key=lambda f: f.stated_at, default=None)
        if refusal:
            facts = [f"On {day(refusal.stated_at.date())} they said: “{refusal.quote}”"]
        next_step = "Respect the answer. Do not offer this again."
    elif code == "prefers_secured":
        held = sum(d.amount for d in eligible_deposits(c))
        facts.append(f"Deposits in their sole name: {rupees(held)}.")
        next_step = "Discuss an overdraft against the deposit instead of a personal loan."
        buttons.append(today_task("Discuss an overdraft against the deposit"))
    elif code == "business_use":
        next_step = "Not a personal loan. Hand this to business banking."
        buttons.append(today_task("Hand over to business banking for a business loan"))
    elif code == "no_need":
        facts = facts or ["Nothing on record says they need this now."]
        next_step = "Nothing to sell. Keep in touch."
    elif code in ("tier_2", "tier_3", "tier_insufficient_history"):
        value = f"Relationship value {rupees(c.relationship_value)}." if c.relationship_value else "Too new to have a value ranking."
        facts.insert(0, f"{value} This list is for high-value customers.")
        next_step = "Include everyone (“show all customers, not just high value”), or handle this one separately."
    elif code == "below_top_n":
        next_step = "Qualifies, just below the cut. Ask for a longer list to include them."
    elif code == "already_holds":
        next_step = f"They already have {a(product)} with us. Nothing to offer."
    elif code == "already_covered":
        facts.insert(0, (check or "They have insurance elsewhere") + ".")
        next_step = "They already have insurance elsewhere. Nothing to offer."
    elif code == "not_interested":
        facts = ["You recorded that they are not interested."]
        next_step = "Leave it for now. It will not be suggested for 90 days."
    elif code == "messaged_recently":
        facts.insert(0, f"An offer was approved for them on {day(c.last_offer)}.")
        next_step = "Wait before messaging again. A call about something they raise is fine."
    elif code == "kyc_expired":
        facts.insert(0, f"KYC expired on {day(c.kyc_valid_until)}." if c.kyc_valid_until else "No KYC on file.")
        next_step = "Renew KYC before anything else."
        buttons.append(today_task("Renew KYC"))
    else:   # score_low, late_payment, income_low, age_limit, debt_high, history_short, not_resident, no_eligible_deposit
        if check:
            facts.insert(0, check + ".")
        next_step = f"Don't offer {a(product)}: it does not meet the bank's rules."
    return {"facts": facts, "next": next_step, "buttons": buttons, "say": say}
