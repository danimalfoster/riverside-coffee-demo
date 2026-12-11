"""Run the agent's custom tool calls. Data tools reuse the MCP server's read-only code."""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("RIVERSIDE_QUERY_TAG", "riverside-chat")
from mcp_server import server as data  # noqa: E402
from mcp.server.mcpserver.exceptions import ToolError  # noqa: E402

log = logging.getLogger("riverside.tools")

MAX_QUERY_ROWS = 500
MAX_CHART_ROWS = 200
MAX_SERIES = 6


class ToolResult:
    def __init__(self, text: str, is_error: bool = False, chart: dict | None = None):
        self.text, self.is_error, self.chart = text, is_error, chart


def _json(value: Any) -> str:
    return json.dumps(value, default=str, separators=(",", ":"))


def _chart(args: dict) -> ToolResult:
    rows = args.get("rows") or []
    x, y, series = args.get("x_field"), args.get("y_field"), args.get("series_field") or None
    if not isinstance(rows, list) or not rows:
        return ToolResult("rows is empty; pass the data to plot.", is_error=True)
    if len(rows) > MAX_CHART_ROWS:
        return ToolResult(f"Too many rows ({len(rows)}); aggregate to {MAX_CHART_ROWS} or fewer.", is_error=True)
    clean = []
    for row in rows:
        if not isinstance(row, dict) or x not in row or y not in row:
            return ToolResult(f"Every row needs '{x}' and '{y}'.", is_error=True)
        try:
            value = float(row[y])
        except (TypeError, ValueError):
            return ToolResult(f"'{y}' must be numeric.", is_error=True)
        item = {"x": str(row[x]), "y": value}
        if series:
            item["series"] = str(row.get(series, ""))
        clean.append(item)
    if series and len({r["series"] for r in clean}) > MAX_SERIES:
        return ToolResult(f"Use at most {MAX_SERIES} series; group the rest as 'Other'.", is_error=True)
    chart = {
        "title": str(args.get("title", ""))[:120],
        "type": "line" if args.get("chart_type") == "line" else "bar",
        "x_label": x, "y_label": y,
        "y_format": args.get("y_format") if args.get("y_format") in ("currency", "number", "percent") else "number",
        "has_series": bool(series),
        "rows": clean,
    }
    return ToolResult("The chart is now showing to the visitor.", chart=chart)


def run_tool(name: str, args: dict) -> ToolResult:
    """Execute one tool call. Never raises; errors go back to the model as text."""
    try:
        if name == "list_tables":
            return ToolResult(_json(data.list_tables()))
        if name == "describe_table":
            return ToolResult(_json(data.describe_table(str(args.get("table_name", "")))))
        if name == "run_query":
            max_rows = max(1, min(int(args.get("max_rows") or 100), MAX_QUERY_ROWS))
            return ToolResult(_json(data.run_query(str(args.get("sql", "")), max_rows=max_rows)))
        if name == "show_chart":
            return _chart(args)
        return ToolResult(f"Unknown tool: {name}", is_error=True)
    except ToolError as exc:
        if "sign-in failed" in str(exc):
            log.error("Tool %s: %s", name, exc)
        return ToolResult(str(exc), is_error=True)
    except Exception as exc:  # keep the chat alive; the model can retry or explain
        log.exception("Tool %s crashed", name)
        return ToolResult(f"The tool failed: {type(exc).__name__}. Try a simpler query.", is_error=True)


def warm_up() -> None:
    """Open the Snowflake connection ahead of the first question."""
    data.list_tables()

