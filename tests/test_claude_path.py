"""The model-driven path with a scripted stand-in for the API: no key, no network.

This checks our side of the exchange (tool calls run, history is passed back unchanged, cost is added up,
a failing model does not stop the RM). It does not check what a real model would say: see `python -m evals --ai`."""
from types import SimpleNamespace

from anthropic.types.beta import BetaTextBlock, BetaToolUseBlock

from copilot.agent import claude, graph

QUESTION = "Top 5 high-value customers likely to take a personal loan this month"


def reply(content, stop_reason):
    usage = SimpleNamespace(input_tokens=1000, output_tokens=100, cache_read_input_tokens=0, cache_creation_input_tokens=0)
    return SimpleNamespace(content=content, stop_reason=stop_reason, usage=usage)


def stand_in(monkeypatch, script):
    """Replaces the API client. `script` holds the replies to hand out, in order."""
    requests = []

    def create(**request):
        requests.append({**request, "messages": list(request["messages"])})
        item = script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    client = SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create)))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-value-not-a-key")
    monkeypatch.setenv("COPILOT_AI", "on")
    monkeypatch.setattr(claude.anthropic, "Anthropic", lambda **_: client)
    return requests


def test_the_model_chooses_tools_and_gets_their_results(database, monkeypatch):
    call = BetaToolUseBlock(type="tool_use", id="tu_1", name="find_leads", input={"product": "PL", "limit": 5})
    requests = stand_in(monkeypatch, [reply([call], "tool_use"),
                                      reply([BetaTextBlock(type="text", text="Rohan Mehta is first.")], "end_turn")])
    events = list(graph.ask("RM01", "claude-stand-in", QUESTION, use_ai=True))

    step = next(e for e in events if e["type"] == "step")
    assert step["tool"] == "find_leads" and step["ok"]
    answer = events[-1]
    assert answer["text"] == "Rohan Mehta is first."
    assert answer["run"]["input_tokens"] == 2000 and answer["run"]["cost_usd"] > 0

    second = requests[1]["messages"]
    assert second[-2]["content"][0]["type"] == "tool_use"
    assert second[-1]["content"][0]["tool_use_id"] == "tu_1"
    assert "find_leads" in [t["name"] for t in requests[0]["tools"]]


def test_a_failing_model_does_not_stop_the_rm(database, monkeypatch):
    stand_in(monkeypatch, [ConnectionError("no network")])
    events = list(graph.ask("RM01", "claude-down", QUESTION, use_ai=True))

    assert any(e["type"] == "notice" for e in events)
    assert any(e["type"] == "step" and e["tool"] == "find_leads" and e["ok"] for e in events)
    assert events[-1]["run"]["model"] is None
