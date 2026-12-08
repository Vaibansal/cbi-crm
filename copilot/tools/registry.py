"""Tool registry: one place for names, input schemas, validation and errors.

A new capability is a new decorated function. The agent and the API pick it up from here."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date, datetime

from .. import config, repo


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class Context:
    """Who is asking, what time it is, and the versioned settings. Never supplied by the model."""
    conn: object
    rm: dict
    now: datetime
    rule_version: str
    rules: dict
    question: str = ""
    writer: object | None = None      # language model that writes free-form text, or None
    model: str | None = None
    loaded: list | None = None        # the whole book, held when one request reads it several times

    def book(self) -> list:
        return self.loaded if self.loaded is not None else repo.customers(self.conn, self.portfolios, self.now)

    @property
    def portfolios(self) -> list[str]:
        return self.rm["portfolios"]

    @property
    def period_end(self) -> date:
        return config.period_end(self.now.date())

    def customer(self, customer_id: str):
        """The customer if they are in this RM's portfolio. Anything else looks the same as not existing."""
        found = repo.customers(self.conn, self.portfolios, self.now, [customer_id])
        if not found:
            repo.audit(self.conn, self.now, self.rm["rm_id"], "access_denied", {"customer_id": customer_id})
            raise ToolError("not_found", "No such customer in your portfolio.")
        return found[0]


def context(conn, rm_id: str, now: datetime | None = None, **extra) -> Context:
    rm = repo.rm(conn, rm_id)
    if not rm:
        raise ToolError("unknown_rm", "Unknown relationship manager.")
    version, rules = repo.rule_set(conn)
    return Context(conn=conn, rm=rm, now=now or config.now(), rule_version=version, rules=rules, **extra)


@dataclass
class Tool:
    name: str
    description: str
    properties: dict
    required: list[str] = field(default_factory=list)
    function: object = None
    title: str = ""                    # the step as the RM reads it
    summary: object = None             # result data -> one line for the RM


TOOLS: dict[str, Tool] = {}


def tool(name: str, description: str, properties: dict | None = None, required: list[str] | None = None,
         title: str = "", summary=lambda data: "Done"):
    def register(function):
        TOOLS[name] = Tool(name, description, properties or {}, required or [], function, title or name, summary)
        return function
    return register


def specs() -> list[dict]:
    return [{"name": t.name, "description": t.description,
             "input_schema": {"type": "object", "properties": t.properties, "required": t.required, "additionalProperties": False}}
            for t in TOOLS.values()]


TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list}


def validate(spec: Tool, args: dict) -> None:
    if unknown := set(args) - set(spec.properties):
        raise ToolError("bad_input", f"Unknown input: {', '.join(sorted(unknown))}")
    if missing := [k for k in spec.required if k not in args]:
        raise ToolError("bad_input", f"Missing input: {', '.join(missing)}")
    for key, value in args.items():
        rule = spec.properties[key]
        wanted = TYPES[rule["type"]]
        if not isinstance(value, wanted) or (isinstance(value, bool) and wanted is not bool):
            raise ToolError("bad_input", f"{key} must be a {rule['type']}")
        if "enum" in rule and value not in rule["enum"]:
            raise ToolError("bad_input", f"{key} must be one of {rule['enum']}")


def jsonable(value):
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return value


def run_tool(ctx: Context, name: str, args: dict) -> dict:
    """Runs one tool call. Errors come back as data so the agent can react to them."""
    started = time.perf_counter()
    try:
        if name not in TOOLS:
            raise ToolError("unknown_tool", f"There is no tool called {name}.")
        args = {k: v for k, v in args.items() if v is not None}
        validate(TOOLS[name], args)
        result = {"ok": True, "data": jsonable(TOOLS[name].function(ctx, **args))}
    except ToolError as error:
        result = {"ok": False, "error": error.code, "message": error.message}
    result["ms"] = round((time.perf_counter() - started) * 1000)
    return result
