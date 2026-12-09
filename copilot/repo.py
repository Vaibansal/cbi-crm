"""All the product's SQL lives here (the System log's read-only views are in observability.py).
Reads of customer data are limited to the RM's own portfolio."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta

from psycopg.types.json import Jsonb

from .domain.models import Customer, Deposit, Fact, Holding, Payment, Promise


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def rm(conn, rm_id: str) -> dict | None:
    row = conn.execute("SELECT rm_id, name FROM bank.rm WHERE rm_id = %s", [rm_id]).fetchone()
    if row:
        row["portfolios"] = [r["portfolio_code"] for r in conn.execute(
            "SELECT portfolio_code FROM bank.rm_portfolio WHERE rm_id = %s AND valid_to IS NULL", [rm_id])]
    return row


def rms(conn) -> list[dict]:
    return conn.execute("SELECT rm_id, name FROM bank.rm ORDER BY rm_id").fetchall()


def rule_set(conn) -> tuple[str, dict]:
    row = conn.execute("SELECT rule_version, rules FROM config.rule_set ORDER BY effective_from DESC LIMIT 1").fetchone()
    return row["rule_version"], row["rules"]


def product_names(conn) -> dict[str, str]:
    return {r["product_id"]: r["name"] for r in conn.execute("SELECT product_id, name FROM config.product")}


def customers(conn, portfolios: list[str], now: datetime, ids: list[str] | None = None) -> list[Customer]:
    """Loads customers of the given portfolios with everything the rules need."""
    scope = """SELECT c.customer_id FROM bank.customer c
               JOIN bank.party_portfolio pp ON pp.party_id = c.customer_id AND pp.valid_to IS NULL
               WHERE pp.portfolio_code = ANY(%(portfolios)s)"""
    if ids is not None:
        scope += " AND c.customer_id = ANY(%(ids)s)"
    args = {"portfolios": portfolios, "ids": ids, "now": now, "since": now.date() - timedelta(days=400)}

    def query(statement: str) -> list[dict]:
        return conn.execute(f"WITH s AS ({scope}) {statement}", args).fetchall()

    def grouped(statement: str) -> dict[str, list[dict]]:
        out = defaultdict(list)
        for row in query(statement):
            out[row["customer_id"]].append(row)
        return out

    base = query("""SELECT c.*, p.name, pp.portfolio_code FROM s JOIN bank.customer c USING (customer_id)
                    JOIN bank.party p ON p.party_id = c.customer_id
                    JOIN bank.party_portfolio pp ON pp.party_id = c.customer_id AND pp.valid_to IS NULL
                    ORDER BY c.customer_id""")
    salary = grouped("SELECT r.* FROM bank.salary_record r JOIN s USING (customer_id) ORDER BY verified_on")
    income = grouped("SELECT r.* FROM bank.owner_income r JOIN s USING (customer_id)")
    started = grouped("SELECT r.* FROM bank.owner_history r JOIN s USING (customer_id)")
    credit = grouped("SELECT r.* FROM bank.credit_check r JOIN s USING (customer_id) ORDER BY checked_on")
    tier = grouped("SELECT r.* FROM crm.value_tier r JOIN s USING (customer_id) ORDER BY as_of_month")
    applications = grouped("SELECT r.* FROM bank.application r JOIN s USING (customer_id) WHERE r.status = 'open'")
    facts = grouped("""SELECT f.*, i.channel FROM crm.fact f JOIN s USING (customer_id)
                       JOIN crm.interaction i USING (interaction_id) ORDER BY f.stated_at""")
    promises = grouped("""SELECT t.* FROM crm.task t JOIN s USING (customer_id)
                          WHERE t.kind = 'promise' AND t.status = 'open' AND t.confirmed_at <= %(now)s""")
    permissions = grouped("""SELECT DISTINCT ON (p.customer_id, p.purpose) p.* FROM bank.contact_permission p JOIN s USING (customer_id)
                             WHERE p.channel = 'whatsapp' AND p.recorded_at <= %(now)s
                             ORDER BY p.customer_id, p.purpose, p.recorded_at DESC""")
    contact = {r["customer_id"]: r for r in query("""
        SELECT i.customer_id, max(i.occurred_at) AS last_contact,
               max(i.occurred_at) FILTER (WHERE i.channel = 'whatsapp' AND i.direction = 'inbound') AS last_inbound
        FROM crm.interaction i JOIN s USING (customer_id) WHERE i.occurred_at <= %(now)s GROUP BY i.customer_id""")}
    deposits = grouped("""SELECT h.party_id AS customer_id, a.*,
                            (SELECT count(*) FROM bank.account_holder x WHERE x.account_id = a.account_id) AS holders,
                            coalesce((SELECT balance FROM bank.month_end_balance b WHERE b.account_id = a.account_id
                                      ORDER BY month_end DESC LIMIT 1), 0) AS balance
                          FROM s JOIN bank.account_holder h ON h.party_id = s.customer_id AND h.role = 'primary'
                          JOIN bank.account a ON a.account_id = h.account_id AND a.product_id = 'TD'""")
    payments = grouped("""SELECT h.party_id AS customer_id, t.posted_on, t.amount, t.category, t.counterparty
                          FROM s JOIN bank.account_holder h ON h.party_id = s.customer_id AND h.role = 'primary'
                          JOIN bank.txn t ON t.account_id = h.account_id
                          WHERE t.posted_on >= %(since)s AND t.posted_on <= (%(now)s)::date
                            AND t.category NOT IN ('household','utilities') ORDER BY t.posted_on""")

    month_ends = grouped("""SELECT h.party_id AS customer_id, a.product_id, b.month_end, sum(b.balance) AS balance
                          FROM s JOIN bank.account_holder h ON h.party_id = s.customer_id AND h.role = 'primary'
                          JOIN bank.account a ON a.account_id = h.account_id AND a.product_id IN ('SAV','CC')
                          JOIN bank.month_end_balance b ON b.account_id = a.account_id
                          WHERE b.month_end <= (%(now)s)::date
                          GROUP BY h.party_id, a.product_id, b.month_end ORDER BY b.month_end""")
    holds = grouped("""SELECT h.party_id AS customer_id, a.product_id FROM s
                       JOIN bank.account_holder h ON h.party_id = s.customer_id AND h.role = 'primary'
                       JOIN bank.account a ON a.account_id = h.account_id AND a.closed_on IS NULL""")
    turned_down = grouped("""SELECT r.customer_id, r.product_id FROM crm.outcome o JOIN crm.recommendation r USING (recommendation_id)
                             JOIN s ON s.customer_id = r.customer_id
                             WHERE o.outcome = 'not_interested' AND o.recorded_at <= %(now)s
                               AND o.recorded_at >= (%(now)s)::timestamptz - interval '90 days'""")
    elsewhere = grouped("SELECT r.* FROM bank.external_holding r JOIN s USING (customer_id) ORDER BY recorded_on, holding_id")
    offers = grouped("""SELECT r.customer_id, max(a.acted_at) AS at FROM crm.rm_action a
                        JOIN crm.recommendation r USING (recommendation_id) JOIN s ON s.customer_id = r.customer_id
                        WHERE a.action = 'simulated_send' AND a.acted_at <= %(now)s GROUP BY r.customer_id""")

    out = []
    for r in base:
        i = r["customer_id"]
        sal = salary[i][-1] if salary[i] else None
        check = credit[i][-1] if credit[i] else None
        value = tier[i][-1] if tier[i] else None
        seen = contact.get(i, {})
        out.append(Customer(
            id=i, name=r["name"], preferred_name=r["preferred_name"], portfolio=r["portfolio_code"],
            work_type=r["work_type"], segment=r["retail_segment"], language=r["preferred_language"], dob=r["date_of_birth"],
            resident=r["resident"], kyc_valid_until=r["kyc_valid_until"],
            salary_net_monthly=float(sal["net_monthly"]) if sal else None,
            salary_verified_on=sal["verified_on"] if sal else None, employed=sal["employed"] if sal else True,
            owner_income={x["tax_year"]: float(x["post_tax_income"]) for x in income[i]},
            business_since=started[i][0]["started_on"] if started[i] else None,
            credit_score=check["score"] if check else 0,
            credit_checked_on=check["checked_on"] if check else now.date() - timedelta(days=9999),
            max_days_late_12m=check["max_days_late_12m"] if check else 0,
            monthly_debt=float(check["monthly_debt_payments"]) if check else 0,
            tier=value["tier"] if value else "insufficient_history",
            relationship_value=float(value["relationship_value"]) if value and value["relationship_value"] is not None else None,
            deposits=[Deposit(d["account_id"], float(d["balance"]), d["holders"] == 1, d["has_lien"], d["matures_on"],
                              d["closed_on"], d["close_reason"]) for d in deposits[i]],
            open_applications=[{"product": a["product_id"], "opened_on": a["opened_on"], "case_owner": a["case_owner"], "next_action": a["next_action"]}
                               for a in applications[i]],
            facts=[Fact(f["fact_id"], f["kind"], f["product_id"], f["status"], f["stated_at"], f["quote"], f["channel"],
                        f["interaction_id"], f["purpose"], f["use_of_funds"],
                        float(f["amount"]) if f["amount"] is not None else None, f["term_months"], f["needed_on"],
                        f["lump_sum"], f["defer_until"]) for f in facts[i]],
            promises=[Promise(t["task_id"], t["product_id"], t["due_on"], t["description"]) for t in promises[i]],
            permissions={p["purpose"]: p["granted"] for p in permissions[i]},
            permission_dates={p["purpose"]: p["recorded_at"].date() for p in permissions[i]},
            last_whatsapp_inbound=seen.get("last_inbound"), last_contact=seen.get("last_contact"),
            payments=[Payment(t["posted_on"], float(t["amount"]), t["category"], t["counterparty"]) for t in payments[i]],
            balances={code: [float(x["balance"]) for x in month_ends[i] if x["product_id"] == code] for code in ("SAV", "CC")},
            holds={x["product_id"] for x in holds[i]},
            not_interested={x["product_id"] for x in turned_down[i]},
            last_offer=offers[i][0]["at"].date() if offers[i] else None,
            elsewhere=[Holding(h["kind"], h["institution"], float(h["amount"]) if h["amount"] is not None else None, h["source"],
                               h["recorded_on"]) for h in elsewhere[i]],
            holdings_reviewed_on=r["holdings_reviewed_on"],
        ))
    return out


def find_by_name(conn, portfolios: list[str], name: str) -> list[dict]:
    """Name search inside the portfolio only, so it cannot reveal that someone else banks here."""
    words = [w for w in name.split() if w]
    if not words:
        return []
    clause = " AND ".join("p.name ILIKE %s" for _ in words)
    return conn.execute(f"""SELECT c.customer_id, p.name, c.work_type FROM bank.customer c
        JOIN bank.party p ON p.party_id = c.customer_id
        JOIN bank.party_portfolio pp ON pp.party_id = c.customer_id AND pp.valid_to IS NULL
        WHERE pp.portfolio_code = ANY(%s) AND {clause} ORDER BY p.name LIMIT 10""",
                        [portfolios, *[f"%{w}%" for w in words]]).fetchall()


def interactions(conn, customer_id: str, now: datetime, limit: int = 8) -> list[dict]:
    return conn.execute("""SELECT interaction_id, channel, direction, occurred_at, body FROM crm.interaction
                           WHERE customer_id = %s AND occurred_at <= %s ORDER BY occurred_at DESC LIMIT %s""",
                        [customer_id, now, limit]).fetchall()


def search_notes(conn, portfolios: list[str], words: str, now: datetime, limit: int = 10) -> list[dict]:
    """Full-text search over notes and transcripts of the RM's own customers."""
    return conn.execute("""SELECT i.customer_id, p.name, i.channel, i.occurred_at, i.body
        FROM crm.interaction i
        JOIN bank.party p ON p.party_id = i.customer_id
        JOIN bank.party_portfolio pp ON pp.party_id = i.customer_id AND pp.valid_to IS NULL
        WHERE pp.portfolio_code = ANY(%(p)s) AND i.occurred_at <= %(now)s
          AND to_tsvector('simple', i.body) @@ websearch_to_tsquery('simple', %(q)s)
        ORDER BY i.occurred_at DESC LIMIT %(n)s""", {"p": portfolios, "now": now, "q": words, "n": limit}).fetchall()


