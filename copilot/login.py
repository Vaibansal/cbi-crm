"""One shared sign-in for a hosted copy of the demo.

It is on only when COPILOT_PASSWORD is set, so a local run needs nothing. It keeps strangers out, and
away from the paid model. It is not the per-user sign-in a bank would use."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import time
from collections import defaultdict
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

COOKIE, DAYS = "crm_session", 7
OPEN = ("/login", "/healthz")
FAILED: dict[str, list[float]] = defaultdict(list)   # address -> times of wrong attempts
TRIES, WINDOW = 10, 600

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>CRM · CBI Bank</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="robots" content="noindex">
<style>
body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#e9e8e2;color:#1d1f1e;font:15px system-ui,sans-serif}}
form{{background:#fff;border-radius:22px;padding:30px;width:300px;display:grid;gap:12px}}
h1{{margin:0;font-size:22px}} p{{margin:0;color:#6b6f6c;font-size:13px}} label{{display:grid;gap:4px;font-size:13px}}
input{{padding:10px 12px;border:1px solid #d6d8d3;border-radius:10px;font:inherit}}
button{{padding:11px;border:0;border-radius:22px;background:#1d1f1e;color:#fff;font:inherit;cursor:pointer}}
.wrong{{color:#a33a2c}}
</style></head><body><form method="post" action="/login">
<h1>CRM · CBI Bank</h1><p>Demonstration with made-up customers.</p>{problem}
<label>Email<input name="email" type="email" required autofocus autocomplete="username"></label>
<label>Password<input name="password" type="password" required autocomplete="current-password"></label>
<button>Sign in</button></form></body></html>"""


def required() -> bool:
    return bool(os.getenv("COPILOT_PASSWORD"))


def _sign(expires: int) -> str:
    who = os.getenv("COPILOT_LOGIN_EMAIL", "").strip().lower()
    return hmac.new(os.environ["COPILOT_PASSWORD"].encode(), f"{who}:{expires}".encode(), hashlib.sha256).hexdigest()


def signed_in(cookie: str | None) -> bool:
    expires, _, signature = (cookie or "").partition(".")
    return expires.isdigit() and int(expires) > time.time() and hmac.compare_digest(signature, _sign(int(expires)))


def correct(email: str, password: str) -> bool:
    expected = os.getenv("COPILOT_LOGIN_EMAIL", "").strip().lower()
    same_email = hmac.compare_digest(email.strip().lower().encode(), expected.encode())
    same_password = hmac.compare_digest(password.encode(), os.environ["COPILOT_PASSWORD"].encode())
    return bool(expected) and same_email and same_password


def page(problem: str = "", status: int = 200) -> HTMLResponse:
    return HTMLResponse(PAGE.format(problem=f'<p class="wrong" role="alert">{problem}</p>' if problem else ""), status)


def install(app: FastAPI) -> None:
    """Call after every other middleware, so nothing runs for someone who is not signed in."""

    @app.middleware("http")
    async def gate(request: Request, call_next):
        if not required() or request.url.path in OPEN or signed_in(request.cookies.get(COOKIE)):
            return await call_next(request)
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "Please sign in."}, 401)
        return RedirectResponse("/login", 303)

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"ok": True}

    @app.get("/login", include_in_schema=False)
    def show():
        return page() if required() else RedirectResponse("/", 303)

    @app.post("/login", include_in_schema=False)
    async def sign_in(request: Request):
        if not required():
            return RedirectResponse("/", 303)
        # The host's proxy adds the visitor's address last, so that one cannot be made up by the visitor.
        address = request.headers.get("x-forwarded-for", "").split(",")[-1].strip() or (request.client.host if request.client else "?")
        recent = FAILED[address] = [t for t in FAILED[address] if t > time.time() - WINDOW]
        if len(recent) >= TRIES:
            return page("Too many attempts. Try again in a few minutes.", 429)
        form = parse_qs((await request.body())[:2000].decode("utf8", "replace"))
        if not correct(form.get("email", [""])[0], form.get("password", [""])[0]):
            recent.append(time.time())
            await asyncio.sleep(1)
            return page("That email and password do not match.", 401)
        expires = int(time.time()) + DAYS * 86400
        response = RedirectResponse("/", 303)
        response.set_cookie(COOKIE, f"{expires}.{_sign(expires)}", max_age=DAYS * 86400, httponly=True, samesite="lax",
                            secure=request.headers.get("x-forwarded-proto") == "https")
        return response
