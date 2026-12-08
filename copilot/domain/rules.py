"""Product suitability for one customer, one product, one date.

Order of precedence, first match wins:
1 open application, 2 hard rule failed, 3 already holds it, 4 customer blocked or deferred it,
5 no reason now (neither asked nor enough signals), 6 input missing or stale, 7 recommendable.
Every hard rule that was tested is recorded, so a result can be explained.

A lead is either "asked" (the customer said so) or "likely" (their records suggest it). Rules decide
eligibility the same way for both: a pattern can never make an ineligible customer eligible."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from . import signals as patterns
from .calc import add_months, age_on, emi, rupees
from .catalogue import PRODUCTS
from .models import Customer, Fact, Promise

RECOMMENDABLE = PRODUCTS
POSITIVE = ("interest", "need")


@dataclass
class Check:
    name: str
    passed: bool | None      # None means the input is missing or stale
    detail: str


@dataclass
class Assessment:
    product: str
    disposition: str         # service_existing, exclude, defer, no_current_recommendation, needs_information, recommendable
    reason: str
    band: str | None = None  # high, medium, low
    evidence: list[Fact] = field(default_factory=list)
    promise: Promise | None = None
    checks: list[Check] = field(default_factory=list)
    intent: str | None = None                     # asked or likely
    signals: list = field(default_factory=list)   # patterns seen for this product, whatever the outcome

    @property
    def basis(self) -> Fact | None:
        """The newest statement the result rests on."""
        return max(self.evidence, key=lambda f: f.stated_at, default=None)


@dataclass
class Position:
    """Where the customer stands on a product after everything they have said."""
    positive: list[Fact]
    block: str | None = None
    secured: Fact | None = None


def position(customer: Customer, product: str, now: datetime) -> Position:
    positive, block, secured = [], None, None
    facts = sorted((f for f in customer.facts if f.product == product and f.status == "confirmed" and f.stated_at <= now),
                   key=lambda f: f.stated_at)
    for fact in facts:
        if fact.kind in POSITIVE:
            positive.append(fact)
            if fact.kind == "interest" or block in ("customer_refused", "customer_deferred"):
                block = None
        elif fact.kind == "refusal":
            positive, block = [], "customer_refused"
        elif fact.kind == "deferral":
            if fact.defer_until and fact.defer_until > now.date():
                block = "customer_deferred"
        elif fact.kind == "secured_preference":
            block, secured = "prefers_secured", fact
        elif fact.kind in ("withdrawal", "enquiry_closed"):
            positive, secured = [], None
    return Position(positive, block, secured)


def assess(customer: Customer, product: str, rules: dict, now: datetime, period_end: date) -> Assessment:
    open_app = next((a for a in customer.open_applications if a["product"] == product), None)
    if open_app:
        return Assessment(product, "service_existing", "open_application",
                          checks=[Check("Open application", False, f"{open_app['case_owner']}: {open_app['next_action']}")])
    found = patterns.detect(customer, product, rules, now.date())
    decide = {"PL": _personal_loan, "TD": _term_deposit, "OD": _overdraft}.get(product)
    result = (decide(customer, rules, now, period_end) if decide
              else _product_loan(customer, product, rules, now, period_end))
    pattern = result.reason == "no_need" and patterns.enough(found) and not _called_off(customer, product, rules, now)
    # What they told the RM on following up outranks anything seen before.
    if product in customer.not_interested and (pattern or result.disposition in ("recommendable", "needs_information")):
        result = Assessment(product, "exclude", "not_interested", checks=result.checks)
    elif pattern:
        result = _likely(customer, product, rules, now, found, result.checks)
    elif result.disposition == "recommendable":
        result.intent = result.intent or "asked"
    result.signals = found
    return result


def _called_off(c: Customer, product: str, rules: dict, now: datetime) -> bool:
    """They recently said the need has gone. A pattern must not bring them back."""
    return any(f.product == product and f.status == "confirmed" and f.kind in ("withdrawal", "enquiry_closed")
               and (now.date() - f.stated_at.date()).days <= rules["evidence"]["need_days"] for f in c.facts)


def _likely(c: Customer, product: str, rules: dict, now: datetime, found: list, checks: list[Check]) -> Assessment:
    reason = found[0].code
    if product in ("PL", "AL", "HL", "CC") and (stale := _stale(c, rules[product], now.date())):
        return Assessment(product, "needs_information", stale[0].name, checks=checks + stale, intent="likely")
    band = "medium" if patterns.total(found, rules) >= rules["likelihood"]["likely_medium"] else "low"
    return Assessment(product, "recommendable", reason, band, checks=checks, intent="likely")


def _stale(c: Customer, p: dict, today: date) -> list[Check]:
    """Records too old to rely on."""
    out = []
    if (today - c.credit_checked_on).days > p["score_fresh_days"]:
        out.append(Check("score_stale", None, f"Credit check dated {c.credit_checked_on}"))
    if c.work_type == "salaried" and salary_credit_months(c, today) < 3:
        months = p.get("income_fresh_months") or p["salaried"]["income_fresh_months"]
        if c.salary_verified_on is None or c.salary_verified_on < add_months(today, -months):
            on = f"{c.salary_verified_on.day} {c.salary_verified_on:%B %Y}" if c.salary_verified_on else "none on file"
            out.append(Check("income_stale", None, f"Salary is not credited to us. Latest salary proof: {on}"))
    return out


def _failed(product: str, checks: list[Check]) -> Assessment | None:
    bad = next((c for c in checks if c.passed is False), None)
    return Assessment(product, "exclude", bad.name, checks=checks) if bad else None


def salary_credit_months(c: Customer, today: date) -> int:
    """How many different months of the last three show a salary credit in their account with us."""
    since = add_months(today, -3)
    return len({(p.posted_on.year, p.posted_on.month) for p in c.payments if p.category == "salary" and since < p.posted_on <= today})


def _common_checks(c: Customer, min_age: int, today: date) -> list[Check]:
    return [Check("not_resident", c.resident, "Resident individual" if c.resident else "Not a resident"),
            Check("age_limit", age_on(c.dob, today) >= min_age, f"Age {age_on(c.dob, today)}, minimum {min_age}")]


def _personal_loan(c: Customer, rules: dict, now: datetime, period_end: date) -> Assessment:
    p, today = rules["PL"], now.date()
    salaried = c.work_type == "salaried"
    group = p["salaried" if salaried else "owner"]
    checks = _common_checks(c, group["min_age"], today)
    shortest_end = age_on(c.dob, add_months(today, p["min_term_months"]))
    if shortest_end > group["max_age_at_end"]:
        checks.append(Check("age_limit", False, f"Would be {shortest_end} at the end of the shortest loan"))
    checks.append(Check("score_low", c.credit_score >= p["min_score"], f"Credit score {c.credit_score}, minimum {p['min_score']}"))
    checks.append(Check("late_payment", c.max_days_late_12m < p["late_days_fail"], f"Latest payment delay {c.max_days_late_12m} days"))

    stale = _stale(c, p, today)
    if salaried:
        monthly = c.salary_net_monthly or 0
        checks.append(Check("income_low", c.employed and monthly >= group["min_net_monthly"], f"Net salary {rupees(monthly)} a month"))
        if salary_credit_months(c, today) >= 3:
            checks.append(Check("income_seen", True, "Salary credited to their account in each of the last three months"))
    else:
        lowest = min(c.owner_income.values(), default=0)
        monthly = lowest / 12
        checks.append(Check("income_low", lowest >= group["min_annual_income"], f"Lowest filed personal income {rupees(lowest)}"))
        years = (today - c.business_since).days / 365.25 if c.business_since else 0
        need = group["min_years_professional" if c.work_type == "professional" else "min_years_business"]
        checks.append(Check("history_short", years >= need, f"{years:.0f} years in practice or business, minimum {need}"))
        if any(y not in c.owner_income for y in group["required_tax_years"]):
            stale.append(Check("income_year_missing", None, "Two filed tax years are needed"))

    smallest = emi(p["min_amount"], p["max_term_months"], p["illustration_rate_pct"])
    cap = monthly * p["max_debt_share"]
    checks.append(Check("debt_high", c.monthly_debt + smallest <= cap,
                        f"Monthly debt {rupees(c.monthly_debt)} against a limit of {rupees(cap)}"))

    stand = position(c, "PL", now)
    last = stand.positive[-1] if stand.positive else None
    if last and last.use == "business":
        checks.append(Check("business_use", False, "The money is for the business: hand off to the business-loan team"))
    if failed := _failed("PL", checks):
        return failed
    if stand.block:
        status = "defer" if stand.block == "customer_deferred" else "exclude"
        return Assessment("PL", status, stand.block, evidence=stand.positive, checks=checks)

    evidence_rules, positive = rules["evidence"], stand.positive
    age = lambda f: (today - f.stated_at.date()).days
    promise = min((q for q in c.promises if q.product == "PL" and q.due_on <= period_end), key=lambda q: q.due_on, default=None)
    if promise and positive:
        reason, band = "open_promise", "high"
    elif any(f.kind == "interest" and age(f) <= evidence_rules["interest_days"] for f in positive):
        reason, band = "recent_interest", "high"
    elif any(age(f) <= evidence_rules["need_days"] and (f.kind == "need" or f.needed_on) for f in positive):
        reason, band = "matching_need", "medium"
    else:
        return Assessment("PL", "no_current_recommendation", "no_need", checks=checks)

    checks += stale
    missing = next((s.name for s in stale), None)
    if not missing and not salaried and not last.use:
        missing = "use_unknown"
    if not missing and last.term_months and age_on(c.dob, add_months(today, last.term_months)) > group["max_age_at_end"]:
        missing = "term_too_long"
    if not missing and last.term_months and last.amount:
        total = c.monthly_debt + emi(last.amount, last.term_months, p["illustration_rate_pct"])
        if total > cap:
            missing = "amount_unaffordable"
            checks.append(Check(missing, None, f"Asked amount would take monthly debt to {rupees(total)}, limit {rupees(cap)}"))
    if missing:
        return Assessment("PL", "needs_information", missing, evidence=positive, promise=promise, checks=checks)
    return Assessment("PL", "recommendable", reason, band, positive, promise, checks)


def _term_deposit(c: Customer, rules: dict, now: datetime, period_end: date) -> Assessment:
    p, today = rules["TD"], now.date()
    checks = _common_checks(c, p["min_age"], today)
    checks.append(Check("kyc_expired", bool(c.kyc_valid_until and c.kyc_valid_until >= today), f"KYC valid until {c.kyc_valid_until}"))
    if failed := _failed("TD", checks):
        return failed
    stand = position(c, "TD", now)
    if stand.block:
        status = "defer" if stand.block == "customer_deferred" else "exclude"
        return Assessment("TD", status, stand.block, evidence=stand.positive, checks=checks)

    recent = [f for f in stand.positive if (today - f.stated_at.date()).days <= rules["evidence"]["need_days"]]
    if recent:
        if recent[-1].lump_sum is not True:
            return Assessment("TD", "needs_information", "lump_sum_unknown", evidence=recent, checks=checks)
        fresh = any(f.kind == "interest" and (today - f.stated_at.date()).days <= rules["evidence"]["interest_days"] for f in recent)
        return Assessment("TD", "recommendable", "recent_interest" if fresh else "matching_need", "high" if fresh else "medium", recent, checks=checks)
    return Assessment("TD", "no_current_recommendation", "no_need", checks=checks)


def _product_loan(c: Customer, product: str, rules: dict, now: datetime, period_end: date) -> Assessment:
    """Auto loan, home loan and credit card: the same checks, with each product's own limits."""
    p, today = rules[product], now.date()
    checks = _common_checks(c, p["min_age"], today)
    term = p.get("min_term_months", 0)
    at_end = age_on(c.dob, add_months(today, term))
    if at_end > p["max_age_at_end"]:
        checks.append(Check("age_limit", False, f"Would be {at_end}, the limit is {p['max_age_at_end']}"))
    checks.append(Check("score_low", c.credit_score >= p["min_score"], f"Credit score {c.credit_score}, minimum {p['min_score']}"))
    checks.append(Check("late_payment", c.max_days_late_12m < p["late_days_fail"], f"Latest payment delay {c.max_days_late_12m} days"))
    if c.work_type == "salaried":
        monthly = c.salary_net_monthly or 0
        checks.append(Check("income_low", c.employed and monthly >= p["min_net_monthly"], f"Net salary {rupees(monthly)} a month"))
    else:
        lowest = min(c.owner_income.values(), default=0)
        monthly = lowest / 12
        checks.append(Check("income_low", lowest >= p["min_annual_income"], f"Lowest filed personal income {rupees(lowest)}"))
    if "min_amount" in p:
        smallest = emi(p["min_amount"], p["max_term_months"], p["illustration_rate_pct"])
        cap = monthly * p["max_debt_share"]
        checks.append(Check("debt_high", c.monthly_debt + smallest <= cap,
                            f"Monthly debt {rupees(c.monthly_debt)} against a limit of {rupees(cap)}"))
    if failed := _failed(product, checks):
        return failed
    if product in c.holds:
        return Assessment(product, "exclude", "already_holds", checks=checks)
    stand = position(c, product, now)
    if stand.block:
        status = "defer" if stand.block == "customer_deferred" else "exclude"
        return Assessment(product, status, stand.block, evidence=stand.positive, checks=checks)
    evidence, positive = rules["evidence"], stand.positive
    age = lambda f: (today - f.stated_at.date()).days
    promise = min((q for q in c.promises if q.product == product and q.due_on <= period_end), key=lambda q: q.due_on, default=None)
    if promise and positive:
        reason, band = "open_promise", "high"
    elif any(f.kind == "interest" and age(f) <= evidence["interest_days"] for f in positive):
        reason, band = "recent_interest", "high"
    elif any(age(f) <= evidence["need_days"] and (f.kind == "need" or f.needed_on) for f in positive):
        reason, band = "matching_need", "medium"
    else:
        return Assessment(product, "no_current_recommendation", "no_need", checks=checks)
    if stale := _stale(c, p, today):
        return Assessment(product, "needs_information", stale[0].name, evidence=positive, promise=promise,
                          checks=checks + stale, intent="asked")
    return Assessment(product, "recommendable", reason, band, positive, promise, checks)