def tasks(conn, rm_id: str, now: datetime) -> list[dict]:
    return conn.execute("""SELECT t.task_id, t.customer_id, p.name, t.kind, t.description, t.product_id, t.due_on, t.status
        FROM crm.task t JOIN bank.party p ON p.party_id = t.customer_id
        JOIN bank.party_portfolio pp ON pp.party_id = t.customer_id AND pp.valid_to IS NULL
        JOIN bank.rm_portfolio r ON r.portfolio_code = pp.portfolio_code AND r.rm_id = t.rm_id AND r.valid_to IS NULL
        WHERE t.rm_id = %s AND t.status = 'open' AND t.confirmed_at <= %s ORDER BY t.due_on, p.name""",
                        [rm_id, now]).fetchall()


def relationships(conn, portfolios: list[str], customer_id: str) -> list[dict]:
    """Links usable in a sales conversation, to parties this RM may see. Guarantees and referrals never appear."""
    return conn.execute("""
        WITH visible AS (SELECT party_id FROM bank.party_portfolio WHERE valid_to IS NULL AND portfolio_code = ANY(%(p)s))
        SELECT r.link, r.from_party_id, a.name AS from_name, a.kind AS from_kind,
               r.to_party_id, b.name AS to_name, b.kind AS to_kind, r.source, r.valid_from
        FROM bank.relationship r
        JOIN bank.party a ON a.party_id = r.from_party_id
        JOIN bank.party b ON b.party_id = r.to_party_id
        WHERE r.permitted_purpose = 'sales_context' AND r.valid_to IS NULL
          AND (r.from_party_id = %(c)s OR r.to_party_id = %(c)s)
          AND r.from_party_id IN (SELECT party_id FROM visible) AND r.to_party_id IN (SELECT party_id FROM visible)
        ORDER BY r.link, b.name""", {"p": portfolios, "c": customer_id}).fetchall()


