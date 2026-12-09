"""Anita's call, the human confirmation step, and the other three transcripts."""
import json
from datetime import datetime

import pytest

from copilot import calls, config
from copilot.agent import keyword_extract
from copilot.tools import context, run_tool
from copilot.tools.registry import ToolError

CASES = json.loads((config.DATA / "cases.json").read_text(encoding="utf8"))
AFTER_CALL = datetime.fromisoformat(CASES["customers"][5]["after_call"]["as_of"])
ANITA = CASES["extraction"][0]
WANTED = CASES["queries"][1]


def text(case):
    return "\n".join(case["transcript"])


@pytest.mark.parametrize("case", CASES["extraction"], ids=lambda c: c["id"])
def test_pattern_reader(case):
    """The no-AI reader. The model-based reader is scored by `python -m evals --ai`, which needs an API key."""
    found = keyword_extract.extract(text(case), datetime.fromisoformat(case["occurred_at"]).date())
    assert [(f.kind, f.product, f.quote) for f in found.facts] == [(f["kind"], f["product"], f["quote"]) for f in case["expected_facts"]]
    for got, want in zip(found.facts, case["expected_facts"]):
        for key in ("amount", "term_months", "needed_on", "purpose"):
            assert getattr(got, key) == want.get(key), key
    assert [(p.product, p.due_on) for p in found.promises] == [(p["product"], p["due_on"]) for p in case["expected_promises"]]


def top_five(ctx):
    return [x["customer_id"] for x in run_tool(ctx, "find_leads", {"product": "PL", "high_value_only": True, "whatsapp_reachable_only": True, "limit": 5})["data"]["leads"]]


def test_nothing_counts_until_the_rm_confirms(conn):
    ctx = context(conn, "RM01", now=AFTER_CALL)
    heard = calls.read_call(ctx, "C06", text(ANITA), datetime.fromisoformat(ANITA["occurred_at"]))
    assert len(heard["facts"]) == 2 and len(heard["promises"]) == 1
    # Before the call is confirmed her records alone put her on the list, as a Likely lead.
    before = run_tool(ctx, "find_leads", {"product": "PL", "high_value_only": True, "whatsapp_reachable_only": True, "limit": 5})["data"]["leads"]
    assert [x["intent"] for x in before if x["customer_id"] == "C06"] == ["likely"]

    result = calls.confirm_call(ctx, heard["interaction_id"],
                                [{"fact_id": f["fact_id"], "accept": True} for f in heard["facts"]], heard["promises"])
    assert [x["customer_id"] for x in result["top_five"]] == WANTED["expected_list"]
    assert result["rank_before"] == WANTED["expected_rank_before"] and result["rank_after"] == 2
    assert [x["intent"] for x in run_tool(ctx, "find_leads", {"product": "PL", "high_value_only": True, "whatsapp_reachable_only": True, "limit": 5})["data"]["leads"]
            if x["customer_id"] == "C06"] == ["asked"]
    assert [p["product"] for p in result["advice"]["products"] if p["status"] == "recommendable"] == ["PL", "TD"]
    assert [n["code"] for n in result["advice"]["rm_notes"]] == ["borrow_and_deposit"]


def test_a_correction_changes_the_result(conn):
    ctx = context(conn, "RM01", now=AFTER_CALL)
    heard = calls.read_call(ctx, "C06", text(ANITA), datetime.fromisoformat(ANITA["occurred_at"]))
    decisions = [{"fact_id": f["fact_id"], "accept": True} for f in heard["facts"]]
    decisions[0]["changes"] = {"needed_on": "2027-02-01"}
    result = calls.confirm_call(ctx, heard["interaction_id"], decisions, [])
    assert result["rank_after"] is None and result["corrected"] == 1


def test_rejected_statements_do_nothing(conn):
    ctx = context(conn, "RM01", now=AFTER_CALL)
    heard = calls.read_call(ctx, "C06", text(ANITA), datetime.fromisoformat(ANITA["occurred_at"]))
    result = calls.confirm_call(ctx, heard["interaction_id"],
                                [{"fact_id": f["fact_id"], "accept": False} for f in heard["facts"]], [])
    assert result["rank_after"] == result["rank_before"] and not result["displaced"]


def test_another_rm_cannot_touch_the_call(conn):
    mine, theirs = context(conn, "RM01", now=AFTER_CALL), context(conn, "RM02", now=AFTER_CALL)
    heard = calls.read_call(mine, "C06", text(ANITA))
    with pytest.raises(ToolError):
        calls.confirm_call(theirs, heard["interaction_id"], [], [])
    with pytest.raises(ToolError):
        calls.read_call(theirs, "C06", text(ANITA))
