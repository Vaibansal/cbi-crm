"""The orchestration: a small LangGraph loop that plans, acts and answers.

    plan ──(tool calls)──▶ act ──▶ plan ──(answer)──▶ end

The conversation and its memory live in the graph's checkpointer, one thread per RM session.
The database connection, the RM's identity and the brain are passed in per run and never stored,
so nothing the model writes can change who is asking."""
from __future__ import annotations

import json
import operator
import time
from typing import Annotated, TypedDict

import psycopg
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from .. import config as settings, db, repo
from ..domain.catalogue import NOUN
from ..tools import context, run_tool
from ..tools.registry import TOOLS
from .brain import Turn, model_brain
from .keyword import KeywordBrain

MAX_STEPS = 8


class State(TypedDict):
    messages: Annotated[list, operator.add]     # the whole conversation, only ever appended to
    memory: dict                                # what a follow-up refers back to
    question: str
    results: list                               # tool calls made for the current question
    pending: list                               # tool calls waiting to run
    answer: str


def evidence(result: dict) -> dict:
    """What the trace keeps from a result so the decision can be reconstructed later."""
    if not result["ok"]:
        return {"error": result["error"]}
    data = result["data"]
    return {key: data[key] for key in ("query_id", "filters", "funnel", "left_out") if key in data}


def remember(memory: dict, name: str, args: dict, result: dict) -> dict:
    """The conversation's working context: what "them", "only business owners" or "make it ten" refer to."""
    if not result["ok"]:
        return memory
    data, memory = result["data"], dict(memory)
    if name == "find_leads":
        memory["lead_filters"] = args
        memory["lead_ids"] = [lead["customer_id"] for lead in data["leads"]]
        memory["lead_names"] = [lead["name"] for lead in data["leads"]]
    elif name == "draft_messages" and len(args["customer_ids"]) > 1:
        memory["wants_messages"] = True
    elif name in ("recommend_products", "get_customer_profile"):
        memory["customer"], memory["customer_name"] = data["customer_id"], data["name"]
    return memory


def carried(memory: dict) -> list[str]:
    """That context in words, for the screen."""
    items = []
    if filters := memory.get("lead_filters"):
        kinds = " or ".join(k.replace("_", " ") for k in filters.get("work_types") or [])
        words = [NOUN[filters.get("product", "PL")],
                 "high value" if filters.get("high_value_only") else "any value", kinds,
                 "WhatsApp only" if filters.get("whatsapp_reachable_only") else "", f"up to {filters.get('limit', 10)}"]
        items.append("Last search: " + ", ".join(w for w in words if w))
    if names := memory.get("lead_names"):
        items.append("Last list: " + ", ".join(n.split()[0] for n in names[:6]))
    if name := memory.get("customer_name"):
        items.append("Customer in focus: " + name)
    if memory.get("wants_messages"):
        items.append("Draft messages with each list")
    return items


def model_calls(brain, since: int) -> list[dict]:
    return getattr(brain, "trace", [])[since:]


def plan(state: State, config: RunnableConfig) -> dict:
    # LangGraph copies the config between nodes, so anything that changes sits in the shared `live` holder.
    options = config["configurable"]
    live, ctx, emit = options["live"], options["ctx"], get_stream_writer()
    brain = live["brain"]
    turn = Turn(question=state["question"], history=state["messages"], results=state["results"], memory=state["memory"],
                rm=ctx.rm, today=f"{ctx.now:%A %d %B %Y}", final=len(state["results"]) >= MAX_STEPS)
    started = time.perf_counter()
    mark, planner, failed = len(getattr(brain, "trace", [])), brain, []
    try:
        step = brain.next_step(turn)
    except Exception as error:   # model unreachable, bad key, rate limit: carry on with the keyword planner
        emit({"type": "notice", "text": "Working in basic mode for now: some phrasings may not be understood."})
        brain = live["brain"] = options["fallback"]
        live["used_fallback"] = True
        failed = model_calls(planner, mark)
        ctx.writer, ctx.model = None, None
        step = brain.next_step(turn)
    emit({"type": "thought", "ms": round((time.perf_counter() - started) * 1000), "by": brain.name,
          "tools": [c.name for c in step.calls], "model_calls": failed if brain is not planner else model_calls(brain, mark)})
    update: dict = {"messages": [{"role": "assistant", "content": step.content}],
                    "pending": [{"id": c.id, "name": c.name, "input": c.input} for c in step.calls]}
    if not step.calls:
        update["answer"] = step.text
    return update


