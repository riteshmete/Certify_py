"""Checks shared by several routes."""

import os

from fastapi import HTTPException, Request

from app.core.limits import Limit, groq_limit
from app.services import google


def too_many(limit: Limit, request: Request) -> str | None:
    """Count one use by this visitor. Returns "minute" or "day" if that is over the limit."""
    return limit.check(request.client.host if request.client else "")


def wait_a_minute() -> HTTPException:
    return HTTPException(429, "That's a lot of requests. Please wait a minute and try again.")


def can_use_groq(request: Request) -> bool:
    """Whether to use Groq. Over the daily limit the app works without it, as if no key was set."""
    if not os.getenv("GROQ_API_KEY"):
        return False
    over = too_many(groq_limit, request)
    if over == "minute":
        raise wait_a_minute()
    return not over


def signed_in_account(request: Request) -> google.Account:
    account = google.find_account(request.cookies.get("session", ""))
    if not account:
        raise HTTPException(401, "Sign in with Google first.")
    return account
