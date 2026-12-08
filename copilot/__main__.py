"""python -m copilot          start the app (creates and fills the database the first time)
python -m copilot --reset  rebuild the database from scratch, then start"""
import argparse
import os

import uvicorn

from . import config, db, login


def main() -> None:
    parser = argparse.ArgumentParser(prog="copilot")
    parser.add_argument("--reset", action="store_true", help="rebuild the synthetic database")
    parser.add_argument("--port", type=int, default=int(os.getenv("PORT", "8000")))
    parser.add_argument("--host", default="127.0.0.1", help="stays on this machine by default; any other address needs a sign-in")
    options = parser.parse_args()
    if options.host not in ("127.0.0.1", "localhost", "::1") and not (login.required() and os.getenv("COPILOT_LOGIN_EMAIL")):
        parser.error("set COPILOT_LOGIN_EMAIL and COPILOT_PASSWORD before opening the app to other machines")
    db.load(reset=options.reset)
    mode = f"AI on ({config.MODEL})" if config.ai_enabled() else "AI off (keyword planner). Set ANTHROPIC_API_KEY to turn it on."
    print(f"CRM on http://{options.host}:{options.port}  -  {mode}", flush=True)
    uvicorn.run("copilot.api:app", host=options.host, port=options.port, log_level="warning")


if __name__ == "__main__":
    main()
