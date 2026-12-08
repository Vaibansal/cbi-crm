"""The products the assistant can rank, and the words used for them. Their rules and signals are in the settings."""
from __future__ import annotations

PRODUCTS = ("PL", "AL", "HL", "CC", "TD", "OD")
NOUN = {"PL": "personal loan", "AL": "auto loan", "HL": "home loan", "CC": "credit card", "TD": "term deposit", "OD": "overdraft"}
# What an RM can ask when a pattern, not the customer, suggests the product.
QUESTION = {
    "PL": "Are there any bigger expenses coming up that you are planning for?",
    "AL": "Are you thinking of changing or buying a car this year?",
    "HL": "Is buying a home somewhere in your plans?",
    "CC": "How do you usually pay for bigger purchases and travel?",
    "TD": "Is there money you would like to keep aside for a while?",
    "OD": "If you need funds for a short while, would borrowing without breaking your deposit help?",
}


def a(product: str) -> str:
    """"an auto loan", "a home loan"."""
    return f"{'an' if NOUN[product][0] in 'aeiou' else 'a'} {NOUN[product]}"
