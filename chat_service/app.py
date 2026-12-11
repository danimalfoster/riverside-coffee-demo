"""Public chat service for the Riverside Coffee demo.

A visitor's browser talks to this service; the service talks to a Claude agent (Managed
Agents) and runs the agent's data queries on Snowflake with the read-only REPORTER role. The
Anthropic API key and the Snowflake key stay here.

It also serves the weekly HTML report at /report (latest full week) and /report/YYYY-MM-DD.

Limits, from tightest to broadest: a dollar cap on every chat (enforced by Anthropic),
questions per chat, questions per visitor per day, and questions per day for the whole site.
The Anthropic account's monthly spend limit is the backstop behind all of them.

Run locally:
    .venv\\Scripts\\uvicorn chat_service.app:app --port 8000
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import os
import secrets
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

import anthropic
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent))
import monitoring  # noqa: E402

monitoring.start()  # before FastAPI starts, so Sentry can hook into it
import settings as cfg  # noqa: E402
from tools import run_tool, warm_up  # noqa: E402
from reports import build_report as report  # noqa: E402  (tools puts the repo root on the path)

log = logging.getLogger("riverside.chat")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

app = FastAPI(title="Riverside Coffee chat", docs_url=None, redoc_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cfg.ALLOWED_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
client = anthropic.AsyncAnthropic()
STATIC = Path(__file__).resolve().parent / "static"


# ------------------------------------------------------------------ state (in memory)

@dataclass
class Chat:
    session_id: str
    ip: str
    questions: int = 0
    exhausted: bool = False
    last_used: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


chats: dict[str, Chat] = {}
ip_questions: dict[tuple[dt.date, str], int] = {}
site_questions: dict[dt.date, int] = {}


def client_ip_and_source(request: Request) -> tuple[str, str]:
    """The visitor's IP for the per-visitor limit, and which header it came from.

    Render sits behind Cloudflare, which sets CF-Connecting-IP and refuses requests that try to
    set it themselves, so visitors can't fake it. CLIENT_IP_HEADER overrides the choice. The
    first X-Forwarded-For entry is the fallback; a visitor could fake that one, but the
    site-wide cap and per-chat budget still hold.
    """
    for header in filter(None, [cfg.CLIENT_IP_HEADER, "cf-connecting-ip"]):
        value = request.headers.get(header)
        if value:
            return value.strip(), header.lower()
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip(), "x-forwarded-for"
    return (request.client.host if request.client else "unknown"), "socket"


def client_ip(request: Request) -> str:
    return client_ip_and_source(request)[0]


def today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def questions_left(ip: str) -> int:
    day = today()
    return max(0, min(cfg.QUESTIONS_PER_IP_PER_DAY - ip_questions.get((day, ip), 0),
                      cfg.QUESTIONS_PER_DAY - site_questions.get(day, 0)))


def prune() -> None:
    cutoff = time.monotonic() - cfg.CHAT_IDLE_MINUTES * 60
    for token in [t for t, c in chats.items() if c.last_used < cutoff and not c.lock.locked()]:
        del chats[token]
    day = today()
    for key in [k for k in ip_questions if k[0] != day]:
        del ip_questions[key]
    for key in [k for k in site_questions if k != day]:
        del site_questions[key]


# ------------------------------------------------------------------ routes

@app.on_event("startup")
async def startup() -> None:
    if not (cfg.AGENT_ID and cfg.ENVIRONMENT_ID):
        log.warning("RIVERSIDE_AGENT_ID / RIVERSIDE_ENVIRONMENT_ID are not set; run setup_agent.py")
    try:
        await asyncio.to_thread(warm_up)
    except Exception as exc:
        log.error("Snowflake warm-up failed: %s", exc)


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/health")
async def health() -> dict:
    return {"ok": True, "chats": len(chats)}


@app.get("/api/sentry-test")
async def sentry_test(token: str = "") -> dict:
    """Raise a test error so Sentry sends an alert. Needs SENTRY_TEST_TOKEN; anyone else gets 404."""
    expected = os.environ.get("SENTRY_TEST_TOKEN", "")
    if not expected or not secrets.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(status_code=404)
    raise RuntimeError("Sentry test error: alerts from riverside-coffee-chat are working.")


# ------------------------------------------------------------------ weekly report

REPORT_CACHE_SECONDS = 3600
_report_data: tuple[float, object, object] | None = None
_report_lock = asyncio.Lock()


def _load_report_data():
    conn = report.connect()
    try:
        return report.load(conn)
    finally:
        conn.close()


async def report_data():
    """The report's weekly numbers, fetched from Snowflake at most once an hour.

    Every week's page renders from the same two small tables, so browsing old weeks or a burst
    of visitors doesn't add Snowflake queries.
    """
    global _report_data
    async with _report_lock:
        if _report_data is None or time.monotonic() - _report_data[0] > REPORT_CACHE_SECONDS:
            weekly, categories = await asyncio.to_thread(_load_report_data)
            _report_data = (time.monotonic(), weekly, categories)
        return _report_data[1], _report_data[2]


def _report_problem(status: int, message: str) -> HTMLResponse:
    page = (f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<title>Weekly Sales Report</title><body style="font:16px system-ui;max-width:640px;margin:48px auto;padding:0 16px">'
            f'<p>{message}</p><p><a href="/report">See the latest week</a></p>')
    return HTMLResponse(page, status_code=status)


async def report_page(week: dt.date | None) -> HTMLResponse:
    try:
        weekly, categories = await report_data()
    except Exception as exc:
        log.error("report data failed: %s", exc)
        return _report_problem(503, "The report can't reach the data right now. Please try again in a few minutes.")
    try:
        _, html = report.report_html(weekly, categories, week, link=lambda w: f"/report/{w}")
    except report.ReportError as exc:
        return _report_problem(404, str(exc))
    return HTMLResponse(html, headers={"Cache-Control": "public, max-age=900"})


@app.get("/report")
async def latest_report() -> HTMLResponse:
    return await report_page(None)


@app.get("/report/{week}")
async def weekly_report(week: str) -> HTMLResponse:
    try:
        monday = dt.date.fromisoformat(week)
    except ValueError:
        return _report_problem(404, "Report addresses look like /report/2026-11-16 (a Monday).")
    return await report_page(monday)


@app.get("/api/limits")
async def limits(request: Request) -> dict:
    ip, source = client_ip_and_source(request)
    return {"questions_left_today": questions_left(ip),
            "questions_per_chat": cfg.QUESTIONS_PER_CHAT,
            "visitor_id_from": source}


@app.post("/api/chats")
async def start_chat(request: Request) -> dict:
    prune()
    ip = client_ip(request)
    if questions_left(ip) <= 0:
        raise HTTPException(429, "The demo has reached today's question limit. Please come back tomorrow.")
    session = await client.beta.sessions.create(
        agent=cfg.AGENT_ID,
        environment_id=cfg.ENVIRONMENT_ID,
        title="Public demo chat",
        metadata={"source": "louisvilledataguy-demo"},
        budget={"type": "limit", "max_list_cost": {"amount": str(cfg.CHAT_BUDGET_CENTS), "currency": "USD"}},
    )
    token = secrets.token_urlsafe(24)
    chats[token] = Chat(session_id=session.id, ip=ip)
    log.info("chat started session=%s", session.id)
    return {"chat_id": token, "questions_left": min(cfg.QUESTIONS_PER_CHAT, questions_left(ip))}


class Question(BaseModel):
    text: str


@app.post("/api/chats/{chat_id}/messages")
async def ask(chat_id: str, question: Question, request: Request) -> StreamingResponse:
    chat = chats.get(chat_id)
    if chat is None:
        raise HTTPException(404, "This chat has expired. Start a new one.")
    text = question.text.strip()
    if not text:
        raise HTTPException(400, "Type a question first.")
    if len(text) > cfg.MAX_QUESTION_CHARS:
        raise HTTPException(400, f"Please keep questions under {cfg.MAX_QUESTION_CHARS} characters.")
    if chat.lock.locked():
        raise HTTPException(409, "Still working on your last question.")
    if chat.exhausted or chat.questions >= cfg.QUESTIONS_PER_CHAT:
        raise HTTPException(429, "This chat has reached its limit. Start a new chat to keep going.")
    ip = client_ip(request)
    if questions_left(ip) <= 0:
        raise HTTPException(429, "The demo has reached today's question limit. Please come back tomorrow.")

    day = today()
    ip_questions[(day, ip)] = ip_questions.get((day, ip), 0) + 1
    site_questions[day] = site_questions.get(day, 0) + 1
    chat.questions += 1
    chat.last_used = time.monotonic()
    return StreamingResponse(run_turn(chat, text, ip), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------ one question

def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


async def run_turn(chat: Chat, text: str, ip: str):
    """Send one question to the agent and relay what happens as server-sent events."""
    sid = chat.session_id
    finished = False
    async with chat.lock:
        try:
            yield sse("status", {"text": "Thinking..."})
            async with asyncio.timeout(cfg.TURN_TIMEOUT_SECONDS):
                stream = await client.beta.sessions.events.stream(session_id=sid, event_deltas=["agent.message"])
                async with stream:
                    await client.beta.sessions.events.send(
                        session_id=sid,
                        events=[{"type": "user.message", "content": [{"type": "text", "text": text}]}],
                    )
                    async for event in stream:
                        kind = event.type
                        if kind == "event_delta":
                            piece = getattr(getattr(event.delta, "content", None), "text", "")
                            if piece:
                                yield sse("text_delta", {"id": event.event_id, "text": piece})
                        elif kind == "agent.message":
                            full = "".join(getattr(b, "text", "") for b in event.content)
                            yield sse("text", {"id": event.id, "text": full})
                        elif kind == "agent.custom_tool_use":
                            args = event.input or {}
                            if event.name == "run_query":
                                yield sse("tool", {"name": "run_query", "label": "Querying Snowflake",
                                                   "sql": args.get("sql", "")})
                            elif event.name in ("list_tables", "describe_table"):
                                yield sse("tool", {"name": event.name, "label": "Reading table definitions"})
                            result = await asyncio.to_thread(run_tool, event.name, args)
                            if result.chart:
                                yield sse("chart", result.chart)
                            await client.beta.sessions.events.send(session_id=sid, events=[{
                                "type": "user.custom_tool_result",
                                "custom_tool_use_id": event.id,
                                "content": [{"type": "text", "text": result.text}],
                                "is_error": result.is_error,
                            }])
                        elif kind == "agent.tool_use":
                            yield sse("tool", {"name": event.name, "label": "Working in the Python sandbox"})
                            if getattr(event, "evaluated_permission", None) == "ask":
                                # Nobody is watching to approve, so paused sandbox calls are declined.
                                await client.beta.sessions.events.send(session_id=sid, events=[{
                                    "type": "user.tool_confirmation", "tool_use_id": event.id,
                                    "result": "deny", "deny_message": "Not available in this demo.",
                                }])
                        elif kind == "session.status_idle":
                            reason = event.stop_reason.type if event.stop_reason else "end_turn"
                            if reason == "requires_action":
                                continue
                            if reason == "budget_reached":
                                chat.exhausted = True
                                yield sse("error", {"text": "This chat reached its spending cap. Start a new chat to keep going."})
                            elif reason != "end_turn":
                                yield sse("error", {"text": "The assistant couldn't finish that answer. Try rephrasing."})
                            finished = True
                            break
                        elif kind == "session.status_terminated":
                            chat.exhausted = True
                            yield sse("error", {"text": "This chat has ended. Start a new one."})
                            finished = True
                            break
                        elif kind == "session.error":
                            log.error("session error session=%s: %s", sid, getattr(event, "error", event))
        except TimeoutError:
            yield sse("error", {"text": "That took too long, so I stopped it. Try a narrower question."})
        except anthropic.APIStatusError as exc:
            (log.error if exc.status_code >= 500 else log.warning)("API error session=%s status=%s", sid, exc.status_code)
            chat.exhausted = exc.status_code in (400, 404)
            yield sse("error", {"text": "The assistant is unavailable right now. Please try again later."})
        finally:
            if not finished:
                try:  # don't leave the session waiting on a tool result nobody will send
                    await client.beta.sessions.events.send(session_id=sid, events=[{"type": "user.interrupt"}])
                except Exception:
                    pass
            chat.last_used = time.monotonic()
    yield sse("done", {"questions_left": 0 if chat.exhausted else
                       min(cfg.QUESTIONS_PER_CHAT - chat.questions, questions_left(ip))})