def eligible_deposits(c: Customer) -> list:
    """Deposits the customer owns alone, still open and not pledged."""
    return [d for d in c.deposits if d.sole and not d.lien and d.closed_on is None]


def _overdraft(c: Customer, rules: dict, now: datetime, period_end: date) -> Assessment:
    p, today = rules["OD"], now.date()
    deposits = eligible_deposits(c)
    limit = sum(d.amount for d in deposits) * p["max_share_of_deposit"]
    checks = _common_checks(c, p["min_age"], today)
    checks.append(Check("kyc_expired", bool(c.kyc_valid_until and c.kyc_valid_until >= today), f"KYC valid until {c.kyc_valid_until}"))
    checks.append(Check("no_eligible_deposit", limit >= p["min_limit"],
                        f"Possible limit {rupees(limit)}" if deposits else "No deposit in the customer's sole name without a lien"))
    if failed := _failed("OD", checks):
        return failed
    own, loan = position(c, "OD", now), position(c, "PL", now)
    if own.block:
        status = "defer" if own.block == "customer_deferred" else "exclude"
        return Assessment("OD", status, own.block, checks=checks)

    # A personal need for money is also a need an overdraft can meet.
    money_need = [f for f in loan.positive if f.use != "business"]
    recent = lambda facts, days: [f for f in facts if (today - f.stated_at.date()).days <= days]
    asked = recent([f for f in own.positive if f.kind == "interest"], rules["evidence"]["interest_days"])
    preferred = recent([loan.secured] if loan.secured else [], rules["evidence"]["interest_days"])
    if preferred:
        reason, band, evidence = "prefers_secured", "high", preferred + money_need
    elif asked:
        reason, band, evidence = "recent_interest", "high", asked
    elif needs := recent(own.positive + money_need, rules["evidence"]["need_days"]):
        reason, band, evidence = "matching_need", "medium", needs
    else:
        return Assessment("OD", "no_current_recommendation", "no_need", checks=checks)
    wanted = max((f.amount or 0 for f in evidence), default=0)
    if wanted > limit:
        checks.append(Check("amount_above_limit", None, f"Asked {rupees(wanted)}, possible limit {rupees(limit)}"))
        return Assessment("OD", "needs_information", "amount_above_limit", evidence=evidence, checks=checks)
    return Assessment("OD", "recommendable", reason, band, evidence, checks=checks)


def rm_notes(c: Customer, results: dict[str, Assessment], now: datetime) -> list[dict]:
    """Questions for the RM's eyes only. They never change a rank and never reach a message."""
    notes = []
    loan = results.get("PL")
    if loan and loan.disposition == "recommendable" and eligible_deposits(c):
        notes.append({"code": "cheaper_option",
                      "text": "Has a fixed deposit in their sole name. Compare an overdraft against it before suggesting a loan."})
    if loan and loan.disposition == "recommendable" and position(c, "TD", now).positive:
        notes.append({"code": "borrow_and_deposit",
                      "text": "Plans to borrow and to deposit at the same time. Ask whether using part of the lump sum, or borrowing against the deposit, would suit better."})
    return notes