def holdings(conn, customer_id: str) -> list[dict]:
    return conn.execute("""SELECT a.account_id, a.product_id, p.name AS product, p.kind, h.role, a.opened_on, a.matures_on,
            a.closed_on, a.has_lien,
            (SELECT balance::float FROM bank.month_end_balance b WHERE b.account_id = a.account_id
              ORDER BY month_end DESC LIMIT 1) AS balance
        FROM bank.account_holder h JOIN bank.account a USING (account_id) JOIN config.product p USING (product_id)
        WHERE h.party_id = %s ORDER BY (a.closed_on IS NOT NULL), p.kind, a.opened_on""", [customer_id]).fetchall()


def balance_history(conn, customer_ids: list[str]) -> list[dict]:
    """Month-end balances of the customer's own accounts, by customer, month and kind of product."""
    return conn.execute("""SELECT h.party_id AS customer_id, b.month_end, p.kind, sum(b.balance)::float AS balance
        FROM bank.account_holder h JOIN bank.account a USING (account_id) JOIN config.product p USING (product_id)
        JOIN bank.month_end_balance b ON b.account_id = a.account_id
        WHERE h.party_id = ANY(%s) AND h.role = 'primary'
        GROUP BY h.party_id, b.month_end, p.kind ORDER BY b.month_end""", [customer_ids]).fetchall()


