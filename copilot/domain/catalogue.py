"""The products the assistant can rank, listed here and nowhere else. Their rules and signals are in the settings."""
from __future__ import annotations

# code: name on screen, name in a sentence
LABELS = {"PL": ("Personal loan", "personal loan"), "AL": ("Auto loan", "auto loan"), "HL": ("Home loan", "home loan"),
          "CC": ("Credit card", "credit card"), "TD": ("Term deposit", "term deposit"),
          "OD": ("Overdraft against deposit", "overdraft"), "INS": ("Insurance", "insurance cover")}
PRODUCTS = tuple(LABELS)
NOUN = {code: noun for code, (_, noun) in LABELS.items()}
# What an RM can ask when a pattern, not the customer, suggests the product.
QUESTION = {
    "PL": "Are there any bigger expenses coming up that you are planning for?",
    "AL": "Are you thinking of changing or buying a car this year?",
    "HL": "Is buying a home somewhere in your plans?",
    "CC": "How do you usually pay for bigger purchases and travel?",
    "TD": "Is there money you would like to keep aside for a while?",
    "OD": "If you need funds for a short while, would borrowing without breaking your deposit help?",
    "INS": "Does anyone depend on your income, and have you thought about cover for them?",
}


def a(product: str) -> str:
    """"an auto loan", "a home loan"."""
    return f"{'an' if NOUN[product][0] in 'aeiou' else 'a'} {NOUN[product]}"


def products() -> dict[str, dict]:
    """For the screens."""
    return {code: {"label": label, "noun": noun} for code, (label, noun) in LABELS.items()}

