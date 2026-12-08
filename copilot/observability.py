"""Read-only views over what the system did and why, for the people who run it.

Nothing here is collected separately: it reads the same records the product writes while working."""
from __future__ import annotations

import json

from . import config
from .tools.registry import jsonable


def summary(conn) -> dict:
    one = lambda statement: conn.execute(statement).fetchone()
    count = lambda statement: {r["key"]: r["n"] for r in conn.execute(statement).fetchall()}
    runs = one("""SELECT count(*) FILTER (WHERE kind = 'question') AS questions, count(*) FILTER (WHERE kind = 'call') AS calls_read,
                    count(*) FILTER (WHERE kind = 'edit') AS edits_checked,
                    count(*) FILTER (WHERE mode = 'fallback') AS fallbacks,
                    coalesce(sum(cost_usd), 0)::float AS cost_usd, coalesce(sum(input_tokens + output_tokens), 0)::int AS tokens,
                    coalesce(percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms), 0)::int AS median_ms,
                    coalesce(percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms), 0)::int AS p95_ms
                  FROM crm.agent_run""")
    work = one("""SELECT count(*) FILTER (WHERE e->>'type' = 'step') AS tool_calls,
                    count(*) FILTER (WHERE e->>'type' = 'step' AND e->>'ok' = 'false') AS tool_failures,
                    coalesce(sum(jsonb_array_length(coalesce(e->'model_calls', '[]'))), 0)::int AS model_calls
                  FROM crm.agent_run r, jsonb_array_elements(r.trace) e""")
    return {**runs, **work,
            "drafts": count("SELECT status AS key, count(*) AS n FROM crm.message_draft GROUP BY status"),
            "drafts_edited": one("SELECT count(*) AS n FROM crm.message_draft WHERE edited_body IS NOT NULL")["n"],
            "statements": count("""SELECT status AS key, count(*) AS n FROM crm.fact
                                   WHERE interaction_id IN (SELECT session_id FROM crm.agent_run WHERE kind = 'call') GROUP BY status"""),
            "events": count("SELECT event AS key, count(*) AS n FROM crm.audit_event GROUP BY event")}


def runs(conn, limit: int = 40) -> list[dict]:
    return jsonable(conn.execute("""SELECT r.run_id, r.kind, r.mode, r.question, r.asked_at, r.duration_ms, r.cost_usd::float AS cost_usd,
            m.name AS rm_name, jsonb_array_length(r.steps) AS tool_calls,
            EXISTS (SELECT 1 FROM jsonb_array_elements(r.trace) e WHERE e->>'ok' = 'false') AS had_refusal
        FROM crm.agent_run r JOIN bank.rm m USING (rm_id) ORDER BY r.ctid DESC LIMIT %s""", [limit]).fetchall())


def run(conn, run_id: str) -> dict | None:
    """One run, with the reasons behind every customer it showed and what happened to each draft afterwards."""
    found = conn.execute("""SELECT r.*, r.cost_usd::float AS cost_usd, m.name AS rm_name
                            FROM crm.agent_run r JOIN bank.rm m USING (rm_id) WHERE run_id = %s""", [run_id]).fetchone()
    if not found:
        return None
    queries = [e["evidence"]["query_id"] for e in found["trace"] if e.get("evidence", {}).get("query_id")]
    shown = conn.execute("""
        SELECT r.recommendation_id, r.customer_id, p.name, r.product_id, r.disposition, r.reason_code, r.band, r.position,
               r.explanation,
               (SELECT coalesce(json_agg(json_build_object('quote', f.quote, 'channel', i.channel, 'said_at', f.stated_at,
                                                           'status', f.status) ORDER BY f.stated_at DESC), '[]')
                  FROM crm.recommendation_fact rf JOIN crm.fact f USING (fact_id) JOIN crm.interaction i USING (interaction_id)
                 WHERE rf.recommendation_id = r.recommendation_id) AS evidence,
               d.status AS draft_status, d.route, d.model_version AS written_by, coalesce(d.edited_body, d.body) AS message,
               d.edited_body IS NOT NULL AS edited, d.check_results
        FROM crm.recommendation r JOIN bank.party p ON p.party_id = r.customer_id
        LEFT JOIN crm.message_draft d USING (recommendation_id)
        WHERE r.run_id = ANY(%s) ORDER BY r.position NULLS LAST, p.name""", [queries]).fetchall()
    # A ranking and its drafts are separate queries: show one entry per customer.
    people: dict[str, dict] = {}
    for row in shown:
        entry = people.setdefault(row["customer_id"], row)
        if row["draft_status"]:
            entry.update({k: row[k] for k in ("draft_status", "route", "written_by", "message", "edited", "check_results")})
    return jsonable({**found, "customers": list(people.values())})


def evaluation() -> list[dict]:
    """The latest evaluation report for each mode, as written by `python -m evals`."""
    folder = config.ROOT / "evals" / "results"
    return [json.loads(path.read_text(encoding="utf8")) for path in sorted(folder.glob("*.json"))]

