"""Writing several messages at once, and checking wording the RM has changed. The model is a stand-in."""
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from copilot import api
from copilot.agent import claude
from copilot.tools import context, run_tool

RM = {"X-RM-ID": "RM01"}


class Writer:
    """Writes acceptable text, and objects to anything containing the word "surely"."""

    def __init__(self, spoil: int = 0):
        self.writes, self.checks, self.spoil = [], [], spoil

    def write_messages(self, items, instructions=None):
        self.writes.append(items)
        tail = " This will surely work out." if len(self.writes) <= self.spoil else ""
        return {i["id"]: f"Hi {i['facts']['customer_first_name']}, this is {i['facts']['rm_name']} from CBI Bank."
                         f"{tail} Shall we talk today?" for i in items}

    def verify_messages(self, items):
        self.checks.append(items)
        return {i["id"]: [{"rule": "unsupported_claim", "detail": "promises an outcome"}] if "surely" in i["draft"] else []
                for i in items}


def drafts(conn, writer):
    ctx = context(conn, "RM01", writer=writer, model="stand-in")
    leads = run_tool(ctx, "find_leads", {"product": "PL", "high_value_only": True, "whatsapp_reachable_only": True, "limit": 5})["data"]["leads"]
    free = [x["customer_id"] for x in leads]
    made = run_tool(ctx, "draft_messages", {"customer_ids": [x["customer_id"] for x in leads], "product": "PL"})["data"]["drafts"]
    return free, made


def test_one_request_writes_and_one_checks(conn):
    writer = Writer()
    free, made = drafts(conn, writer)
    assert len(writer.writes) == 1 and len(writer.checks) == 1
    assert sorted(i["id"] for i in writer.writes[0]) == sorted(free)
    assert all(d["written_by"] == "stand-in" for d in made if d["customer_id"] in free)


def test_a_rejected_draft_is_rewritten_once(conn):
    writer = Writer(spoil=1)
    free, made = drafts(conn, writer)
    assert len(writer.writes) == 2
    assert writer.writes[1][0]["fix"] == ["promises an outcome"]
    assert all(d["status"] == "draft" and "surely" not in d["message"] for d in made if d["customer_id"] in free)


def test_a_draft_rejected_twice_uses_our_own_wording(conn):
    free, made = drafts(conn, Writer(spoil=2))
    assert all(d["written_by"] == "built-in wording" and len(d["attempts"]) == 2 for d in made if d["customer_id"] in free)


def edit(client, monkeypatch, verdict, text_tail):
    """Drafts without a model, then edits one free-form message with a stand-in checker."""
    leads = client.post("/api/ask", headers=RM, json={"session_id": "edit", "use_ai": False,
                        "question": "Top 5 for a personal loan with messages"}).text
    assert "draft_messages" in leads
    import json
    events = [json.loads(line[6:]) for line in leads.split("\n\n") if line.startswith("data: ")]
    made = next(e for e in events if e["type"] == "result" and e["tool"] == "draft_messages")["data"]["drafts"]
    draft = next(d for d in made if d.get("draft_id"))

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-value-not-a-key")
    monkeypatch.setenv("COPILOT_AI", "on")
    monkeypatch.setattr(claude.anthropic, "Anthropic", lambda **_: None)
    monkeypatch.setattr(claude.ClaudeBrain, "verify_message", verdict)
    return client.post(f"/api/drafts/{draft['draft_id']}", headers=RM,
                       json={"action": "edit", "body": draft["message"].replace("?", f"? {text_tail}")}).json()


def test_the_model_check_runs_on_an_edited_message(database, monkeypatch):
    seen = []
    reply = edit(TestClient(api.app), monkeypatch,
                 lambda self, text, facts: seen.append(text) or [{"rule": "unsupported_claim", "detail": "no"}],
                 "It is all sorted from our side.")        # no fixed rule matches this
    assert seen and reply["status"] == "blocked" and reply["checked_by"] == "fixed rules and model"


def test_an_edit_does_not_pass_when_the_model_cannot_check_it(database, monkeypatch):
    def down(self, text, facts):
        raise ConnectionError("no network")

    reply = edit(TestClient(api.app), monkeypatch, down, "Speak soon.")
    assert reply["status"] == "blocked" and reply["problems"][0]["rule"] == "model_check_unavailable"


def test_every_message_is_written_for_its_own_customer(conn):
    ctx = context(conn, "RM01")
    ids = [x["customer_id"] for x in run_tool(ctx, "find_leads", {"product": "PL", "high_value_only": True, "whatsapp_reachable_only": True, "limit": 5})["data"]["leads"]]
    made = run_tool(ctx, "draft_messages", {"customer_ids": ids, "product": "PL"})["data"]["drafts"]
    bodies = [d["message"].split(".", 1)[1] for d in made]   # beyond the greeting
    assert len(set(bodies)) >= 4, bodies
    assert all(d["based_on"] for d in made)


def test_the_model_writes_each_customer_in_its_own_request():
    """One request per person, so facts cannot cross over, and no extended reasoning for a short message."""
    seen = []

    def parse(**request):
        seen.append(request)
        item = json.loads(request["messages"][0]["content"])["items"][0]
        shape = SimpleNamespace(messages=[SimpleNamespace(id=item["id"], message=f"Hello {item['id']}?")])
        usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0, cache_creation_input_tokens=0)
        return SimpleNamespace(parsed_output=shape, usage=usage, stop_reason="end_turn")

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    brain = claude.ClaudeBrain(model="claude-opus-5", client=client)
    written = brain.write_messages([{"id": i, "facts": {"customer_first_name": i}} for i in ("A", "B", "C")])
    assert written == {"A": "Hello A?", "B": "Hello B?", "C": "Hello C?"}
    assert len(seen) == 3 and all(r["thinking"] == {"type": "disabled"} for r in seen)
    assert brain.usage["output_tokens"] == 15
