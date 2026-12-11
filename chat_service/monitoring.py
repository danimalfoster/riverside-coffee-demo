"""Error alerts through Sentry, on only when SENTRY_DSN is set (Render sets it; local runs don't).

What goes to Sentry: crashes, plus anything logged at ERROR (Snowflake sign-in failures, agent
session errors, report failures). Each new kind of error sends an email.

What doesn't: visitors' questions and Claude's answers, request bodies, IP addresses, cookies,
request headers, and the values of variables in stack traces. No performance tracing, so it stays on the free plan.
"""

from __future__ import annotations

import logging
import os
import re

OFF = {"mode": "off"}


def _scrub(event: dict) -> dict:
    """Last pass before an error leaves: drop the query string and any request data that's left."""
    request = event.get("request")
    if isinstance(request, dict):
        request.pop("query_string", None)
        request.pop("data", None)
        request.pop("cookies", None)
        request.pop("env", None)
        if isinstance(request.get("url"), str):
            request["url"] = request["url"].split("?", 1)[0]
    event.pop("user", None)
    crumbs = event.get("breadcrumbs")
    for crumb in (crumbs.get("values", []) if isinstance(crumbs, dict) else crumbs or []):
        if isinstance(crumb.get("message"), str):
            crumb["message"] = re.sub(r"\?[^\s\"']*", "", crumb["message"])
    return event


def start(**extra) -> bool:
    """Turn Sentry on if SENTRY_DSN is set. extra goes to sentry_sdk.init (tests pass before_send)."""
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        return False
    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration

    if sentry_sdk.get_client().is_active():  # already on; a second call changes nothing
        return True

    after = extra.pop("before_send", None)

    def before_send(event, hint):
        event = _scrub(event)
        return after(event, hint) if after else event

    sentry_sdk.init(
        dsn=dsn,
        environment=os.environ.get("SENTRY_ENVIRONMENT", "production"),
        release=os.environ.get("RENDER_GIT_COMMIT") or None,
        traces_sample_rate=None,
        max_request_body_size="never",
        data_collection={
            "user_info": False,
            "cookies": OFF,
            "http_headers": {"request": OFF},  # X-Forwarded-For carries the visitor's IP
            "http_bodies": [],
            "url_query_params": OFF,
            "gen_ai": {"inputs": False, "outputs": False},
            "mcp": {"inputs": False, "outputs": False},
            "stack_frame_variables": False,
        },
        integrations=[LoggingIntegration(level=None, event_level=logging.ERROR)],
        before_send=before_send,
        **extra,
    )
    return True
