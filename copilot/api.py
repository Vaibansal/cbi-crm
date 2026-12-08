"""HTTP API and the web screens.

The demo has no sign-in: the RM is chosen on screen and sent in a header. In a bank the header
would be replaced by the identity from single sign-on; everything behind it already scopes by RM."""
from __future__ import annotations

import json
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from datetime import date

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from . import calls, config, db, login, observability, portfolio, repo
from .agent.graph import ask
from .domain import messaging, rules as suitability
from .tools import context, run_tool
from .tools.messages import model_review
from .tools.registry import ToolError, jsonable

# The dashboard reads the whole book, so its answer is kept until something is changed.
DASHBOARD: dict[str, dict] = {}
CHANGES = [0]


@asynccontextmanager
async def lifespan(_):
    """Works out both demo dashboards while the server starts, so the first visitor does not wait."""
    def warm():
        for rm in ("RM01", "RM02"):
            try:
                get_portfolio(rm)
            except Exception:   # the app must start even if this fails; the page will report the error
                pass
    threading.Thread(target=warm, daemon=True).start()
    yield


app = FastAPI(title="CRM", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
app.add_middleware(GZipMiddleware, minimum_size=2000)
STATUS = {"not_found": 404, "access_denied": 403, "unknown_rm": 403}


@app.middleware("http")
async def check_for_new_files(request, call_next):
    """The screens are plain files: have the browser ask each time, so an update is never half old."""
    response = await call_next(request)
    if request.method == "POST" and request.url.path not in ("/api/ask", "/login"):   # neither changes a record
        CHANGES[0] += 1
        DASHBOARD.clear()
    response.headers.setdefault("Cache-Control", "no-cache")
    return response


def rm_id(x_rm_id: str = Header(default="RM01")) -> str:
    return x_rm_id


@contextmanager
def session(rm: str, use_ai: bool = False):
    """A database connection and the RM's context. Refusals are still committed, so they stay on the audit trail."""
    with db.connect() as conn:
        try:
            brain = None
            if use_ai and config.ai_enabled():
                from .agent.claude import ClaudeBrain
                brain = ClaudeBrain()
            yield context(conn, rm, writer=brain, model=brain.model if brain else None), brain
        except ToolError as error:
            conn.commit()
            raise HTTPException(STATUS.get(error.code, 400), error.message)


def unwrap(result: dict) -> dict:
    if not result["ok"]:
        raise ToolError(result["error"], result["message"])
    return result["data"]


@app.get("/api/session")
def get_session():
    with db.connect() as conn:
        version, _ = repo.rule_set(conn)
        # Only the two demo RMs have conversations and transactions to show.
        people = [r for r in repo.rms(conn) if r["rm_id"] in ("RM01", "RM02")]
        return {"bank": config.BANK, "rms": people, "now": config.now().isoformat(), "rule_version": version,
                "ai_available": config.ai_enabled(), "model": config.MODEL if config.ai_enabled() else None}


class Question(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    question: str = Field(min_length=1, max_length=2000)
    use_ai: bool = True


@app.post("/api/ask")
def post_ask(body: Question, rm: str = Depends(rm_id)):
    with session(rm):
        pass   # rejects an unknown RM before the stream starts

    def stream():
        try:
            for event in ask(rm, body.session_id, body.question, body.use_ai):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as error:   # the browser must hear that the run failed
            yield f"data: {json.dumps({'type': 'error', 'text': f'The request failed ({type(error).__name__}).'})}\n\n"
            raise

    return StreamingResponse(stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.get("/api/conversations")
def get_conversations(rm: str = Depends(rm_id)):
    with session(rm) as (ctx, _):
        rows = ctx.conn.execute("""
            SELECT session_id, (array_agg(question ORDER BY ctid))[1] AS title, count(*) AS turns, max(ctid::text) AS latest
            FROM crm.agent_run WHERE rm_id = %s AND kind = 'question' GROUP BY session_id ORDER BY max(asked_at) DESC, min(ctid) DESC
            LIMIT 30""", [rm]).fetchall()
        return [{k: r[k] for k in ("session_id", "title", "turns")} for r in rows]


@app.get("/api/conversations/{session_id}")
def get_conversation(session_id: str, rm: str = Depends(rm_id)):
    with session(rm) as (ctx, _):
        rows = ctx.conn.execute("""
            SELECT run_id, question, answer, trace, results, mode, model_version AS model, duration_ms, rule_version,
                   input_tokens, output_tokens, cost_usd::float AS cost_usd, jsonb_array_length(steps) AS tool_calls
            FROM crm.agent_run WHERE rm_id = %s AND session_id = %s AND kind = 'question' ORDER BY ctid""",
                                [rm, session_id]).fetchall()
        if not rows:
            raise ToolError("not_found", "No such conversation.")
        # A draft may have been edited or approved since it was written: show where it stands now.
        ids = [d["draft_id"] for r in rows for x in r["results"] if x["tool"] == "draft_messages"
               for d in x["data"]["drafts"] if d.get("draft_id")]
        now = {d["draft_id"]: d for d in ctx.conn.execute(
            "SELECT draft_id, status, coalesce(edited_body, body) AS message FROM crm.message_draft WHERE draft_id = ANY(%s)", [ids])}
        for row in rows:
            for result in row["results"]:
                if result["tool"] == "draft_messages":
                    for draft in result["data"]["drafts"]:
                        draft.update(now.get(draft.get("draft_id"), {}))
        return jsonable(rows)


@app.get("/api/portfolio")
def get_portfolio(rm: str = Depends(rm_id)):
    if rm in DASHBOARD:
        return DASHBOARD[rm]
    seen = CHANGES[0]
    with session(rm) as (ctx, _):
        ctx.loaded = ctx.book()   # read once, used by all four parts
        found = jsonable({**portfolio.overview(ctx),
                          "tasks": unwrap(run_tool(ctx, "get_todays_tasks", {}))["tasks"],
                          "explore": unwrap(run_tool(ctx, "find_worth_exploring", {"limit": 5}))["customers"],
                          "plan": unwrap(run_tool(ctx, "plan_my_day", {"limit": 8}))})
    if seen == CHANGES[0]:
        DASHBOARD[rm] = found
    return found


@app.get("/api/customers")
def get_customers(name: str = "", rm: str = Depends(rm_id)):
    with session(rm) as (ctx, _):
        return unwrap(run_tool(ctx, "find_customer", {"name": name}))


@app.get("/api/customers/{customer_id}")
def get_customer(customer_id: str, rm: str = Depends(rm_id)):
    with session(rm) as (ctx, _):
        args = {"customer_id": customer_id}
        return jsonable({"profile": unwrap(run_tool(ctx, "get_customer_profile", args)),
                         "advice": unwrap(run_tool(ctx, "recommend_products", args)),
                         "activity": unwrap(run_tool(ctx, "get_transaction_insights", args)),
                         "links": unwrap(run_tool(ctx, "get_relationships", args))["links"],
                         **portfolio.customer_360(ctx, customer_id)})


class DraftRequest(BaseModel):
    product: str
    use_ai: bool = True


@app.post("/api/customers/{customer_id}/draft")
def post_customer_draft(customer_id: str, body: DraftRequest, rm: str = Depends(rm_id)):
    with session(rm, body.use_ai) as (ctx, _):
        ctx.customer(customer_id)
        ctx.question = "Message written from the customer page"
        return unwrap(run_tool(ctx, "draft_messages", {"customer_ids": [customer_id], "product": body.product}))["drafts"][0]


class NextStep(BaseModel):
    kind: str                         # task, consent, salary_proof
    task: str | None = Field(default=None, max_length=200)
    due_on: date | None = None
    how: str = Field(default="on a call", max_length=40)


@app.post("/api/customers/{customer_id}/action")
def post_next_step(customer_id: str, step: NextStep, rm: str = Depends(rm_id)):
    """A next best action the RM takes: a reminder, or recording what the customer has now done."""
    with session(rm) as (ctx, _):
        customer = ctx.customer(customer_id)
        if step.kind == "task" and step.task and step.due_on:
            repo.add_follow_up(ctx.conn, rm, customer.id, step.task, step.due_on, ctx.now)
            done = f"Added to your tasks for {step.due_on.day} {step.due_on:%B}"
        elif step.kind == "consent":
            if step.how not in ("on a call", "at the branch", "in writing"):
                raise ToolError("bad_input", "Say how the consent was given.")
            repo.record_whatsapp_consent(ctx.conn, customer.id, step.how, ctx.rm["name"], ctx.now)
            done = f"WhatsApp consent recorded ({step.how})"
        elif step.kind == "salary_proof":
            repo.record_salary_proof(ctx.conn, customer.id, ctx.now)
            done = "Salary slips recorded as received today"
        else:
            raise ToolError("bad_input", "Unknown step.")
        repo.audit(ctx.conn, ctx.now, rm, f"next_step_{step.kind}", {"customer_id": customer.id, "task": step.task, "how": step.how})
        return {"done": done, "changes_eligibility": step.kind != "task"}


class Outcome(BaseModel):
    outcome: str


@app.post("/api/recommendations/{recommendation_id}/outcome")
def post_outcome(recommendation_id: str, body: Outcome, rm: str = Depends(rm_id)):
    """What happened after a suggestion. "Not interested" keeps that product off the list for a while."""
    said = {"spoke": "spoken to", "interested": "interested", "not_interested": "not interested", "bought": "bought"}
    if body.outcome not in said:
        raise HTTPException(400, "Unknown outcome.")
    with session(rm) as (ctx, _):
        found = repo.save_outcome(ctx.conn, rm, recommendation_id, body.outcome, ctx.now)
        if not found:
            raise ToolError("not_found", "No such suggestion.")
        repo.audit(ctx.conn, ctx.now, rm, "outcome", {**found, "outcome": body.outcome})
        return {"done": f"Recorded: {said[body.outcome]}"}


class DraftAction(BaseModel):
    action: str                       # edit, simulate_send, discard
    body: str | None = Field(default=None, max_length=1000)
    use_ai: bool = True


@app.post("/api/drafts/{draft_id}")
def post_draft(draft_id: str, change: DraftAction, rm: str = Depends(rm_id)):
    with session(rm, change.use_ai and change.action == "edit") as (ctx, brain):
        draft = repo.draft(ctx.conn, rm, draft_id)
        if not draft:
            raise ToolError("not_found", "No such draft.")
        if draft["status"] == "simulated_sent":
            raise ToolError("bad_input", "This message has already been approved.")
        customer = ctx.customer(draft["customer_id"])
        result = suitability.assess(customer, draft["product_id"], ctx.rules, ctx.now, ctx.period_end)
        text = draft["edited_body"] or draft["body"]

        if change.action == "edit":
            started = time.perf_counter()
            text = (change.body or "").strip()
            problems, checked_by = model_review(ctx, customer, result, text)
            status = "blocked" if problems else "draft"
            ctx.conn.execute("UPDATE crm.message_draft SET edited_body = %s, check_results = %s, status = %s WHERE draft_id = %s",
                             [text, Jsonb(problems), status, draft_id])
            if problems:
                repo.audit(ctx.conn, ctx.now, rm, "draft_blocked", {"draft_id": draft_id, "rules": [p["rule"] for p in problems]})
            spent = brain.usage if brain else {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
            repo.save_agent_run(
                ctx.conn, run_id=repo.new_id("run"), session_id=draft_id, rm_id=rm, asked_at=ctx.now,
                question=f"Edited message to {customer.name}",
                answer="Passed the checks" if not problems else f"Blocked: {problems[0]['detail']}", steps=[],
                model_version=brain.check_model if brain and brain.trace else None, input_tokens=spent["input_tokens"],
                output_tokens=spent["output_tokens"], cost_usd=round(spent["cost_usd"], 5),
                duration_ms=round((time.perf_counter() - started) * 1000), kind="edit",
                mode="claude" if brain and brain.trace else "keyword", rule_version=ctx.rule_version,
                trace=[{"type": "edit", "checked_by": checked_by, "text": text, "problems": problems,
                        "model_calls": brain.trace if brain else []}])
            return {"status": status, "message": text, "problems": problems, "checked_by": checked_by}

        if change.action == "simulate_send":
            if draft["status"] == "blocked":
                raise ToolError("bad_input", "Fix the problems before approving.")
            if result.disposition != "recommendable":
                raise ToolError("bad_input", "The records have changed and this customer should no longer get this message.")
            status, action = "simulated_sent", "simulated_send"
        elif change.action == "discard":
            status, action = "discarded", "dismissed"
        else:
            raise ToolError("bad_input", "Unknown action.")
        ctx.conn.execute("UPDATE crm.message_draft SET status = %s WHERE draft_id = %s", [status, draft_id])
        ctx.conn.execute("INSERT INTO crm.rm_action VALUES (%s,%s,%s,%s,NULL,%s)",
                         [repo.new_id("a"), draft["recommendation_id"], rm, action, ctx.now])
        return {"status": status, "message": text, "problems": []}


class CallIn(BaseModel):
    customer_id: str
    transcript: str = Field(max_length=20000)
    use_ai: bool = True


@app.post("/api/calls")
def post_call(call: CallIn, rm: str = Depends(rm_id)):
    with session(rm, call.use_ai) as (ctx, brain):
        return calls.read_call(ctx, call.customer_id, call.transcript, brain=brain)


class Decision(BaseModel):
    fact_id: str
    accept: bool
    changes: dict | None = None


class PromiseIn(BaseModel):
    product: str | None = None
    what: str
    due_on: date


class Confirmation(BaseModel):
    decisions: list[Decision]
    promises: list[PromiseIn] = []


@app.post("/api/calls/{interaction_id}/confirm")
def post_confirm(interaction_id: str, body: Confirmation, rm: str = Depends(rm_id)):
    with session(rm) as (ctx, _):
        return calls.confirm_call(ctx, interaction_id, [d.model_dump() for d in body.decisions],
                                  [{**p.model_dump(), "due_on": p.due_on.isoformat()} for p in body.promises])


# The activity screen is for the team that runs the system, not for RMs: it crosses portfolios.
# In a bank it would sit behind its own role. Here, like the rest of the demo, it has no sign-in.
@app.get("/api/ops/summary")
def get_ops_summary():
    with db.connect() as conn:
        return {"totals": observability.summary(conn), "runs": observability.runs(conn),
                "evaluation": observability.evaluation()}


@app.get("/api/ops/runs/{run_id}")
def get_ops_run(run_id: str):
    with db.connect() as conn:
        found = observability.run(conn, run_id)
    if not found:
        raise HTTPException(404, "No such run.")
    return found


@app.get("/api/sample-calls")
def get_sample_calls():
    """Transcripts to paste while demonstrating. They are inputs; the reading is done live."""
    cases = json.loads((config.DATA / "cases.json").read_text(encoding="utf8"))
    labels = {"X01": "Anita's call (English)", "X02": "A polite, vague call", "X03": "Changes their mind (Hinglish)",
              "X04": "Corrects a date (Hinglish)"}
    return [{"id": x["id"], "label": labels[x["id"]], "customer_id": x.get("customer"), "transcript": "\n".join(x["transcript"])}
            for x in cases["extraction"]]


login.install(app)
app.mount("/", StaticFiles(directory=config.ROOT / "web", html=True), name="web")
