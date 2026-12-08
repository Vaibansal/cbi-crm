"""Drafting and checking WhatsApp messages. Nothing is ever sent."""
from __future__ import annotations

import re

from .. import repo
from ..domain import messaging, rules as suitability
from .leads import LEFT_OUT_WORDS
from .registry import Context, ToolError, tool


def writing_brief(ctx: Context, c, result) -> dict:
    """The only facts the writer is given. No balances, income, score or family details."""
    basis = result.basis
    return {"customer_first_name": c.preferred_name, "rm_name": ctx.rm["name"], "bank": messaging.BANK,
            "language": "Hinglish in Latin script" if c.language == "hinglish" else "English",
            "what_they_said": basis.quote if basis else None,
            "topic": messaging.PURPOSE_WORDS.get(basis.purpose if basis else None),
            "needed_by": f"{basis.needed_on.day} {basis.needed_on:%B}" if basis and basis.needed_on else None,
            "promise": result.promise.what if result.promise else None}


def model_review(ctx: Context, c, result, text: str) -> tuple[list[dict], str]:
    """Fixed rules first, then the checking model. Used on any wording a person or the agent proposes.

    If a model is configured but cannot answer, the text does not pass: a check that did not run is not a pass."""
    problems = messaging.check_message(text, result, ctx.rm["name"])
    if problems or not ctx.writer:
        return problems, "fixed rules" if ctx.writer else "fixed rules only, no model"
    try:
        return ctx.writer.verify_message(text, writing_brief(ctx, c, result)), "fixed rules and model"
    except Exception as error:
        return [{"rule": "model_check_unavailable",
                 "detail": f"The model check could not run ({type(error).__name__}), so this cannot be approved yet. Try again."}], "fixed rules"


def write_free_form(ctx: Context, people: list, instructions: str | None) -> dict[str, tuple[str, str | None, list[str]]]:
    """people: [(customer, result)]. One request writes them all, code checks each, one request verifies them.
    Whatever fails is rewritten once, then replaced by the plain wording.

    Returns {customer id: (text, model or None, what was rejected on the way)}."""
    history: dict[str, list[str]] = {c.id: [] for c, _ in people}
    done: dict[str, tuple[str, str | None, list[str]]] = {}
    waiting, feedback = list(people), {}
    names = {c.id: c.preferred_name for c, _ in people}
    for attempt in (1, 2):
        if not (ctx.writer and waiting):
            break
        briefs = {c.id: writing_brief(ctx, c, result) for c, result in waiting}
        try:
            texts = ctx.writer.write_messages(
                [{"id": i, "facts": b, **({"fix": feedback[i]} if i in feedback else {})} for i, b in briefs.items()], instructions)
            problems = {}
            for c, result in waiting:
                text = texts.get(c.id, "")
                found = messaging.check_message(text, result, ctx.rm["name"])
                # Written together, so make sure no other customer's name has crossed over.
                other = next((n for i, n in names.items() if i != c.id and n != c.preferred_name
                              and re.search(rf"\b{re.escape(n)}\b", text)), None)
                if other:
                    found.append({"rule": "other_customer", "detail": f"The message names another customer: “{other}”"})
                problems[c.id] = found
            if clean := [{"id": i, "facts": briefs[i], "draft": texts[i]} for i, found in problems.items() if not found]:
                problems.update(ctx.writer.verify_messages(clean))
        except Exception as error:  # the model being unavailable must not stop the RM
            for c, _ in waiting:
                history[c.id].append(f"Model unavailable ({type(error).__name__}), used the built-in wording")
            break
        retry = []
        for c, result in waiting:
            if not problems[c.id]:
                done[c.id] = (texts[c.id], ctx.model, history[c.id])
            else:
                feedback[c.id] = [p["detail"] for p in problems[c.id]]
                history[c.id].append(f"Attempt {attempt} rejected: {feedback[c.id][0]}")
                retry.append((c, result))
        waiting = retry
    for c, result in people:
        done.setdefault(c.id, (messaging.plain_message(c, result, ctx.rm["name"]), None, history[c.id]))
    return done


