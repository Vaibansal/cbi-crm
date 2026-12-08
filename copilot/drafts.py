"""What the RM does with a drafted message: edit it, approve it (nothing is sent) or discard it."""
from __future__ import annotations

import time

from . import repo
from .domain import rules as suitability
from .tools.messages import model_review
from .tools.registry import Context, ToolError


def decide(ctx: Context, draft_id: str, action: str, body: str | None, brain) -> dict:
    rm = ctx.rm["rm_id"]
    draft = repo.draft(ctx.conn, rm, draft_id)
    if not draft:
        raise ToolError("not_found", "No such draft.")
    if draft["status"] == "simulated_sent":
        raise ToolError("bad_input", "This message has already been approved.")
    customer = ctx.customer(draft["customer_id"])
    result = suitability.assess(customer, draft["product_id"], ctx.rules, ctx.now, ctx.period_end)
    if action == "edit":
        return _edit(ctx, draft_id, customer, result, (body or "").strip(), brain)
    if action == "simulate_send":
        if draft["status"] == "blocked":
            raise ToolError("bad_input", "Fix the problems before approving.")
        if result.disposition != "recommendable":
            raise ToolError("bad_input", "The records have changed and this customer should no longer get this message.")
        status, taken = "simulated_sent", "simulated_send"
    elif action == "discard":
        status, taken = "discarded", "dismissed"
    else:
        raise ToolError("bad_input", "Unknown action.")
    repo.close_draft(ctx.conn, draft_id, status, draft["recommendation_id"], rm, taken, ctx.now)
    return {"status": status, "message": draft["edited_body"] or draft["body"], "problems": []}


def _edit(ctx: Context, draft_id: str, customer, result, text: str, brain) -> dict:
    """The RM's wording goes through the same checks as the assistant's, and the check is logged."""
    started, rm = time.perf_counter(), ctx.rm["rm_id"]
    problems, checked_by = model_review(ctx, customer, result, text)
    status = "blocked" if problems else "draft"
    repo.edit_draft(ctx.conn, draft_id, text, problems, status)
    if problems:
        repo.audit(ctx.conn, ctx.now, rm, "draft_blocked", {"draft_id": draft_id, "rules": [p["rule"] for p in problems]})
    spent = brain.usage if brain else {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
    used = bool(brain and brain.trace)
    repo.save_agent_run(
        ctx.conn, run_id=repo.new_id("run"), session_id=draft_id, rm_id=rm, asked_at=ctx.now,
        question=f"Edited message to {customer.name}",
        answer="Passed the checks" if not problems else f"Blocked: {problems[0]['detail']}", steps=[],
        model_version=brain.check_model if used else None, input_tokens=spent["input_tokens"],
        output_tokens=spent["output_tokens"], cost_usd=round(spent["cost_usd"], 5),
        duration_ms=round((time.perf_counter() - started) * 1000), kind="edit",
        mode="claude" if used else "keyword", rule_version=ctx.rule_version,
        trace=[{"type": "edit", "checked_by": checked_by, "text": text, "problems": problems,
                "model_calls": brain.trace if brain else []}])
    return {"status": status, "message": text, "problems": problems, "checked_by": checked_by}
