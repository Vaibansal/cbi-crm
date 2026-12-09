from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass
class Fact:
    """Something a customer said. Only confirmed facts count as evidence."""
    id: str
    kind: str            # interest, need, refusal, deferral, withdrawal, secured_preference, enquiry_closed
    product: str
    status: str          # proposed, confirmed, rejected
    stated_at: datetime
    quote: str
    channel: str = "call"
    interaction_id: str | None = None
    purpose: str | None = None
    use: str | None = None
    amount: float | None = None
    term_months: int | None = None
    needed_on: date | None = None
    lump_sum: bool | None = None
    defer_until: date | None = None


@dataclass
class Promise:
    id: str
    product: str | None
    due_on: date
    what: str


@dataclass
class Deposit:
    account_id: str
    amount: float
    sole: bool
    lien: bool
    matures_on: date | None = None
    closed_on: date | None = None
    close_reason: str | None = None


@dataclass
class Payment:
    posted_on: date
    amount: float        # money in is positive
    category: str
    counterparty: str


HOLDING_WORDS = {"credit_card": "credit card", "fixed_deposit": "fixed deposit", "mutual_fund": "mutual fund",
                 "life_insurance": "life policy", "health_insurance": "health policy"}
COVER = ("life_insurance", "health_insurance")


@dataclass
class Holding:
    """Something the customer holds at another institution."""
    kind: str
    institution: str
    amount: float | None
    source: str          # credit_bureau, or told_to_rm
    recorded_on: date

    @property
    def label(self) -> str:
        return f"{HOLDING_WORDS[self.kind]} with {self.institution}"


@dataclass
class Customer:
    id: str
    name: str
    preferred_name: str
    portfolio: str
    work_type: str       # salaried, professional, business_owner
    segment: str
    language: str        # en, hinglish
    dob: date
    resident: bool = True
    kyc_valid_until: date | None = None
    salary_net_monthly: float | None = None
    salary_verified_on: date | None = None
    employed: bool = True
    owner_income: dict[str, float] = field(default_factory=dict)
    business_since: date | None = None
    credit_score: int | None = None
    credit_checked_on: date | None = None
    max_days_late_12m: int = 0
    monthly_debt: float = 0
    tier: str = "3"
    relationship_value: float | None = None
    deposits: list[Deposit] = field(default_factory=list)
    open_applications: list[dict] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)
    promises: list[Promise] = field(default_factory=list)
    permissions: dict[str, bool] = field(default_factory=dict)   # WhatsApp, by purpose
    permission_dates: dict[str, date] = field(default_factory=dict)
    last_whatsapp_inbound: datetime | None = None
    last_contact: datetime | None = None
    payments: list[Payment] = field(default_factory=list)
    balances: dict[str, list[float]] = field(default_factory=dict)  # month-end, oldest first, by product (SAV, CC)
    holds: set[str] = field(default_factory=set)                    # products with an open account
    not_interested: set[str] = field(default_factory=set)           # products they turned down when the RM asked
    last_offer: date | None = None                                  # last marketing message the RM approved
    elsewhere: list[Holding] = field(default_factory=list)          # what they hold at other institutions
    holdings_reviewed_on: date | None = None                        # when an RM last went through it with them