def transactions(conn, customer_id: str, now: datetime, limit: int = 40) -> list[dict]:
    return conn.execute("""SELECT t.posted_on, t.amount::float AS amount, t.category, t.counterparty
        FROM bank.account_holder h JOIN bank.txn t USING (account_id)
        WHERE h.party_id = %s AND h.role = 'primary' AND t.posted_on <= (%s)::date
        ORDER BY t.posted_on DESC, t.txn_id LIMIT %s""", [customer_id, now, limit]).fetchall()


def open_tasks_for(conn, customer_id: str) -> set[str]:
    return {r["description"] for r in conn.execute("SELECT description FROM crm.task WHERE customer_id = %s AND status = 'open'", [customer_id])}


# ------------------------------------------------------------ writes

def add_follow_up(conn, rm_id: str, customer_id: str, description: str, due_on, now: datetime) -> None:
    if description not in open_tasks_for(conn, customer_id):
        conn.execute("""INSERT INTO crm.task (task_id, customer_id, rm_id, kind, description, due_on, status, confirmed_at)
                        VALUES (%s,%s,%s,'follow_up',%s,%s,'open',%s)""", [new_id("t"), customer_id, rm_id, description, due_on, now])


def record_whatsapp_consent(conn, customer_id: str, how: str, rm_name: str, now: datetime) -> None:
    for purpose in ("marketing", "requested_service"):
        conn.execute("""INSERT INTO bank.contact_permission VALUES (%s,'whatsapp',%s,%s,true,%s)
                        ON CONFLICT (customer_id, channel, purpose, recorded_at) DO UPDATE SET granted = true, wording = excluded.wording""",
                     [customer_id, purpose, now, f"Agreed to WhatsApp messages ({how}), recorded by {rm_name}"])


