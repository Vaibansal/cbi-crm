"""python -m copilot          start the app (creates and fills the database the first time)
python -m copilot --reset  rebuild the database from scratch, then start"""
import argparse
import os

import uvicorn

from . import config, db


def main() -> None:
    parser = argparse.ArgumentParser(prog="copilot")
    parser.add_argument("--reset", action="store_true", help="rebuild the synthetic database")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--host", default="127.0.0.1", help="the demo has no sign-in, so it stays on this machine by default")
    options = parser.parse_args()
    db.load(reset=options.reset)
    mode = f"AI on ({config.MODEL})" if config.ai_enabled() else "AI off (keyword planner). Set ANTHROPIC_API_KEY to turn it on."
    print(f"RM Copilot on http://{options.host}:{options.port}  -  {mode}", flush=True)
    uvicorn.run("copilot.api:app", host=options.host, port=options.port, log_level="warning")


if __name__ == "__main__":
    main()
