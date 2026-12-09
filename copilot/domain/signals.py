"""Patterns in a customer's records that suggest a product. A pattern is a reason to ask, never a fact.

Each detector answers one question and returns what it saw, or nothing. The settings say which
detectors apply to which product, how strong each is and over what period. A new product that uses
these patterns needs settings only."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from .calc import add_months, day, rupees
from .models import COVER, Customer, Payment

# Payments that can sit behind a plan worth borrowing for. Medical bills are left out on purpose.
PLAN_WORDS = {"home_improvement": "home improvement", "wedding_services": "wedding services", "jewellery": "jewellery",
              "education": "education", "moving_services": "moving"}


@dataclass
class Signal:
    code: str
    strength: str          # strong or supporting
    label: str             # what the RM reads
    detail: str            # the record behind it
    on: date | None = None


def monthly_income(c: Customer) -> float:
    return (c.salary_net_monthly or 0) if c.work_type == "salaried" else min(c.owner_income.values(), default=0) / 12


def _recent(c: Customer, category: str, today: date, days: int) -> list[Payment]:
    return sorted((p for p in c.payments if p.category == category and 0 <= (today - p.posted_on).days <= days),
                  key=lambda p: p.posted_on)


def _months_with(payments: list[Payment]) -> int:
    return len({(p.posted_on.year, p.posted_on.month) for p in payments})


def ended_emis(payments: list[Payment], today: date, after: int = 45, within: int = 120) -> list[tuple[str, date]]:
    """Loan repayments that ran for months and then stopped, between `after` and `within` days ago."""
    seen: dict[str, list[date]] = {}
    for p in payments:
        if p.category == "emi" and p.posted_on <= today:
            seen.setdefault(p.counterparty, []).append(p.posted_on)
    return [(name, max(days)) for name, days in seen.items() if len(days) >= 3 and after < (today - max(days)).days <= within]


def spend_for_plans(c, today, cfg):
    found = [p for category in PLAN_WORDS for p in _recent(c, category, today, cfg["days"]) if p.amount < 0]
    total = -sum(p.amount for p in found)
    if total < cfg["min"]:
        return None
    biggest = min(found, key=lambda p: p.amount)
    latest = max(p.posted_on for p in found)
    return (f"Large payments for {PLAN_WORDS[biggest.category]}",
            f"{rupees(total)} for {PLAN_WORDS[biggest.category]} and the like in {cfg['days']} days, latest {day(latest)}", latest)


def card_balance_high(c, today, cfg):
    last, income = c.balances.get("CC", [])[-2:], monthly_income(c)
    if len(last) < 2 or not income or min(last) <= cfg["share"] * income:
        return None
    return ("High card balance", f"Card dues of {rupees(last[-1])}, above {cfg['share']:.0%} of monthly income for two months", None)


def loan_finished(c, today, cfg):
    ended = ended_emis(c.payments, today, cfg["after"], cfg["within"])
    return ("A loan repayment has finished", f"{ended[0][0]} last paid {day(ended[0][1])}", ended[0][1]) if ended else None


def vehicle_loan_finished(c, today, cfg):
    ended = [e for e in ended_emis(c.payments, today, cfg["after"], cfg["within"]) if e[0] == "Vehicle loan EMI"]
    return ("Vehicle loan paid off", f"Last instalment on {day(ended[0][1])}", ended[0][1]) if ended else None


def salary_rise(c, today, cfg):
    paid = _recent(c, "salary", today, 200)
    if len(paid) < 4 or paid[-1].amount < paid[0].amount * (1 + cfg["rise"]):
        return None
    return ("Salary has gone up", f"{rupees(paid[0].amount)} to {rupees(paid[-1].amount)} a month in six months", paid[-1].posted_on)


def _one_off(c, today, cfg, category: str, label: str):
    """A single payment that says a purchase has started."""
    if not (paid := _recent(c, category, today, cfg["days"])):
        return None
    last = paid[-1]
    return (label, f"{rupees(-last.amount)} to {last.counterparty} on {day(last.posted_on)}", last.posted_on)


def car_dealer_payment(c, today, cfg):
    return _one_off(c, today, cfg, "car_dealer", "Paid a car dealer")


def cab_spend(c, today, cfg):
    by_month: dict[tuple[int, int], float] = {}
    for p in _recent(c, "cab", today, 100):
        by_month[(p.posted_on.year, p.posted_on.month)] = by_month.get((p.posted_on.year, p.posted_on.month), 0) - p.amount
    if sum(v >= cfg["monthly"] for v in by_month.values()) < 3:
        return None
    return ("Spends a lot on cabs", f"At least {rupees(cfg['monthly'])} a month for three months", None)


def property_payment(c, today, cfg):
    return _one_off(c, today, cfg, "property", "Property payment")


def rent_regular(c, today, cfg):
    paid = _recent(c, "rent", today, 31 * cfg["months"])
    if _months_with(paid) < cfg["months"]:
        return None
    return ("Pays rent every month", f"{rupees(-paid[-1].amount)} a month for {cfg['months']} months or more", paid[-1].posted_on)


def savings_built(c, today, cfg):
    held, income = c.balances.get("SAV", []), monthly_income(c)
    if len(held) < 7 or not income or held[-1] - held[-7] < cfg["months_of_income"] * income:
        return None
    return ("Savings have built up", f"Savings up {rupees(held[-1] - held[-7])} in six months", None)


def other_bank_card(c, today, cfg):
    paid = _recent(c, "other_card_bill", today, 100)
    if _months_with(paid) < cfg["months"]:
        return None
    return ("Uses another bank's card", f"Card bill paid to another bank every month, latest {rupees(-paid[-1].amount)}", paid[-1].posted_on)


def travel_spend(c, today, cfg):
    paid = _recent(c, "travel", today, cfg["days"])
    total = -sum(p.amount for p in paid)
    return ("Travel bookings", f"{rupees(total)} on travel in {cfg['days']} days", paid[-1].posted_on) if total >= cfg["min"] else None


def salary_with_us(c, today, cfg):
    paid = [p for p in c.payments if p.category == "salary" and add_months(today, -3) < p.posted_on <= today]
    return ("Salary comes to us", "Salary credited in each of the last three months", None) if _months_with(paid) >= 3 else None


def deposit_matured_to_savings(c, today, cfg):
    done = [d for d in c.deposits if d.close_reason == "matured_to_savings" and 0 <= (today - d.closed_on).days <= cfg["days"]]
    if not done:
        return None
    return ("A deposit matured into savings", f"Matured on {day(done[0].closed_on)} and not reinvested", done[0].closed_on)


def large_credit(c, today, cfg):
    income = monthly_income(c)
    big = [p for p in _recent(c, "large_credit", today, cfg["days"]) if income and p.amount >= cfg["times_income"] * income]
    if not big:
        return None
    return ("A large amount has arrived", f"{rupees(big[-1].amount)} received on {day(big[-1].posted_on)}", big[-1].posted_on)


def idle_savings(c, today, cfg):
    held, income = c.balances.get("SAV", [])[-3:], monthly_income(c)
    if len(held) < 3 or not income or min(held) <= cfg["months_of_income"] * income:
        return None
    return ("Large idle savings", f"{rupees(held[-1])} in savings, over {cfg['months_of_income']} months' income", None)


def savings_rising(c, today, cfg):
    held = c.balances.get("SAV", [])[-4:]
    if len(held) < 4 or not all(later > earlier * 1.04 for earlier, later in zip(held, held[1:])):
        return None
    return ("Savings rising every month", f"From {rupees(held[0])} to {rupees(held[-1])} in three months", None)


def uncovered_exposure(c, today, cfg):
    """Holds products at other institutions, and the last review of them found no insurance of any kind."""
    reviewed = c.holdings_reviewed_on
    if not reviewed or not 0 <= (today - reviewed).days <= cfg["review_days"]:
        return None
    held = [h for h in c.elsewhere if h.kind not in COVER]
    if not held or len(held) < len(c.elsewhere):
        return None
    return ("Holds products elsewhere, no insurance",
            f"{', '.join(h.label for h in held)}; no insurance of any kind when they were gone through on {day(reviewed)}", reviewed)


DETECTORS = {f.__name__: f for f in (
    spend_for_plans, card_balance_high, loan_finished, vehicle_loan_finished, salary_rise, car_dealer_payment, cab_spend,
    property_payment, rent_regular, savings_built, other_bank_card, travel_spend, salary_with_us, deposit_matured_to_savings,
    large_credit, idle_savings, savings_rising, uncovered_exposure)}


def detect(c: Customer, product: str, rules: dict, today: date) -> list[Signal]:
    """Every signal this customer shows for this product, strongest first."""
    wanted = rules[rules[product].get("signals_from", product)]["signals"]
    found = []
    for cfg in wanted:
        if seen := DETECTORS[cfg["code"]](c, today, cfg):
            found.append(Signal(cfg["code"], cfg["strength"], *seen))
    return sorted(found, key=lambda s: s.strength != "strong")


def enough(signals: list[Signal]) -> bool:
    """One strong signal, or two supporting ones. A single supporting signal never makes a lead."""
    return any(s.strength == "strong" for s in signals) or len(signals) >= 2


def points(signal: Signal, rules: dict) -> float:
    return rules["likelihood"][f"{signal.strength}_points"]


def total(signals: list[Signal], rules: dict) -> float:
    return min(rules["likelihood"]["likely_cap"], sum(points(s, rules) for s in signals))
