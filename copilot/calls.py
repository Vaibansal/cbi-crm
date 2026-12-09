"""A conversation becomes the next action, with the RM in the middle.

1. `read_call` stores the call and what the AI heard, as *proposed* statements that count for nothing.
2. `confirm_call` is the human step: the RM accepts, corrects or rejects each one.
Only then do the rules see them, and the ranked list can change."""
from __future__ import annotations

import time
from datetime import date, datetime, timedelta

from . import config, repo
from .agent import keyword_extract
from .domain.catalogue import PRODUCTS
from .tools import context, run_tool
from .tools.registry import Context, ToolError

EDITABLE = {"purpose": str, "use_of_funds": str, "amount": float, "term_months": int, "needed_on": date, "lump_sum": bool}


def _day(value: str | None) -> date | None:
    try:
        return date.fromisoformat(value) if value else None
    except ValueError:
        return None


def read_call(ctx: Context, customer_id: str, transcript: str, occurred_at: datetime | None = None, brain=None) -> dict:
    customer = ctx.customer(customer_id)
    if not transcript.strip() or len(transcript) > 20000:
        raise ToolError("bad_input", "Paste a call transcript of up to 20,000 characters.")
    occurred_at = occurred_at or ctx.now - timedelta(minutes=15)
    notices, model = [], None
    extraction, started = None, time.perf_counter()
    if brain:
        try:
            extraction, model = brain.extract_call(transcript, f"{occurred_at:%A %Y-%m-%d}"), brain.model
        except Exception as error:
            notices.append(f"The AI model is unavailable ({type(error).__name__}). Read with patterns instead.")
    extraction = extraction or keyword_extract.extract(transcript, occurred_at.date())

    interaction_id = repo.new_id("i")
    repo.save_call(ctx.conn, interaction_id, customer.id, ctx.rm["rm_id"], occurred_at, customer.language, transcript)
    facts = []
    for item in extraction.facts:
        if item.quote.strip() not in transcript:   # a quote the customer never said is not evidence
            notices.append(f"Dropped a statement whose quote is not in the call: “{item.quote}”")
            continue
        if item.kind == "deferral" and not _day(item.defer_until):
            notices.append("Dropped a deferral with no date.")
            continue
        fact_id = repo.new_id("f")
        row = {"fact_id": fact_id, "kind": item.kind, "product": item.product, "quote": item.quote.strip(),
               "purpose": item.purpose, "use_of_funds": item.use_of_funds, "amount": item.amount,
               "term_months": item.term_months, "needed_on": _day(item.needed_on), "lump_sum": item.lump_sum,
               "defer_until": _day(item.defer_until)}
        repo.propose_fact(ctx.conn, row, customer.id, interaction_id, occurred_at, model or "patterns")
        facts.append({**row, "needed_on": row["needed_on"] and row["needed_on"].isoformat(),
                      "defer_until": row["defer_until"] and row["defer_until"].isoformat()})
    promises = [{"product": p.product, "what": p.what, "due_on": p.due_on} for p in extraction.promises if _day(p.due_on)]
    spent = brain.usage if brain else {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    repo.save_agent_run(
        ctx.conn, run_id=repo.new_id("run"), session_id=interaction_id, rm_id=ctx.rm["rm_id"], asked_at=ctx.now,
        question=f"Read a call with {customer.name}", steps=[], kind="call", model_version=model,
        mode="claude" if model else "fallback" if brain else "keyword", rule_version=ctx.rule_version,
        answer=f"{len(facts)} statements and {len(promises)} promises proposed, waiting for the RM",
        input_tokens=spent["input_tokens"], output_tokens=spent["output_tokens"], cost_usd=round(spent["cost_usd"], 5),
        duration_ms=round((time.perf_counter() - started) * 1000),
        trace=[{"type": "call", "interaction_id": interaction_id, "model_calls": getattr(brain, "trace", []),
                "read_by": model or "patterns", "heard": len(extraction.facts), "kept": len(facts), "notices": notices}])
    return {"interaction_id": interaction_id, "customer_id": customer.id, "name": customer.name, "facts": facts,
            "promises": promises, "read_by": model or "patterns (AI off)", "notices": notices}


def _top(ctx: Context) -> list[dict]:
    """The month's top five high-value personal-loan leads, shown on the call screen to see what a confirmation changed."""
    return run_tool(ctx, "find_leads", {"product": "PL", "high_value_only": True, "whatsapp_reachable_only": True,
                                        "limit": 5})["data"]["leads"]


def confirm_call(ctx: Context, interaction_id: str, decisions: list[dict], promises: list[dict]) -> dict:
    """decisions: [{fact_id, accept, changes?}]. Returns how the personal-loan top five moved."""
    call = repo.call(ctx.conn, interaction_id, ctx.rm["rm_id"])
    if not call:
        raise ToolError("not_found", "No such call.")
    customer = ctx.customer(call["customer_id"])
    before = _top(ctx)
    corrected = 0
    for decision in decisions:
        fact = repo.proposed_fact(ctx.conn, decision.get("fact_id"), interaction_id)
        if not fact:
            raise ToolError("bad_input", "That statement is not waiting for a decision.")
        changes = {}
        for key, value in (decision.get("changes") or {}).items():
            if key not in EDITABLE:
                raise ToolError("bad_input", f"{key} cannot be changed.")
            try:
                new = None if value in (None, "") else date.fromisoformat(value) if EDITABLE[key] is date else EDITABLE[key](value)
            except (ValueError, TypeError):
                raise ToolError("bad_input", f"{key} is not valid.")
            if new != fact[key]:
                changes[key] = new
        if changes:
            corrected += 1
            heard = {k: str(fact[k]) if fact[k] is not None else None for k in changes}
            repo.correct_fact(ctx.conn, fact["fact_id"], heard, changes)   # the keys were checked against EDITABLE
            repo.audit(ctx.conn, ctx.now, ctx.rm["rm_id"], "fact_corrected", {"fact_id": fact["fact_id"], "was": heard})
        repo.decide_fact(ctx.conn, fact["fact_id"], bool(decision.get("accept")), ctx.rm["rm_id"], ctx.now)
    tasks = []
    for promise in promises:
        due, what = _day(promise.get("due_on")), str(promise.get("what", "")).strip()
        if not due or not what or promise.get("product") not in (None, *PRODUCTS):
            raise ToolError("bad_input", "A promise needs a description and a date.")
        task_id = repo.add_promise(ctx.conn, customer.id, ctx.rm["rm_id"], promise.get("product"), what[:300], due,
                                   interaction_id, ctx.now)
        tasks.append({"task_id": task_id, "what": what, "due_on": due.isoformat(), "product": promise.get("product")})

    after = _top(ctx)
    old = {lead["customer_id"]: lead for lead in before}
    new = {lead["customer_id"]: lead for lead in after}
    advice = run_tool(ctx, "recommend_products", {"customer_id": customer.id})["data"]
    return {"customer_id": customer.id, "name": customer.name, "tasks": tasks, "corrected": corrected,
            "rank_before": old.get(customer.id, {}).get("rank"), "rank_after": new.get(customer.id, {}).get("rank"),
            "displaced": [{"customer_id": i, "name": x["name"]} for i, x in old.items() if i not in new],
            "top_five": [{"rank": x["rank"], "customer_id": x["customer_id"], "name": x["name"], "why": x["why"],
                          "band": x["band"], "points": x["points"], "new": x["customer_id"] not in old} for x in after],
            "advice": advice}