def record_salary_proof(conn, customer_id: str, now: datetime) -> None:
    conn.execute("""INSERT INTO bank.salary_record (customer_id, verified_on, employed, net_monthly)
                    SELECT customer_id, %(day)s, employed, net_monthly FROM bank.salary_record
                    WHERE customer_id = %(c)s ORDER BY verified_on DESC LIMIT 1 ON CONFLICT DO NOTHING""",
                 {"c": customer_id, "day": now.date()})

def save_outcome(conn, rm_id: str, recommendation_id: str, outcome: str, now: datetime) -> dict | None:
    """Records what happened after a suggestion, only for the RM whose request produced it."""
    found = conn.execute("""SELECT r.customer_id, r.product_id FROM crm.recommendation r JOIN crm.query_run q USING (run_id)
                            WHERE r.recommendation_id = %s AND q.rm_id = %s""", [recommendation_id, rm_id]).fetchone()
    if found:
        conn.execute("INSERT INTO crm.outcome VALUES (%s,%s,%s,%s,%s)", [new_id("o"), recommendation_id, rm_id, outcome, now])
    return found


def audit(conn, when: datetime, rm_id: str | None, event: str, details: dict) -> None:
    conn.execute("INSERT INTO crm.audit_event (occurred_at, rm_id, event, details) VALUES (%s,%s,%s,%s)",
                 [when, rm_id, event, Jsonb(details)])


def save_query(conn, rm_id: str, now: datetime, text: str, filters: dict, rule_version: str, model: str | None) -> str:
    run_id = new_id("q")
    conn.execute("INSERT INTO crm.query_run VALUES (%s,%s,%s,%s,%s,%s,%s)",
                 [run_id, rm_id, now, text, Jsonb(filters), rule_version, model])
    return run_id


