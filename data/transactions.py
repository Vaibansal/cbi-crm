"""Twelve months of account transactions for one customer, from a seeded random source.

The feed is synthetic: it is consistent with salary, loan repayments and card bills,
but it is not a ledger and is not reconciled to the month-end balances."""
import calendar
from datetime import date

START, END = date(2025, 12, 1), date(2026, 12, 8)
MONTHS = [(2025, 12)] + [(2026, m) for m in range(1, 13)]

# Larger one-off payments that can sit behind a plan: category -> (payees, lowest, highest)
PURPOSE_PAYMENTS = {
    "home_improvement": (["Urban Nest Interiors", "Shree Hardware and Paints", "Kraft Modular Kitchens"], 35000, 180000),
    "wedding_services": (["Mandap Events", "Rangoli Caterers", "Saffron Banquets"], 50000, 250000),
    "jewellery": (["Kanak Jewellers"], 40000, 200000),
    "education": (["Lakeview Institute of Management", "BrightPath Academy"], 25000, 120000),
    "moving_services": (["SwiftShift Packers", "Cityline Movers"], 15000, 60000),
    "medical": (["Meridian Hospital", "CarePoint Diagnostics"], 12000, 90000),
    "travel": (["Skyway Holidays", "RailAir Bookings"], 20000, 110000),
}


def day(year, month, d):
    return date(year, month, min(d, calendar.monthrange(year, month)[1]))


def add(c, r, put):
    """c is the generator's customer record. Rows go to bank.txn on the savings account."""
    account, rows = c["id"] + "_SAV", []
    since = date.fromisoformat(c["since"])

    def txn(when, amount, category, who):
        if max(START, since) <= when <= END and amount:
            rows.append((when, round(amount), category, who))

    salaried = c["work_type"] == "salaried"
    income = c["salary"]["net_monthly"] if salaried else min(c["owner_income"].values()) / 12
    debt = c["credit"]["monthly_debt"]
    card = next((x for x in c.get("loans", []) if x["product"] == "CC"), None)
    loans = [x for x in c.get("loans", []) if x["product"] != "CC"]
    emis = [(x["emi"], "Home loan EMI" if x["product"] == "HL" else "Personal loan EMI") for x in loans]
    if not c.get("loans") and debt:
        emis = [(debt, "Loan EMI")]
    rent = round(income * r.uniform(.12, .22), -2) if r.random() < .3 else 0
    # A vehicle loan that finished recently, which frees up monthly capacity
    finished = (r.choice([8, 9, 10]), round(income * r.uniform(.05, .12), -2)) if r.random() < .06 else None

    for year, month in MONTHS:
        if salaried and c.get("salary_elsewhere"):
            txn(day(year, month, 3), round(income * .45, -3), "transfer_in", "Own account at another bank")
        elif salaried:
            txn(day(year, month, 1), income, "salary", "Salary credit")
        else:
            label = "professional_fees" if c["work_type"] == "professional" else "business_income"
            txn(day(year, month, r.randint(2, 8)), income * r.uniform(.8, 1.2), label, "Fees received" if label == "professional_fees" else "Transfer from own business")
        for amount, who in emis:
            txn(day(year, month, 5), -amount, "emi", who)
        if finished and (year, month) <= (2026, finished[0]):
            txn(day(year, month, 7), -finished[1], "emi", "Vehicle loan EMI")
        if rent:
            txn(day(year, month, 3), -rent, "rent", "Rent transfer")
        if card:
            txn(day(year, month, 18), -card["spend"] * r.uniform(.7, 1.3), "card_bill", "Credit card payment")
        txn(day(year, month, r.randint(8, 14)), -r.randrange(1500, 9000), "utilities", r.choice(["Power bill", "Broadband bill", "Gas bill", "Mobile bill"]))
        for _ in range(2):
            txn(day(year, month, r.randint(1, 28)), -income * r.uniform(.02, .07), "household", r.choice(["UPI groceries", "UPI dining", "UPI fuel", "UPI shopping"]))

    def purpose_payment(category, when):
        payees, low, high = PURPOSE_PAYMENTS[category]
        txn(when, -r.randrange(low, high, 500), category, r.choice(payees))

    if c["id"].startswith("C"):
        for category in c.get("payments", []):
            for when in (date(2026, 11, r.randint(3, 12)), date(2026, 11, r.randint(18, 28))):
                purpose_payment(category, when)
    else:
        if r.random() < .22:
            category = r.choice(list(PURPOSE_PAYMENTS))
            purpose_payment(category, date(2026, r.choice([9, 10, 11]), r.randint(1, 28)))
        if r.random() < .25:
            category = r.choice(list(PURPOSE_PAYMENTS))
            purpose_payment(category, date(2026, r.randint(1, 7), r.randint(1, 28)))
    for deposit in c["deposits"]:
        if deposit.get("close_reason") == "matured_to_savings":
            txn(date.fromisoformat(deposit["closed_on"]), deposit["amount"], "deposit_maturity", "Term deposit matured")

    for n, (when, amount, category, who) in enumerate(sorted(rows), 1):
        put("bank.txn", txn_id=f"{c['id']}_x{n:03}", account_id=account, posted_on=when.isoformat(), amount=amount, category=category, counterparty=who)
