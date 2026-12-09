"""The HTTP surface: the event stream, draft approval and the call endpoints."""
import json

import pytest
from fastapi.testclient import TestClient

from copilot import db
from copilot.api import app

client = TestClient(app)
NEHA, ARJUN = {"X-RM-ID": "RM01"}, {"X-RM-ID": "RM02"}


def events(question, headers=NEHA, session="api"):
    response = client.post("/api/ask", headers=headers, json={"session_id": session, "question": question, "use_ai": False})
    assert response.status_code == 200
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


@pytest.fixture(scope="module")
def drafts():
    found = events("Top 5 high-value customers for a personal loan with WhatsApp messages", session="drafts")
    result = next(e for e in found if e["type"] == "result" and e["tool"] == "draft_messages")
    return {d["customer_id"]: d for d in result["data"]["drafts"]}


def test_stream_ends_with_an_answer_and_its_cost():
    found = events("What are my tasks today?")
    assert found[0]["type"] == "start" and found[-1]["type"] == "answer"
    assert found[-1]["run"]["cost_usd"] == 0


def test_an_edit_with_a_claim_is_blocked_and_cannot_be_approved(drafts):
    free = drafts["C02"]["draft_id"]
    bad = client.post(f"/api/drafts/{free}", headers=NEHA,
                      json={"action": "edit", "body": "Hi Priya, Neha from CBI Bank. You are pre-approved! Call?"}).json()
    assert bad["status"] == "blocked"
    assert client.post(f"/api/drafts/{free}", headers=NEHA, json={"action": "simulate_send"}).status_code == 400


def test_approval_is_simulated(drafts):
    chosen = drafts["C06"]["draft_id"]
    assert client.post(f"/api/drafts/{chosen}", headers=NEHA, json={"action": "simulate_send"}).json()["status"] == "simulated_sent"
    # A real send starts the two-week gap before another offer. Undo it, so later tests see the book as it was.
    with db.connect() as conn:
        conn.execute("DELETE FROM crm.rm_action WHERE action = 'simulated_send'")
        conn.commit()


def test_another_rm_cannot_see_the_draft_or_customer(drafts):
    assert client.post(f"/api/drafts/{drafts['C01']['draft_id']}", headers=ARJUN, json={"action": "simulate_send"}).status_code == 404
    assert client.get("/api/customers/C01", headers=ARJUN).status_code == 404
    assert client.get("/api/customers/C01", headers={"X-RM-ID": "nobody"}).status_code == 403


def test_pages_load():
    for path in ("/", "/app.js", "/styles.css", "/ask.js", "/dashboard.js", "/api/session", "/api/portfolio", "/api/conversations", "/api/ops/summary",
                 "/api/sample-calls", "/api/customers/C06"):
        assert client.get(path, headers=NEHA).status_code == 200, path