@tool("draft_messages",
      "Prepare a WhatsApp draft for each customer, using only confirmed facts and the allowed route (approved template, "
      "or free text inside the 24-hour reply window). Every draft is checked. Call after find_leads.",
      {"customer_ids": {"type": "array", "items": {"type": "string"}},
       "product": {"type": "string", "enum": ["PL", "TD", "OD"]},
       "instructions": {"type": "string", "description": "Tone or length wishes from the RM. Applies to free text only."}},
      ["customer_ids", "product"])
def draft_messages(ctx: Context, customer_ids: list, product: str, instructions: str | None = None) -> dict:
    if not 1 <= len(customer_ids) <= 20:
        raise ToolError("bad_input", "Give between 1 and 20 customers.")
    drafts = []
    query_id = repo.save_query(ctx.conn, ctx.rm["rm_id"], ctx.now, ctx.question,
                               {"drafts_for": customer_ids, "product": product}, ctx.rule_version, ctx.model)
    planned = []
    for customer_id in customer_ids:
        c = ctx.customer(str(customer_id))
        result = suitability.assess(c, product, ctx.rules, ctx.now, ctx.period_end)
        route, blocked = (None, None)
        if result.disposition == "recommendable":
            route, blocked = messaging.route(c, result, ctx.rules, ctx.templates, ctx.now)
        else:
            blocked = result.reason
        planned.append((c, result, route, blocked))
    written = write_free_form(ctx, [(c, r) for c, r, route, blocked in planned
                                    if not blocked and route.kind == "free_form"], instructions)
    for c, result, route, blocked in planned:
        if blocked:
            drafts.append({"customer_id": c.id, "name": c.name, "status": "refused",
                           "reason": f"No message: {LEFT_OUT_WORDS.get(blocked, 'not suitable now').lower()}"})
            continue
        everything = {p: suitability.assess(c, p, ctx.rules, ctx.now, ctx.period_end) for p in suitability.RECOMMENDABLE}
        rec_id = repo.save_recommendation(ctx.conn, query_id, c.id, result, None,
                                          [n["code"] for n in suitability.rm_notes(c, everything, ctx.now)])
        slots, model, history, problems = None, None, [], []
        if route.kind == "template":
            template = next(t for t in ctx.templates if t["template_id"] == route.template_id and t["language"] == c.language)
            values = messaging.template_slots(c, result, ctx.rm["name"], ctx.now.date())
            slots = {k: values[k] for k in template["slots"]}
            body = messaging.render(template["body"], slots)   # approved wording; only slots vary, and they come from records
        else:
            body, model, history = written[c.id]
            problems = messaging.check_message(body, result, ctx.rm["name"])
        draft_id = repo.save_draft(ctx.conn, rec_id, route.kind, route.template_id, c.language, slots, body, problems,
                                   model, ctx.now)
        written_by = model or ("approved template" if route.kind == "template" else "built-in wording")
        drafts.append({"draft_id": draft_id, "customer_id": c.id, "name": c.name, "status": "blocked" if problems else "draft",
                       "route": route.why, "route_kind": route.kind,
                       "opt_out": route.kind == "template" and template["category"] == "marketing", "template_id": route.template_id, "language": c.language,
                       "message": body, "problems": problems, "written_by": written_by, "attempts": history})
    return {"query_id": query_id, "drafts": drafts, "simulation": "No message is sent. The RM approves each one."}


@tool("check_message", "Check wording the RM proposes against the message rules, before it is used.",
      {"customer_id": {"type": "string"}, "text": {"type": "string"}, "product": {"type": "string", "enum": ["PL", "TD", "OD"]}},
      ["customer_id", "text"])
def check_message(ctx: Context, customer_id: str, text: str, product: str = "PL") -> dict:
    c = ctx.customer(customer_id)
    result = suitability.assess(c, product, ctx.rules, ctx.now, ctx.period_end)
    problems, checked_by = model_review(ctx, c, result, text)
    if problems:
        repo.audit(ctx.conn, ctx.now, ctx.rm["rm_id"], "draft_blocked",
                   {"customer_id": c.id, "rules": [p["rule"] for p in problems]})
    return {"allowed": not problems, "problems": problems, "checked_by": checked_by}