def save_recommendation(conn, run_id: str, customer_id: str, result, position: int | None, notes: list[str],
                        left_out_reason: str | None = None, score=None) -> str:
    rec_id = new_id("rec")
    conn.execute("""INSERT INTO crm.recommendation (recommendation_id, run_id, customer_id, product_id, disposition,
                    reason_code, band, position, left_out_reason, rm_notes, explanation) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                 [rec_id, run_id, customer_id, result.product, result.disposition, result.reason, result.band,
                  position, left_out_reason, notes,
                  Jsonb({"checks": [{"rule": c.name, "passed": c.passed, "detail": c.detail} for c in result.checks],
                         "points": score.total if score else None, "breakdown": score.parts if score else []})])
    for fact in result.evidence:
        conn.execute("INSERT INTO crm.recommendation_fact VALUES (%s,%s) ON CONFLICT DO NOTHING", [rec_id, fact.id])
    return rec_id


def save_draft(conn, rec_id: str, language: str, based_on: list[str], body: str, problems: list[dict], model: str | None,
               now: datetime) -> str:
    draft_id = new_id("d")
    conn.execute("""INSERT INTO crm.message_draft (draft_id, recommendation_id, language, based_on, body, check_results, status,
                    model_version, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                 [draft_id, rec_id, language, Jsonb(based_on), body, Jsonb(problems), "blocked" if problems else "draft", model, now])
    return draft_id


def draft(conn, rm_id: str, draft_id: str) -> dict | None:
    """A draft is only visible to the RM whose request produced it."""
    return conn.execute("""SELECT d.*, r.customer_id, r.product_id FROM crm.message_draft d
        JOIN crm.recommendation r USING (recommendation_id) JOIN crm.query_run q USING (run_id)
        WHERE d.draft_id = %s AND q.rm_id = %s""", [draft_id, rm_id]).fetchone()


def save_agent_run(conn, **run) -> None:
    for key in ("steps", "trace", "results", "memory"):
        if key in run:
            run[key] = Jsonb(run[key])
    columns = ", ".join(run)
    marks = ", ".join(f"%({k})s" for k in run)
    conn.execute(f"INSERT INTO crm.agent_run ({columns}) VALUES ({marks})", run)


def banking_since(conn, customer_id: str):
    return conn.execute("""SELECT min(a.opened_on) AS since FROM bank.account a JOIN bank.account_holder h USING (account_id)
                           WHERE h.party_id = %s""", [customer_id]).fetchone()["since"]


def recent_chats(conn, customer_id: str, rm_id: str, now: datetime) -> list[dict]:
    return conn.execute("""SELECT occurred_at, channel, body FROM crm.interaction
                           WHERE customer_id = %s AND rm_id = %s AND occurred_at <= %s ORDER BY occurred_at DESC LIMIT 3""",
                        [customer_id, rm_id, now]).fetchall()


def conversations(conn, rm_id: str) -> list[dict]:
    return conn.execute("""
        SELECT session_id, (array_agg(question ORDER BY ctid))[1] AS title, count(*) AS turns
        FROM crm.agent_run WHERE rm_id = %s AND kind = 'question' GROUP BY session_id ORDER BY max(asked_at) DESC, min(ctid) DESC
        LIMIT 30""", [rm_id]).fetchall()


def turns(conn, rm_id: str, session_id: str) -> list[dict]:
    """The saved turns of one conversation, oldest first."""
    return conn.execute("""
        SELECT run_id, question, answer, memory, trace, results, mode, model_version AS model, duration_ms, rule_version,
               input_tokens, output_tokens, cost_usd::float AS cost_usd, jsonb_array_length(steps) AS tool_calls
        FROM crm.agent_run WHERE rm_id = %s AND session_id = %s AND kind = 'question' ORDER BY ctid""",
                        [rm_id, session_id]).fetchall()


def draft_states(conn, draft_ids: list[str]) -> dict[str, dict]:
    return {d["draft_id"]: d for d in conn.execute(
        "SELECT draft_id, status, coalesce(edited_body, body) AS message FROM crm.message_draft WHERE draft_id = ANY(%s)",
        [draft_ids])}


def edit_draft(conn, draft_id: str, text: str, problems: list[dict], status: str) -> None:
    conn.execute("UPDATE crm.message_draft SET edited_body = %s, check_results = %s, status = %s WHERE draft_id = %s",
                 [text, Jsonb(problems), status, draft_id])


def close_draft(conn, draft_id: str, status: str, recommendation_id: str, rm_id: str, action: str, now: datetime) -> None:
    conn.execute("UPDATE crm.message_draft SET status = %s WHERE draft_id = %s", [status, draft_id])
    conn.execute("INSERT INTO crm.rm_action VALUES (%s,%s,%s,%s,NULL,%s)", [new_id("a"), recommendation_id, rm_id, action, now])


def drafts_for(conn, customer_id: str, rm_id: str) -> list[dict]:
    return conn.execute("""SELECT d.draft_id, d.status, d.created_at, coalesce(d.edited_body, d.body) AS message
        FROM crm.message_draft d JOIN crm.recommendation r USING (recommendation_id) JOIN crm.query_run q USING (run_id)
        WHERE r.customer_id = %s AND q.rm_id = %s ORDER BY d.created_at DESC, d.ctid DESC LIMIT 5""",
                        [customer_id, rm_id]).fetchall()


def save_call(conn, interaction_id: str, customer_id: str, rm_id: str, occurred_at, language: str, transcript: str) -> None:
    conn.execute("INSERT INTO crm.interaction VALUES (%s,%s,%s,'call','inbound',%s,%s,%s)",
                 [interaction_id, customer_id, rm_id, occurred_at, language, transcript])


def call(conn, interaction_id: str, rm_id: str) -> dict | None:
    return conn.execute("SELECT * FROM crm.interaction WHERE interaction_id = %s AND rm_id = %s",
                        [interaction_id, rm_id]).fetchone()


def propose_fact(conn, fact: dict, customer_id: str, interaction_id: str, said_at, model: str) -> None:
    """What was heard in a call. It counts for nothing until the RM confirms it."""
    conn.execute("""INSERT INTO crm.fact (fact_id, customer_id, interaction_id, kind, product_id, stated_at, quote,
                      purpose, use_of_funds, amount, term_months, needed_on, lump_sum, defer_until, status, model_version)
                    VALUES (%(fact_id)s, %(customer)s, %(interaction)s, %(kind)s, %(product)s, %(at)s, %(quote)s,
                      %(purpose)s, %(use_of_funds)s, %(amount)s, %(term_months)s, %(needed_on)s, %(lump_sum)s,
                      %(defer_until)s, 'proposed', %(model)s)""",
                 {**fact, "customer": customer_id, "interaction": interaction_id, "at": said_at, "model": model})


def proposed_fact(conn, fact_id: str, interaction_id: str) -> dict | None:
    return conn.execute("SELECT * FROM crm.fact WHERE fact_id = %s AND interaction_id = %s AND status = 'proposed'",
                        [fact_id, interaction_id]).fetchone()


def correct_fact(conn, fact_id: str, heard: dict, changes: dict) -> None:
    """Keeps what was heard beside the correction. The caller must pass known column names only."""
    conn.execute("UPDATE crm.fact SET proposed_value = %s WHERE fact_id = %s", [Jsonb(heard), fact_id])
    for column, value in changes.items():
        conn.execute(f"UPDATE crm.fact SET {column} = %s WHERE fact_id = %s", [value, fact_id])


def decide_fact(conn, fact_id: str, accepted: bool, rm_id: str, now: datetime) -> None:
    conn.execute("UPDATE crm.fact SET status = %s, decided_by = %s, decided_at = %s WHERE fact_id = %s",
                 ["confirmed" if accepted else "rejected", rm_id, now, fact_id])


def add_promise(conn, customer_id: str, rm_id: str, product: str | None, what: str, due_on, interaction_id: str,
                now: datetime) -> str:
    task_id = new_id("t")
    conn.execute("""INSERT INTO crm.task (task_id, customer_id, rm_id, product_id, kind, description, due_on, status,
                      interaction_id, confirmed_at) VALUES (%s,%s,%s,%s,'promise',%s,%s,'open',%s,%s)""",
                 [task_id, customer_id, rm_id, product, what, due_on, interaction_id, now])
    return task_id

