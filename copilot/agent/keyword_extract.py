"""Reading a call with patterns, for when AI is off. Narrow on purpose: the RM confirms every line anyway."""
from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from .schemas import ExtractedFact, ExtractedPromise, Extraction

NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
           "twelve": 12, "fifteen": 15, "twenty": 20, "ek": 1, "do": 2, "teen": 3, "chaar": 4, "paanch": 5, "das": 10}
NUMBER = r"(\d+(?:\.\d+)?|%s)" % "|".join(NUMBERS)
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
PURPOSES = {"home_repairs": r"renovat|repair|kitchen|contractor|ghar", "wedding": r"wedding|shaadi", "course_fees": r"course|fees|admission",
            "moving": r"\bmov(e|ing)\b|shifting|new flat", "medical": r"hospital|medical", "travel": r"travel|holiday|trip"}


def _number(word: str) -> float:
    return float(NUMBERS.get(word.lower(), word))


def _amount(text: str) -> float | None:
    found = re.search(NUMBER + r"\s*(lakh|lac|crore)", text, re.I)
    return _number(found.group(1)) * (1e7 if found.group(2).lower() == "crore" else 1e5) if found else None


def _term(text: str) -> int | None:
    found = re.search(NUMBER + r"\s*(year|saal|month|mahine)", text, re.I)
    if not found:
        return None
    return int(_number(found.group(1)) * (12 if found.group(2).lower() in ("year", "saal") else 1))


def _date(text: str, today: date) -> date | None:
    found = None
    for match in re.finditer(r"(\d{1,2})\s+(%s)" % "|".join(MONTHS), text, re.I):
        day, month = int(match.group(1)), MONTHS[match.group(2).lower()]
        year = today.year + (month < today.month)
        if day <= calendar.monthrange(year, month)[1]:
            found = date(year, month, day)
    return found


def _due(text: str, today: date) -> date:
    low = text.lower()
    if re.search(r"tomorrow|\bkal\b", low):
        return today + timedelta(days=1)
    for index, name in enumerate(calendar.day_name):
        if name.lower() in low:
            return today + timedelta(days=(index - today.weekday()) % 7 or 7)
    return _date(low, today) or today


def extract(transcript: str, today: date) -> Extraction:
    lines = [(m.group(1).lower(), m.group(2).strip()) for m in re.finditer(r"^\s*(\w+)\s*:\s*(.+)$", transcript, re.M)]
    everything = " ".join(text for _, text in lines)
    purpose = next((p for p, pattern in PURPOSES.items() if re.search(pattern, everything, re.I)), None)
    facts: dict[str, ExtractedFact] = {}
    promises: list[ExtractedPromise] = []

    for speaker, text in lines:
        if speaker == "rm":
            if re.search(r"\b(i will|i'll|i shall)\b|bhej (dungi|dunga)|kar (dungi|dunga)", text, re.I):
                loan = "PL" in facts and facts["PL"].kind in ("interest", "need")
                what = "Send the EMI illustration" if re.search(r"\bemi\b|illustration", everything, re.I) else "Send the options discussed"
                promises.append(ExtractedPromise(product="PL" if loan else None, what=what, due_on=_due(text, today).isoformat()))
            continue
        turn_date = _date(text, today)
        for sentence in re.split(r"(?<=[.?!])\s+", text):
            low = sentence.lower()
            secured = re.search(r"against (my |the )?(fixed )?deposit", low)
            deposit = re.search(r"lump sum|fixed deposit|term deposit|put away", low) and not secured
            other = ("AL" if re.search(r"(car|auto|vehicle) loan", low) else "HL" if re.search(r"home loan|housing loan", low)
                     else "CC" if re.search(r"credit card", low) else None)
            loan = re.search(r"personal loan|\bemi\b|\bloan\b", low)
            product = other or ("PL" if secured or loan else "TD" if deposit else None)
            if not product:
                # A correction, such as a new date, applies to what was said before it.
                if (new_date := _date(sentence, today)) and "PL" in facts:
                    facts["PL"].needed_on = new_date.isoformat()
                continue
            if re.search(r"nahi (lena|chahiye)|do(n't| not) want|not interested|no longer need", low):
                facts[product] = ExtractedFact(kind="refusal", product=product, quote=sentence)
                promises = [p for p in promises if p.product != product]
                continue
            if secured:
                facts["PL"] = ExtractedFact(kind="secured_preference", product="PL", quote=sentence)
                continue
            needed = turn_date.isoformat() if turn_date and product == "PL" else None
            facts[product] = ExtractedFact(
                kind="need" if product == "TD" else "interest", product=product, quote=sentence,
                purpose=purpose if product == "PL" else None,
                use_of_funds=("business" if re.search(r"stock|business|shop", low) else "personal") if product == "PL" else None,
                amount=_amount(sentence), term_months=_term(sentence), needed_on=needed,
                lump_sum=True if product == "TD" and "lump sum" in low else None)
    return Extraction(facts=list(facts.values()), promises=promises)
