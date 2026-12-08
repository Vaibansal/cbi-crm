"""Shapes a model must answer in. Anything that does not fit is rejected before it reaches the database."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel

from ..domain.catalogue import PRODUCTS

Kind = Literal["interest", "need", "refusal", "deferral", "withdrawal", "secured_preference", "enquiry_closed"]
Product = Literal[PRODUCTS]
Purpose = Literal["home_repairs", "wedding", "course_fees", "moving", "medical", "travel", "inventory", "other"]


class ExtractedFact(BaseModel):
    kind: Kind
    product: Product
    quote: str
    purpose: Optional[Purpose] = None
    use_of_funds: Optional[Literal["personal", "business"]] = None
    amount: Optional[float] = None
    term_months: Optional[int] = None
    needed_on: Optional[str] = None      # YYYY-MM-DD
    lump_sum: Optional[bool] = None
    defer_until: Optional[str] = None    # YYYY-MM-DD


class ExtractedPromise(BaseModel):
    product: Optional[Product] = None
    what: str
    due_on: str                          # YYYY-MM-DD


class Extraction(BaseModel):
    facts: list[ExtractedFact]
    promises: list[ExtractedPromise]


class Written(BaseModel):
    id: str
    message: str


class Drafts(BaseModel):
    messages: list[Written]


class Verdict(BaseModel):
    id: str
    unsupported_claims: list[str]


class Verdicts(BaseModel):
    results: list[Verdict]
