"""Creates the CBI Bank data from a fixed seed: python data/generate.py
AI-written text is read from data/narratives. Without it, plain text from content.py is used."""
import argparse
import calendar
import csv
import hashlib
import json
import math
import random
import re
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import content as C
import transactions

ROOT = Path(__file__).resolve().parent
CASES = json.loads((ROOT / "cases.json").read_text(encoding="utf8"))
CASE_NOTES = json.loads((ROOT / "case_notes.json").read_text(encoding="utf8"))  # written by hand
SET = json.loads((ROOT / "settings.json").read_text(encoding="utf8"))
ASOF = datetime.fromisoformat(CASES["as_of"])
MONTHS = [date(y, m, calendar.monthrange(y, m)[1]).isoformat() for y, m in [(2025, 12)] + [(2026, m) for m in range(1, 12)]]
PORTFOLIOS = [f"P{i:02}" for i in range(1, 11)]
DEMO = ("P01", "P02")  # the two demo RMs: AI text, and no background loan evidence
RM_NAMES = [r["name"] for r in CASES["rms"]] + ["Naina Pai", "Dev Nath", "Alka Shah", "Ravi Ghosh", "Tara Sethi", "Mohan Sen", "Asha Mehta", "Uma Roy"]
SEED = 190127
TABLES = {}
for _table, _body in re.findall(r"CREATE TABLE ([\w.]+) \((.*?)\n\);", (ROOT / "schema.sql").read_text(encoding="utf8"), re.S):
    TABLES[_table] = [m.group(1) for line in _body.splitlines() if (m := re.match(r"  ([a-z]\w*)\s+", line))]


def rng(key):
    return random.Random(f"{SEED}:{key}")


def expanded(raw):
    return CASES["defaults"]["all"] | CASES["defaults"][raw["work_type"]] | raw


def add_months(d, n):
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, min(d.day, 28))


def between(r, a, b):
    a, b = (date.fromisoformat(x) if isinstance(x, str) else x for x in (a, b))
    return a + timedelta(days=r.randrange(max(1, (b - a).days)))


def annuity(rate_pct, months):
    """Loan amount that one rupee of monthly payment repays."""
    q = rate_pct / 1200
    return (1 - (1 + q) ** -months) / q


def stamp(d, r):
    return f"{d}T{r.randrange(9, 19):02}:{r.randrange(60):02}:00+05:30"


# ------------------------------------------------------------ customers

def loan_evidence(c, r):
    """A personal-loan conversation for a background customer in P03 to P10."""
    lang = c["language"]
    purpose = r.choice(list(C.PL_QUOTES))
    day = between(r, "2026-11-30", "2026-12-07")
    main = dict(product="PL", kind="interest", channel=r.choice(["call", "branch"]), status="confirmed", stated_at=stamp(day, r),
                quote=r.choice(C.PL_QUOTES[purpose][lang]), purpose=purpose, use="personal", needed_on=f"2026-12-{r.randint(15, 31)}")
    if r.random() < .4:
        main.update(amount=r.randrange(1, 25) * 100000, term_months=r.choice([12, 24, 36, 48, 60]))
    outcome = r.choice(["plain", "plain", "promise", "need", "open", "refusal", "withdrawal", "secured_preference", "deferral",
                        "business", "stale_score", "late", "proposed", "later"])
    if outcome in C.PL_END:
        main["stated_at"] = stamp(between(r, "2026-11-11", "2026-11-25"), r)
        end = dict(product="PL", kind=outcome, channel="call", status="confirmed", stated_at=stamp(day, r), quote=r.choice(C.PL_END[outcome][lang]))
        if outcome == "deferral":
            end["defer_until"] = "2027-02-01"
        c["facts"] += [main, end]
        return
    if outcome == "promise":
        c["promises"].append(dict(product="PL", due_on=f"2026-12-{r.randint(9, 16):02}", what="Send the EMI illustration the customer asked for"))
    elif outcome == "need":
        main.update(kind="need", quote=C.PL_NEED[purpose][lang], needed_on="2026-12-31")
    elif outcome == "open":
        c["open_applications"].append(dict(product="PL", opened_on="2026-12-07", case_owner="Loan Operations", next_action=r.choice(["Review documents", "Collect signed form", "Verify employer"])))
    elif outcome == "business":
        main.update(quote=r.choice(C.PL_BUSINESS[lang]), purpose="inventory", use="business")
    elif outcome == "stale_score":
        c["credit"]["checked_on"] = "2026-09-11"
    elif outcome == "late":
        c["credit"]["max_days_late_12m"] = r.randint(30, 60)
    elif outcome == "proposed":
        main["status"] = "proposed"
    elif outcome == "later":
        main["needed_on"] = "2027-02-20"
    c["facts"].append(main)


