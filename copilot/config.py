"""Settings from the environment. Nothing secret is ever read from a file in the repository."""
from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SETTINGS = json.loads((DATA / "settings.json").read_text(encoding="utf8"))
ZONE = ZoneInfo(SETTINGS["time_zone"])
BANK = SETTINGS["bank_name"]

# The demo clock. The synthetic world is built around 9 December 2026.
DEMO_NOW = "2026-12-09T11:35:00+05:30"


def now() -> datetime:
    return datetime.fromisoformat(os.getenv("COPILOT_NOW", DEMO_NOW)).astimezone(ZONE)


def period_end(day: date) -> date:
    """'This month' means up to the last day of the current month."""
    following = date(day.year + day.month // 12, day.month % 12 + 1, 1)
    return date.fromordinal(following.toordinal() - 1)


# A small model plans, writes and reads calls. A stronger, different one checks what may reach a customer.
MODEL = os.getenv("COPILOT_MODEL", "claude-haiku-5-5")
CHECK_MODEL = os.getenv("COPILOT_CHECK_MODEL", "claude-sonnet-5-5")


def ai_enabled() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY")) and os.getenv("COPILOT_AI", "on").lower() != "off"
