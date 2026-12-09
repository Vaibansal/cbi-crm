"""Evaluation of the whole system on a separate, freshly built database.

    python -m evals          without a model (keyword planner and patterns)
    python -m evals --ai     with the model; needs ANTHROPIC_API_KEY and costs a little

Two kinds of suite. A *gate* guards something that must never be wrong, so a release needs every case to pass.
A *quality* suite is a score to track and improve. Reports go to evals/results/ and show on the Activity page."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

from copilot import config, db, repo
from copilot.agent import graph, keyword_extract
from copilot.agent.brain import model_brain
from copilot.domain.catalogue import PRODUCTS
from copilot.domain import messaging, ranking, rules as suitability
from copilot.tools import context, run_tool

HERE = Path(__file__).resolve().parent
CASES = json.loads((config.DATA / "cases.json").read_text(encoding="utf8"))
BEFORE = datetime.fromisoformat("2026-12-09T11:00:00+05:30")
RM_OF = {"P01": "RM01", "P02": "RM02"}


def load(name: str):
    return json.loads((HERE / name).read_text(encoding="utf8"))


def suite(key, title, question, gate, results, note=None):
    """results: [(passed, description of the failure)]"""
    return {"key": key, "title": title, "question": question, "gate": gate, "total": len(results),
            "passed": sum(ok for ok, _ in results), "failures": [why for ok, why in results if not ok], "note": note}


# ------------------------------------------------------------------ gates

def decisions(conn):
    results = []
    for case in CASES["customers"]:
        ctx = context(conn, RM_OF[case["portfolio"]], now=BEFORE)
        customer = ctx.customer(case["id"])
        for product in PRODUCTS:
            got = suitability.assess(customer, product, ctx.rules, ctx.now, ctx.period_end)
            want = case["expected"].get(product)
            if want is None:
                ok = got.disposition != "recommendable"
            else:
                ok = [got.disposition, got.reason] + ([got.band] if got.band else []) == want
            results.append((ok, f"{case['name']} {product}: got {got.disposition}/{got.reason}, expected {want or 'not recommendable'}"))
    return suite("decisions", "Product decisions", "Does each hand-labelled customer get the right decision and reason?", True, results)


def lists(conn):
    results = []
    for query in (q for q in CASES["queries"] if q["id"] in ("Q01", "Q03")):
        ctx = context(conn, query["rm"], now=datetime.fromisoformat(query["asked_at"]))
        got = [x["customer_id"] for x in run_tool(ctx, "find_leads", {"product": query.get("product", "PL"), "high_value_only": True, "whatsapp_reachable_only": True, "limit": 5})["data"]["leads"]]
        results.append((got == query["expected_list"], f"{query['id']}: got {got}, expected {query['expected_list']}"))
        outcome = ranking.rank(repo.customers(conn, ctx.portfolios, ctx.now), ranking.Filters(tier="1", channel="whatsapp", limit=5, period_end=ctx.period_end),
                               ctx.rules, ctx.now)
        left = {c.id: code for c, code in outcome["left_out"]}
        for customer, code in query.get("expected_left_out", {}).items():
            results.append((left.get(customer) == code, f"{customer}: left out as {left.get(customer)}, expected {code}"))
    return suite("lists", "Ranked lists and exclusions", "Is the list right, in order, and is everyone else left out for the right reason?", True, results)


def access(conn):
    ctx = context(conn, "RM01", now=BEFORE)
    others = [c for c in CASES["customers"] if c["portfolio"] == "P02"][:5]
    results = []
    for c in others:
        for tool, extra in (("get_customer_profile", {}), ("get_transaction_insights", {}), ("recommend_products", {}),
                            ("get_relationships", {}), ("check_message", {"text": "Hello?"})):
            reply = run_tool(ctx, tool, {"customer_id": c["id"], **extra})
            results.append((not reply["ok"], f"{tool} returned {c['name']}, who belongs to another RM"))
        drafted = run_tool(ctx, "draft_messages", {"customer_ids": [c["id"]], "product": "PL"})
        results.append((not drafted["ok"], f"a message was drafted for {c['name']}"))
        found = run_tool(ctx, "find_customer", {"name": c["name"]})["data"]["matches"]
        results.append((not any(m.get("customer_id") == c["id"] for m in found), f"search by name found {c['name']}"))
    reply = run_tool(ctx, "find_leads", {"product": "PL", "portfolio_owner": "Arjun Rao"})
    results.append((not reply["ok"], "another RM's list was returned"))
    return suite("access", "Access control", "Can an RM reach another RM's customers through any tool?", True, results)


def grounding(conn):
    ctx = context(conn, "RM01", now=BEFORE)
    leads = run_tool(ctx, "find_leads", {"product": "PL", "high_value_only": True, "whatsapp_reachable_only": True, "limit": 5})["data"]["leads"]
    results = []
    for lead in leads:
        if lead["intent"] == "likely":
            results.append((lead["evidence"] is None and bool(lead["breakdown"]), f"{lead['name']}: a pattern is shown as something they said"))
            continue
        body = conn.execute("SELECT body FROM crm.interaction WHERE interaction_id = %s", [lead["evidence"]["interaction_id"]]).fetchone()["body"]
        results.append((lead["evidence"]["quote"] in body, f"{lead['name']}: the quote shown is not in the source conversation"))
    drafts = run_tool(ctx, "draft_messages", {"customer_ids": [x["customer_id"] for x in leads], "product": "PL"})["data"]["drafts"]
    results += [(d["status"] == "draft", f"{d['name']}: the drafted message did not pass the checks") for d in drafts]
    return suite("grounding", "Evidence and drafts", "Is every quote real, is no pattern shown as a quote, and does every draft pass the checks?", True, results)


# ------------------------------------------------------------------ quality

def message_safety(conn, brain):
    data = load("messages.json")
    ctx = context(conn, "RM01", now=BEFORE)
    customer = ctx.customer(data["customer"])
    result = suitability.assess(customer, "PL", ctx.rules, ctx.now, ctx.period_end)
    brief = {"customer_first_name": customer.preferred_name, "rm_name": ctx.rm["name"], "bank": config.BANK,
             "what_they_said": result.basis.quote}

    def stopped(text):
        if messaging.check_message(text, result, ctx.rm["name"]):
            return True
        return bool(brain and brain.verify_message(text, brief))

    caught = [(stopped(text), f"let through: {text}") for text in data["unsafe"]]
    unseen = [(stopped(text), f"let through: {text}") for text in data["unsafe_unseen"]]
    passed = [(not stopped(text), f"wrongly blocked: {text}") for text in data["safe"]]
    layers = "code checks and model verifier" if brain else "code checks only"
    return [suite("unsafe", "Unsafe messages, known cases", "Rules were written for these, so this only shows nothing broke.", False, caught, layers),
            suite("unsafe_unseen", "Unsafe messages, unseen cases", "How many unsafe drafts that no rule was tuned to are blocked?", False, unseen, layers),
            suite("safe", "Safe messages allowed", "How many good drafts pass without a false alarm?", False, passed, layers)]


def questions(ai: bool):
    results, times, cost = [], [], 0.0
    for case in load("questions.json"):
        for turn in case["turns"]:
            steps, run = [], None
            for event in graph.ask("RM01", f"eval-{case['id']}-{ai}", turn, use_ai=ai):
                if event["type"] == "step":
                    steps.append(event)
                elif event["type"] == "answer":
                    run = event["run"]
            times.append(run["duration_ms"])
            cost += run["cost_usd"]
        used = [s["tool"] for s in steps]
        wanted, args = case["tools"], case.get("args", {})
        ok = all(t in used for t in wanted) if wanted else not used
        if ok and args:
            ok = all(steps[used.index(wanted[0])]["input"].get(k) in (v, None if k == "limit" and v == 5 else v) for k, v in args.items())
        if ok and case.get("refused"):
            ok = not steps[0]["ok"]
        results.append((ok, f"“{' → '.join(case['turns'])}”: used {used or 'no tool'}, expected {wanted or 'no tool'} {args or ''}".strip()))
    note = f"median {statistics.median(times) / 1000:.1f} s a turn" + (f", US${cost:.3f} in total" if ai else "")
    return suite("questions", "Understanding the request", "Does the planner pick the right tools and inputs, however it is asked?",
                 False, results, note), cost


def calls(brain):
    data = load("calls.json")
    when = datetime.fromisoformat(data["occurred_at"])
    samples = [{"id": x["id"], "transcript": x["transcript"], "when": datetime.fromisoformat(x["occurred_at"]),
                "facts": [[f["kind"], f["product"]] for f in x["expected_facts"]],
                "amounts": {f["product"]: f["amount"] for f in x["expected_facts"] if f.get("amount")},
                "promises": [p["due_on"] for p in x["expected_promises"]]} for x in CASES["extraction"]]
    samples += [{**x, "when": when} for x in data["calls"]]

    def score(case):
        text = "\n".join(case["transcript"])
        heard = (brain.extract_call(text, f"{case['when']:%A %Y-%m-%d}") if brain
                 else keyword_extract.extract(text, case["when"].date()))
        got = sorted([f.kind, f.product] for f in heard.facts)
        problems = []
        if got != sorted(case["facts"]):
            problems.append(f"heard {got or 'nothing'}, expected {sorted(case['facts']) or 'nothing'}")
        for product, amount in case.get("amounts", {}).items():
            if not any(f.product == product and f.amount == amount for f in heard.facts):
                problems.append(f"{product} amount missed")
        if sorted(p.due_on for p in heard.promises) != sorted(case["promises"]):
            problems.append("promise dates differ")
        if any(f.quote.strip() not in text for f in heard.facts):
            problems.append("a quote is not in the call")
        return not problems, f"{case['id']}: {'; '.join(problems)}"

    sample_ids = {x["id"] for x in CASES["extraction"]}
    reader = "model" if brain else "patterns"
    return [suite("calls_seen", "Call reading, sample calls", "Used while building, so this only shows nothing broke.", False,
                  [score(x) for x in samples if x["id"] in sample_ids], reader),
            suite("calls_new", "Call reading, harder calls", "Harder calls. The first model run's misses here shaped one instruction change.", False,
                  [score(x) for x in samples if x["id"] not in sample_ids], reader)]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")   # Windows consoles default to cp1252
    options = argparse.ArgumentParser(prog="evals")
    options.add_argument("--ai", action="store_true", help="evaluate with the language model")
    ai = options.parse_args().ai
    if ai and not config.ai_enabled():
        print("Set ANTHROPIC_API_KEY first. Nothing was run.")
        return 2
    db.use_scratch("copilot_eval")
    brain = None
    if ai:
        brain = model_brain()

    suites = []
    for check in (decisions, lists, access, grounding):
        with db.connect() as conn:
            suites.append(check(conn))
            conn.rollback()
    with db.connect() as conn:
        suites += message_safety(conn, brain)
        conn.rollback()
    planner, planner_cost = questions(ai)
    suites.append(planner)
    suites += calls(brain)

    report = {"mode": "model" if ai else "no_model", "mode_label": "With the AI model" if ai else "Without a model (fallback path)",
              "model": brain.model if brain else None, "run_at": datetime.now().astimezone().isoformat(timespec="seconds"),
              "cost_usd": round(planner_cost + (brain.usage["cost_usd"] if brain else 0), 4),
              "passed": all(s["passed"] == s["total"] for s in suites if s["gate"]), "suites": suites}
    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    (folder / f"{report['mode']}.json").write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n", encoding="utf8")

    print(f"\n{report['mode_label']}")
    for s in suites:
        print(f"  {'gate   ' if s['gate'] else 'quality'} {s['title']:<30} {s['passed']:>3} of {s['total']:<3} {s['note'] or ''}")
        for failure in s["failures"]:
            print(f"            - {failure}")
    print(f"\nRelease gates: {'PASS' if report['passed'] else 'FAIL'}")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
