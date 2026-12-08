"""What the agent loop needs from whatever is doing the thinking.

Two implementations: `claude.ClaudeBrain` (a language model) and `keyword.KeywordBrain`
(no model at all). Adding another provider means implementing this and nothing else."""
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
