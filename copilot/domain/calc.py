"""Money and date arithmetic. Figures shown to an RM come from here, never from a language model."""
from datetime import date


def emi(amount: float, months: int, annual_rate_pct: float) -> float:
    q = annual_rate_pct / 1200
    return amount * q * (1 + q) ** months / ((1 + q) ** months - 1)


def add_months(day: date, months: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    return date(year, month + 1, min(day.day, 28))


def age_on(born: date, day: date) -> int:
    return day.year - born.year - ((day.month, day.day) < (born.month, born.day))


def rupees(value: float) -> str:
    """Indian digit grouping: 1234567 -> ₹12,34,567."""
    digits = str(int(round(abs(value))))
    head, tail = digits[:-3], digits[-3:]
    while len(head) > 2:
        head, tail = head[:-2], head[-2:] + "," + tail
    grouped = f"{head},{tail}" if head else tail
    return ("-" if value < 0 else "") + "₹" + grouped


def day(d) -> str:
    """"9 December", the way dates are written to the RM and the customer."""
    return f"{d.day} {d:%B}"
