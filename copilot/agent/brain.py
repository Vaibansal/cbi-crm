"""What the agent loop needs from whatever is doing the thinking.

Two implementations: `claude.ClaudeBrain` (a language model) and `keyword.KeywordBrain`
(no model at all). Another provider means implementing `Brain` and `Writer` and returning it from
`model_brain`."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class Step:
    """One decision: either tool calls to run, or the final answer."""
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    content: list[dict] = field(default_factory=list)   # the assistant turn, kept unchanged in history
    usage: dict = field(default_factory=dict)


@dataclass
class Turn:
    question: str
    history: list[dict]          # every message of the conversation so far, this question included
    results: list[dict]          # tool calls already made for this question
    memory: dict                 # filters, last list and last customer, for follow-ups
    rm: dict
    today: str
    final: bool = False          # true when the step limit is reached and an answer is due


class Brain(Protocol):
    name: str
    model: str | None

    def next_step(self, turn: Turn) -> Step: ...


class Writer(Brain, Protocol):
    """What a language model does besides planning. The keyword planner does none of these."""

    def write_messages(self, items: list[dict], instructions: str | None = None) -> dict[str, str]: ...
    def verify_messages(self, items: list[dict]) -> dict[str, list[dict]]: ...
    def verify_message(self, text: str, facts: dict) -> list[dict]: ...
    def extract_call(self, transcript: str, today: str): ...


def model_brain() -> Writer:
    """The language model in use. This is the only place it is chosen."""
    from .claude import ClaudeBrain
    return ClaudeBrain()