def act(state: State, config: RunnableConfig) -> dict:
    ctx, emit = config["configurable"]["ctx"], get_stream_writer()
    results, replies, memory = list(state["results"]), [], state["memory"]
    for call in state["pending"]:
        writer = ctx.writer
        mark = len(getattr(writer, "trace", []))
        try:
            result = run_tool(ctx, call["name"], dict(call["input"]))
            ctx.conn.commit()
        except psycopg.Error as error:
            ctx.conn.rollback()
            result = {"ok": False, "error": "database", "message": f"The database call failed ({type(error).__name__}).", "ms": 0}
        results.append({"name": call["name"], "input": call["input"], "result": result})
        memory = remember(memory, call["name"], call["input"], result)
        known = TOOLS.get(call["name"])
        emit({"type": "step", "tool": call["name"], "title": known.title if known else call["name"], "input": call["input"],
              "ok": result["ok"], "summary": known.summary(result["data"]) if result["ok"] else result["message"], "ms": result["ms"],
              "model_calls": model_calls(writer, mark), "evidence": evidence(result),
              "stages": result["data"].get("stages", []) if result["ok"] else []})
        if result["ok"]:
            emit({"type": "result", "tool": call["name"], "data": result["data"]})
        body = result["data"] if result["ok"] else {"error": result["error"], "message": result["message"]}
        replies.append({"type": "tool_result", "tool_use_id": call["id"], "content": json.dumps(body, ensure_ascii=False),
                        **({} if result["ok"] else {"is_error": True})})
    return {"messages": [{"role": "user", "content": replies}], "results": results, "pending": [], "memory": memory}


def build():
    graph = StateGraph(State)
    graph.add_node("plan", plan)
    graph.add_node("act", act)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", lambda s: "act" if s["pending"] else END, ["act", END])
    graph.add_edge("act", "plan")
    return graph.compile(checkpointer=InMemorySaver())


GRAPH = build()


def earlier(conn, rm_id: str, session_id: str) -> tuple[list, dict]:
    """The saved turns of a conversation, so it can be picked up after a restart."""
    rows = repo.turns(conn, rm_id, session_id)
    messages = []
    for row in rows[-6:]:
        messages += [{"role": "user", "content": row["question"]},
                     {"role": "assistant", "content": [{"type": "text", "text": row["answer"] or "Done."}]}]
    return messages, rows[-1]["memory"] if rows else {}


def ask(rm_id: str, session_id: str, question: str, use_ai: bool | None = None):
    """Runs one question and yields events as they happen, ending with the answer and what it cost."""
    use_ai = settings.ai_enabled() if use_ai is None else use_ai and settings.ai_enabled()
    started = time.perf_counter()
    with db.connect() as conn:
        fallback = KeywordBrain([r["name"] for r in repo.rms(conn)])
        if use_ai:
            brain = model_brain()
        else:
            brain = fallback
        ctx = context(conn, rm_id, question=question, writer=brain if use_ai else None, model=brain.model)
        # A model's history and the keyword planner's are kept apart.
        live = {"brain": brain, "used_fallback": False}
        options = {"thread_id": f"{rm_id}:{session_id}:{brain.name}", "ctx": ctx, "live": live, "fallback": fallback}
        run = {"configurable": options, "recursion_limit": 4 * MAX_STEPS}
        previous = GRAPH.get_state(run).values
        history, memory = ([], previous["memory"]) if previous else earlier(conn, rm_id, session_id)
        state = {"messages": history + [{"role": "user", "content": question}], "memory": memory,
                 "question": question, "results": [], "pending": [], "answer": ""}
        if previous.get("pending"):   # a run that stopped half way leaves unanswered tool calls: close them first
            state["messages"].insert(0, {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": c["id"], "content": "Not run.", "is_error": True} for c in previous["pending"]]})

        steps, trace, answer, results = [], [], "", []
        yield {"type": "start", "mode": brain.name, "model": brain.model}
        if remembered := carried(memory):
            trace.append({"type": "context", "items": remembered})
            yield trace[-1]
        for mode, chunk in GRAPH.stream(state, run, stream_mode=["custom", "updates"]):
            if mode == "custom":
                if chunk["type"] == "step":
                    steps.append({k: chunk[k] for k in ("tool", "input", "ok", "summary", "ms")})
                if chunk["type"] in ("thought", "step", "notice"):
                    trace.append(chunk)
                if chunk["type"] == "result":
                    results.append({"tool": chunk["tool"], "data": chunk["data"]})
                yield chunk
            elif "plan" in chunk and chunk["plan"].get("answer"):
                answer = chunk["plan"]["answer"]

        spent = brain.usage if brain is not fallback else {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
        model = None if live["used_fallback"] else brain.model
        mode = "fallback" if live["used_fallback"] else brain.name
        duration = round((time.perf_counter() - started) * 1000)
        run_id = repo.new_id("run")
        repo.save_agent_run(conn, run_id=run_id, session_id=session_id, rm_id=rm_id, asked_at=ctx.now, question=question,
                            answer=answer, steps=steps, model_version=model, input_tokens=spent["input_tokens"],
                            output_tokens=spent["output_tokens"], cost_usd=round(spent["cost_usd"], 5), duration_ms=duration,
                            mode=mode, rule_version=ctx.rule_version, trace=trace, results=results,
                            memory=GRAPH.get_state(run).values.get("memory", {}))
    yield {"type": "answer", "text": answer, "run": {"run_id": run_id, "model": model, "duration_ms": duration,
                                                    "tool_calls": len(steps), "rule_version": ctx.rule_version, **spent}}