def deposit_evidence(c, r):
    lang = c["language"]
    main = dict(product="TD", kind="need", channel=r.choice(["call", "branch"]), status="confirmed", stated_at=stamp(between(r, "2026-11-30", "2026-12-07"), r),
                quote=r.choice(C.TD_QUOTES[lang]), lump_sum=True, term_months=12)
    outcome = r.choice(["plain", "plain", "open", "refusal", "deferral", "unsure", "proposed", "matured", "kyc"])
    if outcome == "matured":
        amount = max(10000, min(c["personal_value"].values()) // 5000 * 1000)
        c["deposits"].append(dict(amount=amount, holders="sole", lien=False, matures_on="2026-11-20", opened_on="2025-11-20", closed_on="2026-11-20", close_reason="matured_to_savings"))
        return
    if outcome == "open":
        c["open_applications"].append(dict(product="TD", opened_on="2026-12-07", case_owner="Branch Operations", next_action="Confirm funding account"))
    elif outcome in C.TD_END:
        main = dict(product="TD", kind=outcome, channel="call", status="confirmed", stated_at=main["stated_at"], quote=r.choice(C.TD_END[outcome][lang]))
        if outcome == "deferral":
            main["defer_until"] = "2027-02-01"
    elif outcome == "unsure":
        main.update(lump_sum=None, term_months=None, quote=r.choice(C.TD_UNSURE[lang]))
    elif outcome == "proposed":
        main["status"] = "proposed"
    elif outcome == "kyc":
        c["kyc_valid_until"] = "2026-11-12"
    c["facts"].append(main)


# How often a behaviour appears among customers. The same rates apply to everyone: no name is picked to answer a question.
HABITS = {"rent": .35, "raise": .18, "vehicle_finished": .11, "dealer": .14, "cab": .12, "property": .20, "other_card": .35,
          "travel": .18, "large_credit": .18, "card_high": .18, "idle": .16, "rising": .11, "saver": .10,
          "matured": .04, "maturing": .05}


def habits_for(cid):
    r = rng(cid + ":habits")
    return {name for name, rate in HABITS.items() if r.random() < rate}


def holdings(c, r, since):
    """Deposits, cards and loans for a background customer. Monthly debt is what these cost."""
    floor = min(c["personal_value"].values())
    if r.random() < .45 and floor > 100000:
        for _ in range(r.choice([1, 1, 1, 2])):
            matures = between(r, "2027-01-01", "2029-12-31")
            opened = max(add_months(matures, -12 * r.choice([1, 2, 3, 5])), date.fromisoformat(since))
            if opened > date(2026, 11, 1):
                opened = between(r, max(since, "2024-01-01"), "2026-10-31")
            c["deposits"].append(dict(amount=int(floor * r.uniform(.08, .28)) // 1000 * 1000, holders="joint" if r.random() < .25 else "sole",
                                      lien=r.random() < .1, matures_on=matures.isoformat(), opened_on=opened.isoformat()))
    income = c["salary"]["net_monthly"] if c["work_type"] == "salaried" else min(c["owner_income"].values()) / 12
    c["loans"], debt = [], 0
    for product, share, rate, terms, low, high, first in [("HL", .20, 8.5, (180, 240), .15, .30, "2012-01-01"), ("PL", .08, 12.0, (48, 60), .04, .10, "2023-06-01"),
                                                          ("AL", .07, 9.5, (60, 84), .05, .12, "2022-06-01")]:
        if r.random() >= share:
            continue
        emi, term = round(income * r.uniform(low, high), -2), r.choice(terms)
        opened = between(r, max(since, first), "2025-12-15")
        c["loans"].append(dict(product=product, emi=emi, rate=rate, term=term, opened=opened))
        debt += emi
    if r.random() < .50:
        spend = round(income * r.uniform(.05, .35), -2)
        c["loans"].append(dict(product="CC", spend=spend, opened=between(r, max(since, "2012-01-01"), "2025-12-15")))
        debt += round(spend * .05, -2)
    c["credit"]["monthly_debt"] = int(debt)


def vary(raw, c):
    """The hand-written cases share their defaults. Spread what no rule is testing, so they read like different people."""
    r = rng(c["id"] + ":person")
    if "dob" not in raw:
        c["dob"] = date(r.randint(1979, 1994), r.randint(1, 12), r.randint(1, 28)).isoformat()
    if "personal_value" not in raw:
        base, trend = r.uniform(11.5e6, 19e6), r.uniform(-.04, .14)
        c["personal_value"] = {m: int(base * (1 - trend * (len(MONTHS) - 1 - i) / len(MONTHS)) * r.uniform(.98, 1.02) / 100) * 100
                               for i, m in enumerate(MONTHS)}
    if "credit" not in raw:
        c["credit"] = c["credit"] | {"score": r.randrange(752, 842)}


def case_loans(c):
    """Accounts behind a hand-written customer's monthly repayments, so holdings and transactions agree with the credit check."""
    debt = c["credit"]["monthly_debt"]
    if not debt:
        return []
    opened = max(between(rng(c["id"] + ":loan"), "2018-01-01", "2023-12-31"), date.fromisoformat(c["since"]))
    if debt >= 15000:
        return [dict(product="HL", emi=debt, rate=8.5, term=240, opened=opened)]
    return [dict(product="CC", spend=debt * 20, opened=opened)]


def add_customers():
    people = [expanded(c) for c in CASES["customers"]]
    for raw, c in zip(CASES["customers"], people):
        vary(raw, c)
        c["since"] = "2026-10-01" if c["id"] == "C29" else between(rng(c["id"] + ":since"), "2010-01-01", "2020-12-31").isoformat()
        c["loans"] = case_loans(c)
        c["habits"] = set(c.get("behaviour", []))   # hand-written cases show only what their label says
        for d in c["deposits"] if c["deposits"] else []:
            d.setdefault("opened_on", add_months(date.fromisoformat(d["matures_on"]), -24).isoformat())
    names = sorted({f"{a} {b}" for a in C.FIRST for b in C.LAST} - {c["name"] for c in people} - set(RM_NAMES))
    rng("names").shuffle(names)
    for p in PORTFOLIOS:
        for j in range(500 - sum(c["portfolio"] == p for c in people)):
            cid = f"B{p[1:]}_{j + 1:03}"
            r = rng(cid)
            work = r.choices(["salaried", "professional", "business_owner"], [75, 10, 15])[0]
            c = expanded(dict(id=cid, portfolio=p, name=names.pop(), work_type=work))
            u = r.random()
            base = int((r.uniform(6.5e6, 15e6) if u < .095 else r.uniform(1.9e6, 6.4e6) if u < .30 else r.uniform(.07e6, 1.85e6)) / 100) * 100
            born = date(r.randint(1960, 2001 if work == "salaried" else 1992), r.randint(1, 12), r.randint(1, 28))
            c.update(segment=r.choices(["priority", "retail"], [75, 25])[0], dob=born.isoformat(), language="hinglish" if r.random() < .4 else "en",
                     personal_value={m: round(base * r.uniform(.975, 1.025)) for m in MONTHS},
                     whatsapp_permission={"marketing": r.random() < .75, "requested_service": r.random() < .9},
                     since=between(r, max(date(2010, 1, 1), add_months(born, 18 * 12 + 1)), "2025-12-01").isoformat(),
                     facts=[], promises=[], deposits=[], open_applications=[])
            c["salary"] = dict(employed=True, net_monthly=r.randrange(320, 2000) * 100, verified_on="2026-10-23")
            c["owner_income"] = {y: r.randrange(500, 4300) * 1000 for y in ["2024-25", "2025-26"]}
            c["started_on"] = between(r, add_months(born, 23 * 12), "2022-06-01").isoformat()
            c["credit"] = dict(score=r.randrange(710, 846), monthly_debt=0, max_days_late_12m=0, checked_on="2026-11-30")
            c["habits"] = habits_for(cid)
            holdings(c, r, c["since"])
            floor = min(c["personal_value"].values())
            if "matured" in c["habits"] and floor > 400000:
                c["deposits"].append(dict(amount=int(floor * .15) // 1000 * 1000, holders="sole", lien=False, matures_on="2026-11-24",
                                          opened_on="2025-11-24", closed_on="2026-11-24", close_reason="matured_to_savings"))
            if "maturing" in c["habits"] and floor > 400000:
                c["deposits"].append(dict(amount=int(floor * .12) // 1000 * 1000, holders="sole", lien=False,
                                          matures_on=f"2026-12-{r.randint(15, 30)}", opened_on="2025-12-01"))
            if p not in DEMO:
                if r.random() < .08:
                    loan_evidence(c, r)
                if r.random() < .08:
                    deposit_evidence(c, r)
            people.append(c)
    return people


# ------------------------------------------------------------ tables

def stringify(v):
    if v is None: return ""
    if isinstance(v, bool): return str(v).lower()
    if isinstance(v, dict): return json.dumps(v, ensure_ascii=False, sort_keys=True)
    if isinstance(v, list): return "{" + ",".join(v) + "}"
    return str(v)


def note_hash(customer, note):
    return hashlib.sha256(json.dumps([customer, note], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def build(cache=None):
    """Returns every table's rows, and for each demo customer the brief for its AI text."""
    cache = cache or {}
    rows = {t: [] for t in TABLES}

    def put(t, **row):
        if set(row) - set(TABLES[t]): raise ValueError((t, set(row) - set(TABLES[t])))
        rows[t].append(row)

    def party(pid, name, kind, p, start):
        put("bank.party", party_id=pid, name=name, kind=kind)
        put("bank.party_portfolio", party_id=pid, portfolio_code=p, valid_from=start)

    def account(a, product, owner, opened, **details):
        put("bank.account", account_id=a, product_id=product, opened_on=opened, has_lien=details.pop("lien", False), **details)
        put("bank.account_holder", account_id=a, party_id=owner, role="primary")

    def balance(a, month, value):
        put("bank.month_end_balance", account_id=a, month_end=month, balance=value)

    for p in SET["products"]: put("config.product", **p)
    put("config.rule_set", rule_version=SET["rule_version"], effective_from="2026-10-01", approved_by="CBI Bank product owner", rules=SET["rules"])
    for x in SET["rates"]: put("config.product_rate", **x)
    for p, name in zip(PORTFOLIOS, RM_NAMES):
        put("bank.rm", rm_id="RM" + p[1:], name=name)
        put("bank.rm_portfolio", rm_id="RM" + p[1:], portfolio_code=p, valid_from="2010-01-01")

    people, briefs, tiers = add_customers(), {}, defaultdict(list)
    for c in people:
        cid, p, since, r = c["id"], c["portfolio"], c["since"], rng(c["id"] + ":history")
        party(cid, c["name"], "person", p, since)
        put("bank.customer", customer_id=cid, preferred_name=c["name"].split()[0], date_of_birth=c["dob"], resident=c["resident"], retail_segment=c["segment"],
            work_type=c["work_type"], preferred_language=c["language"], kyc_valid_until=c["kyc_valid_until"], customer_since=since)
        if c["work_type"] == "salaried":
            put("bank.salary_record", customer_id=cid, **c["salary"])
        else:
            put("bank.owner_history", customer_id=cid, started_on=c["started_on"])
            for year, amount in c["owner_income"].items(): put("bank.owner_income", customer_id=cid, tax_year=year, post_tax_income=amount, verified_on="2026-10-23")
        credit = dict(c["credit"])
        credit["monthly_debt_payments"] = credit.pop("monthly_debt")
        put("bank.credit_check", customer_id=cid, **credit)
        money(c, r, party, account, balance, put)
        if p in DEMO:
            transactions.add(c, rng(cid + ":txn"), put)
        for purpose, active in c["whatsapp_permission"].items():
            label = purpose.replace("_", " ")
            if not active and r.random() < .55:
                put("bank.contact_permission", customer_id=cid, channel="whatsapp", purpose=purpose, recorded_at=since + "T12:00:00+05:30", granted=True, wording=f"Agrees to WhatsApp messages for {label}")
            put("bank.contact_permission", customer_id=cid, channel="whatsapp", purpose=purpose, recorded_at="2026-11-02T09:00:00+05:30", granted=active,
                wording=f"Agrees to WhatsApp messages for {label}" if active else f"Does not want WhatsApp messages for {label}")
        for j, a in enumerate(c["open_applications"]):
            put("bank.application", application_id=f"{cid}_app{j}", customer_id=cid, product_id=a["product"], status="open", **{k: v for k, v in a.items() if k != "product"})
        conversations(c, r, cache, briefs, put)
    relationships(people, rows, party, account, balance, put)
    # Relationship value: everything the customer holds with or owes to the bank, at the latest month end.
    owner = {h["account_id"]: h["party_id"] for h in rows["bank.account_holder"] if h["role"] == "primary"}
    total = Counter()
    for b in rows["bank.month_end_balance"]:
        if b["month_end"] == MONTHS[-1]:
            total[owner[b["account_id"]]] += b["balance"]
    for c in people:
        tiers[c["segment"]].append((c["id"], total[c["id"]] if c["since"] <= MONTHS[-3] else None))
    for group in tiers.values():
        values = sorted((v for _, v in group if v is not None), reverse=True)
        top, mid = (values[math.ceil(len(values) * share) - 1] for share in (.1, .3))
        for cid, v in group:
            put("crm.value_tier", customer_id=cid, as_of_month=MONTHS[-1], relationship_value=v, tier="insufficient_history" if v is None else "1" if v >= top else "2" if v >= mid else "3")
    return rows, briefs


def monthly_income(c):
    return c["salary"]["net_monthly"] if c["work_type"] == "salaried" else min(c["owner_income"].values()) / 12


def money(c, r, party, account, balance, put):
    cid, since = c["id"], c["since"]
    account(cid + "_SAV", "SAV", cid, since)
    habits, income, own = c.get("habits", set()), monthly_income(c), rng(cid + ":savings")
    # Most people keep a few months' income in savings and invest the rest. Some leave far more lying there.
    level = own.uniform(14, 30) if "idle" in habits else own.uniform(2, 8)
    values = [c["personal_value"].get(m, next(iter(c["personal_value"].values()))) for m in MONTHS]
    has_mf = r.random() < .6 or cid.startswith("C") or max(values) > income * level
    if has_mf:
        account(cid + "_MF", "MF", cid, max(since, "2016-04-01") if cid == "C29" else between(r, since, "2025-12-09").isoformat())
    for j, d in enumerate(c["deposits"]):
        a = f"{cid}_TD{j}"
        account(a, "TD", cid, d["opened_on"], **{k: v for k, v in d.items() if k not in ("amount", "holders", "opened_on")})
        if d["holders"] == "joint":
            joint = f"{cid}_joint"
            if j == 0 or c["deposits"][0]["holders"] != "joint":
                party(joint, f"{r.choice(C.FIRST)} {c['name'].split()[-1]}", "person", c["portfolio"], d["opened_on"])
            put("bank.account_holder", account_id=a, party_id=joint, role="joint")
    for m in MONTHS:
        if m < since: continue
        left = c["personal_value"].get(m, next(iter(c["personal_value"].values())))
        for j, d in enumerate(c["deposits"]):
            if d["opened_on"] <= m <= d.get("closed_on", "9999"):
                balance(f"{cid}_TD{j}", m, d["amount"])
                left -= d["amount"]
        i = MONTHS.index(m)
        savings = income * level * own.uniform(.99, 1.01)
        if "rising" in habits and i >= 8:
            savings *= 1.07 ** (i - 7)
        if "saver" in habits and i >= 6:
            savings += (i - 5) * 1.2 * income
        mf = max(0, left - int(savings)) if has_mf else 0
        balance(cid + "_SAV", m, left - mf)
        if has_mf: balance(cid + "_MF", m, mf)
    for loan in c["loans"]:
        a, opened = f"{cid}_{loan['product']}", loan["opened"]
        if loan["product"] == "CC":
            account(a, "CC", cid, opened.isoformat())
            for m in MONTHS:
                high = "card_high" in habits and m in MONTHS[-2:]
                amount = monthly_income(c) * r.uniform(.48, .75) if high else min(loan["spend"] * r.uniform(.6, 1.4), monthly_income(c) * .35)
                if m >= opened.isoformat(): balance(a, m, round(amount))
        else:
            account(a, loan["product"], cid, opened.isoformat(), matures_on=add_months(opened, loan["term"]).isoformat())
            for m in MONTHS:
                if m < opened.isoformat(): continue
                paid = (int(m[:4]) - opened.year) * 12 + int(m[5:7]) - opened.month
                balance(a, m, round(loan["emi"] * annuity(loan["rate"], loan["term"] - paid)))


def conversations(c, r, cache, briefs, put):
    cid, p, rm, lang = c["id"], c["portfolio"], "RM" + c["portfolio"][1:], c["language"]
    history = []

    def add(when, channel, body, direction="inbound", **brief):
        iid = f"{cid}_i{len(history)}"
        history.append((dict(interaction_id=iid, customer_id=cid, rm_id=rm, channel=channel, direction=direction, occurred_at=when, language=lang, body=body), brief))
        return iid

    for j, f in enumerate(c["facts"]):
        promise = next((x for x in c["promises"] if x["product"] == f["product"] and f["kind"] in ("interest", "need")), None)
        known = {k: f[k] for k in ("purpose", "use", "amount", "term_months", "needed_on") if f.get(k) is not None}
        iid = add(f["stated_at"], f["channel"], f["quote"], quote=f["quote"], known=known, promise=promise and f"{promise['what']}, by {promise['due_on']}")
        decided = None
        if f["status"] == "confirmed":
            decided = (datetime.fromisoformat(f["stated_at"]) + timedelta(minutes=6)).isoformat()
        put("crm.fact", fact_id=f"{cid}_f{j}", customer_id=cid, interaction_id=iid, product_id=f["product"], use_of_funds=f.get("use"),
            decided_by=rm if decided else None, decided_at=decided, **{k: v for k, v in f.items() if k not in ("product", "channel", "use")})
        if promise and j == 0:
            put("crm.task", task_id=f"{cid}_t0", customer_id=cid, rm_id=rm, product_id=promise["product"], kind="promise", description=promise["what"], due_on=promise["due_on"], status="open",
                interaction_id=iid, confirmed_at=(datetime.fromisoformat(f["stated_at"]) + timedelta(minutes=8)).isoformat())
    seen = c["last_whatsapp_inbound"]
    if seen and all(i["occurred_at"] != seen for i, _ in history):
        add(seen, "whatsapp", "Hi, what time does the branch open on Monday?", situation="Asked on WhatsApp what time the branch opens on Monday")
    age = (ASOF.date() - date.fromisoformat(c["dob"])).days // 365
    owner = c["work_type"] == "business_owner"
    fits = [t for t in C.TOPICS if t[0] in ("any", "owner" if owner else "salaried" if c["work_type"] == "salaried" else "any") and t[1] <= age <= t[2]]
    start = max(c["since"], "2025-12-10")

    def plain(t, later=False):
        return r.choice(C.OPENERS[lang]) + (t[6] if lang == "hinglish" else t[5 if later else 4] + ".") + r.choice(C.CLOSERS[lang])

    if cid.startswith("C"):
        visits = {"C06", "C09", "C10", "C03", "C07", "C11", "C12", "C17", "C18", "C27", "C28"}
        add(stamp(between(r, start, "2026-11-01"), r), "branch" if cid in visits else "call", "")
        for i, _ in history: i["body"] = CASE_NOTES[i["interaction_id"]]
    elif p in DEMO:
        t, other = r.sample(fits, 2)
        first = between(r, start, "2026-07-29")
        second = between(r, first + timedelta(days=21), "2026-12-03")
        add(stamp(first, r), r.choice(["call", "branch", "whatsapp"]), plain(t), situation=t[4])
        add(stamp(second, r), r.choice(["call", "branch", "whatsapp"]), plain(t, True), situation=f"{t[5]}. Also: {other[4]}")
    else:
        for t in r.sample(fits, max(0, r.randint(1, 4) - len(history))):
            add(stamp(between(r, start, "2026-12-03"), r), r.choice(["call", "branch", "whatsapp", "email"]), plain(t), direction=r.choice(["inbound", "inbound", "outbound"]))
    if p in DEMO and cid.startswith("B"):
        who = dict(customer=c["name"], rm=RM_NAMES[int(p[1:]) - 1], work=c["work_type"], language=lang)
        briefs[cid] = who | {"notes": []}
        for i, brief in history:
            note = dict(id=i["interaction_id"], date=i["occurred_at"][:16], channel=i["channel"], **{k: v for k, v in brief.items() if v})
            briefs[cid]["notes"].append(note)
            saved_text = cache.get(note["id"])
            if saved_text and saved_text["hash"] == note_hash(who, note): i["body"] = saved_text["text"]
    for i, _ in history:
        put("crm.interaction", **i)


def relationships(people, rows, party, account, balance, put):
    r = rng("links")
    by_id = {c["id"]: c for c in people}
    background = [c for c in people if c["id"].startswith("B")]
    today = "2026-11-28"

    def link(a, kind, b, start, purpose="sales_context", to_account=False):
        put("bank.relationship", relationship_id=f"rel_{len(rows['bank.relationship']) + 1}", from_party_id=a, link=kind, to_party_id=None if to_account else b,
            to_account_id=b if to_account else None, source=r.choice(["KYC form", "Account opening form", "RM note"]), permitted_purpose=purpose, valid_from=start)

    firm_names = sorted({f"{a} {b}" for a in C.BUSINESS_FIRST for b in C.BUSINESS_LAST})
    r.shuffle(firm_names)

    def firm(owner, name=None, cash=None):
        biz = owner["id"] + "_biz"
        start = max(owner["since"], owner["started_on"])
        party(biz, name or firm_names.pop(), "business", owner["portfolio"], start)
        link(owner["id"], "owns", biz, start)
        account(biz + "_CUR", "CUR", biz, start)
        level = cash or r.randrange(2, 90) * 100000
        for m in MONTHS: balance(biz + "_CUR", m, level if cash else round(level * r.uniform(.7, 1.3)))
        return biz, start

    # Businesses of the handwritten customers. Priya's co-owner sits in another portfolio on purpose.
    co_owner = next(c for c in background if c["portfolio"] == "P02" and c["work_type"] == "business_owner")
    biz, start = firm(by_id["C02"], "Kesar Loomworks Pvt Ltd")
    link(co_owner["id"], "owns", biz, max(start, co_owner["since"]))
    company = by_id["C28"]["company"]
    firm(by_id["C28"], company["name"], company["current_account_balance"])
    for cid, name in [("C10", "Agarwal Home Store"), ("C15", "Gupta General Stores"), ("C30", "Ansari Woodcraft")]: firm(by_id[cid], name)

    owners = [c for c in background if c["work_type"] == "business_owner" and r.random() < .5]
    for c in owners:
        biz, start = firm(c)
        if r.random() < .2:
            partner = r.choice([x for x in background if x["work_type"] == "business_owner" and x is not c])
            link(partner["id"], "owns", biz, max(start, partner["since"]))
    for p in PORTFOLIOS:
        staff = [c for c in background if c["portfolio"] == p and c["work_type"] == "salaried"]
        r.shuffle(staff)
        for j in range(4):
            employer = f"E{p[1:]}_{j + 1}"
            party(employer, f"{C.BUSINESS_FIRST[(int(p[1:]) * 4 + j) % len(C.BUSINESS_FIRST)]} {r.choice(C.EMPLOYER_LAST)} Ltd", "business", p, "2010-01-01")
            for _ in range(r.randint(3, 6)):
                c = staff.pop()
                link(c["id"], "works_for", employer, between(r, max(c["since"], "2015-01-01"), today).isoformat())
    family, referred, pairs = Counter(), Counter(), set()
    surname = defaultdict(list)
    for c in background: surname[c["name"].split()[-1]].append(c)
    while len(pairs) < 150:
        a, b = r.sample(r.choice(list(surname.values())), 2)
        pair = tuple(sorted([a["id"], b["id"]]))
        near = a["portfolio"] == b["portfolio"] or r.random() < .12
        if pair in pairs or not near or family[a["id"]] >= 2 or family[b["id"]] >= 2: continue
        pairs.add(pair)
        family.update(pair)
        link(pair[0], "family_of", pair[1], max(a["since"], b["since"]))
    done = set()
    while len(done) < 90:
        new, old = r.sample(background, 2)
        if new["id"] in done or old["since"] >= new["since"] or referred[old["id"]] >= 2 or (new["portfolio"] != old["portfolio"] and r.random() > .05): continue
        done.add(new["id"])
        referred[old["id"]] += 1
        link(new["id"], "referred_by", old["id"], new["since"], "service_only")
    borrowers = [c for c in background if any(x["product"] == "HL" for x in c["loans"])]
    for b in r.sample(borrowers, 40):
        guarantor = r.choice([c for c in background if c is not b and (c["portfolio"] == b["portfolio"] or r.random() < .02)])
        opened = next(x["opened"] for x in b["loans"] if x["product"] == "HL").isoformat()
        link(guarantor["id"], "guarantees", b["id"] + "_HL", max(opened, guarantor["since"]), "service_only", True)


def saved():
    cache = {}
    for path in sorted((ROOT / "narratives").glob("*.json")):
        cache.update(json.loads(path.read_text(encoding="utf8")))
    return cache


def write(out, cache):
    rows, briefs = build(cache)
    out.mkdir(parents=True, exist_ok=True)
    for table, fields in TABLES.items():
        with (out / (table + ".csv")).open("w", encoding="utf8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows({k: stringify(v) for k, v in row.items()} for row in rows[table])
    return briefs


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "generated")
    write(parser.parse_args().out, saved())
