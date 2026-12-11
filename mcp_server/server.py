"""Read-only MCP server for the Riverside Coffee Co. data in Snowflake.

It gives an AI assistant four tools: list the reporting tables, describe one, read notes about
the business, and run a SELECT query. It signs in as RIVERSIDE_REPORTER, whose role can only
read the MARTS schema, so the database itself enforces read-only access. The checks in this
file are a second layer, not the main one.

Run it over stdio (how Claude Desktop starts it):
    .venv\\Scripts\\python mcp_server\\server.py

Settings come from the environment or the repo's .env file:
    SNOWFLAKE_ACCOUNT, SNOWFLAKE_REPORTER_KEY_PATH
"""

from __future__ import annotations

import datetime as dt
import decimal
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

import snowflake.connector
from cryptography.hazmat.primitives import serialization
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = "MARTS"
DEFAULT_ROWS = 200
MAX_ROWS = 1000
QUERY_TIMEOUT_SECONDS = 30
# Sign in again after this long, well before Snowflake's login (master token) runs out at about
# four hours. Long-running services like the chatbot would otherwise hit "Master token can never
# be renewed".
MAX_CONNECTION_AGE_SECONDS = 3600

log = logging.getLogger("riverside.snowflake")

DATA_NOTES = """\
Riverside Coffee Co. is a made-up Louisville coffee chain. All data is fake.

- 16 stores in three regions: Downtown, East End, and South End.
- Data starts 2025-06-01 and is loaded daily through yesterday.
- Two stores opened during the period: Brownsboro (2025-11-03) and Valley Station (2026-04-13).
  Their sales ramp up over a few months, so compare them on days open, not calendar totals.
- Menu prices went up 6% on 2026-03-01.
- Cold drinks sell more in summer; hot drinks and oatmeal sell more in winter.
- Downtown stores get a bump during Derby week (the week before the first Saturday in May).
- Orders peak in the morning rush and are lighter on weekends at Downtown stores.
- About 0.6% of orders are refunded. Refunded orders have zero revenue and cost.

How to answer common questions:
- Start with agg_daily_location_sales for sales, order counts, and average ticket. It is small
  and already summed by day and store.
- Average ticket = sum(net_revenue) / sum(completed_orders). Never average the average_ticket
  column.
- Use fct_orders for order-level questions (hour of day, channel, loyalty, refunds).
- Use fct_order_items with dim_product for product and category questions.
- Join location_id to dim_location for store names and regions, and dates to dim_date for
  weekday, month, and year.
- Customer names and emails are not available; dim_customer only has ids and loyalty tier.
"""

INSTRUCTIONS = (
    "Read-only access to Riverside Coffee Co. sales data (fake) in Snowflake. Call about_the_data "
    "first, then list_tables and describe_table before writing SQL. Queries must be a single "
    "SELECT against the MARTS schema. Prefer aggregated queries over pulling raw rows.\n\n"
    + DATA_NOTES
)

mcp = MCPServer(name="riverside-coffee", instructions=INSTRUCTIONS)
READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)


# ------------------------------------------------------------------ connection

def _load_env() -> None:
    env_file = REPO_ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


_conn: snowflake.connector.SnowflakeConnection | None = None
_conn_opened = 0.0
_conn_lock = threading.Lock()  # the chatbot runs tools on worker threads


def _expired(conn: snowflake.connector.SnowflakeConnection) -> bool:
    """True if the saved connection is closed, too old, or its login has run out."""
    if conn.is_closed() or time.monotonic() - _conn_opened > MAX_CONNECTION_AGE_SECONDS:
        return True
    check = getattr(conn, "is_expired", None)  # newer connectors can say so directly
    try:
        return bool(check()) if callable(check) else bool(getattr(conn, "expired", False))
    except Exception:
        return True


def _connection() -> snowflake.connector.SnowflakeConnection:
    with _conn_lock:
        if _conn is not None and not _expired(_conn):
            return _conn
        _close_saved()
        return _open()


def _open() -> snowflake.connector.SnowflakeConnection:
    global _conn, _conn_opened
    _load_env()
    # Hosted services pass the key text itself; local runs point at the key file.
    pem = os.environ.get("SNOWFLAKE_REPORTER_PRIVATE_KEY")
    key_bytes = pem.encode() if pem else Path(os.environ["SNOWFLAKE_REPORTER_KEY_PATH"]).expanduser().read_bytes()
    key = serialization.load_pem_private_key(key_bytes, password=None)
    _conn = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ.get("SNOWFLAKE_REPORTER_USER", "RIVERSIDE_REPORTER"),
        private_key=key.private_bytes(
            serialization.Encoding.DER,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
        role="REPORTER",
        warehouse="REPORTING_WH",
        database="RIVERSIDE",
        schema=SCHEMA,
        session_parameters={
            "STATEMENT_TIMEOUT_IN_SECONDS": QUERY_TIMEOUT_SECONDS,
            "QUERY_TAG": os.environ.get("RIVERSIDE_QUERY_TAG", "riverside-mcp"),
        },
    )
    _conn_opened = time.monotonic()
    return _conn


def _plain(value: Any) -> Any:
    """Make Snowflake values JSON friendly."""
    if isinstance(value, decimal.Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (dt.date, dt.datetime, dt.time)):
        return value.isoformat()
    return value


def _close_saved() -> None:
    global _conn
    if _conn is not None:
        try:
            _conn.close()
        except Exception:
            pass
    _conn = None


def _reset_connection() -> None:
    """Drop the saved connection so the next call signs in again."""
    with _conn_lock:
        _close_saved()


# Snowflake's sign-in and session errors (390xxx codes) and the words they use. Different
# connector versions raise these as different exception types, so match on the error itself.
_SIGN_IN_WORDS = re.compile(r"master token|session (no longer exists|has expired)|token (has )?expired|"
                            r"re-?authenticat|can never be renewed|authentication token", re.IGNORECASE)


def _is_sign_in_error(exc: Exception) -> bool:
    if isinstance(exc, (snowflake.connector.errors.ReauthenticationRequest,
                        snowflake.connector.errors.OperationalError)):
        return True
    errno = getattr(exc, "errno", None)
    if isinstance(errno, int) and 390000 <= errno < 391000:
        return True
    return bool(_SIGN_IN_WORDS.search(str(getattr(exc, "msg", None) or exc)))


def _run(sql: str, params: tuple, max_rows: int) -> tuple[list[str], list]:
    cur = _connection().cursor()
    try:
        cur.execute(sql, params)
        columns = [c[0].lower() for c in cur.description]
        return columns, cur.fetchmany(max_rows + 1)
    finally:
        cur.close()


def _fetch(sql: str, params: tuple = (), max_rows: int = MAX_ROWS) -> dict[str, Any]:
    try:
        try:
            columns, rows = _run(sql, params, max_rows)
        except snowflake.connector.errors.Error as exc:
            if not _is_sign_in_error(exc):
                raise
            # A long-running service can outlive its Snowflake login. Sign in again and try once
            # more instead of reporting it as a SQL error.
            log.warning("Snowflake sign-in expired (%s, errno %s): %s. Signing in again.",
                        type(exc).__name__, getattr(exc, "errno", None), exc)
            _reset_connection()
            columns, rows = _run(sql, params, max_rows)
    except snowflake.connector.errors.Error as exc:
        if _is_sign_in_error(exc):
            log.error("Snowflake sign-in failed after a fresh login (%s, errno %s): %s",
                      type(exc).__name__, getattr(exc, "errno", None), exc)
            _reset_connection()
            raise ToolError("Snowflake sign-in failed. Try again in a minute.") from exc
        if not isinstance(exc, snowflake.connector.errors.ProgrammingError):
            log.error("Snowflake error (%s, errno %s): %s", type(exc).__name__, getattr(exc, "errno", None), exc)
            raise
        # SQL mistakes and permission errors go back to the model so it can fix the query.
        raise ToolError(f"Snowflake error: {exc.msg}") from exc
    truncated = len(rows) > max_rows
    rows = rows[:max_rows]
    return {
        "columns": columns,
        "rows": [[_plain(v) for v in row] for row in rows],
        "row_count": len(rows),
        "truncated": truncated,
    }


# ------------------------------------------------------------------ query guard

_BLOCKED = re.compile(
    r"\b(insert|update|delete|merge|truncate|create|alter|drop|grant|revoke|call|execute|"
    r"put|get|copy|use|set|unset|begin|commit|rollback|undrop|remove|list)\b",
    re.IGNORECASE,
)


def _strip_sql(sql: str) -> str:
    """Remove comments and string literals so the keyword check only sees SQL."""
    sql = re.sub(r"--[^\n]*", " ", sql)
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    sql = re.sub(r"'(?:[^']|'')*'", "''", sql)
    return sql


def check_query(sql: str) -> str:
    """Return the query ready to run, or raise ToolError explaining why it isn't allowed."""
    query = sql.strip().rstrip(";").strip()
    if not query:
        raise ToolError("The query is empty.")
    bare = _strip_sql(query)
    if ";" in bare:
        raise ToolError("Send one statement at a time.")
    if not re.match(r"^\s*(select|with)\b", bare, re.IGNORECASE):
        raise ToolError("Only SELECT queries (optionally starting with WITH) are allowed.")
    match = _BLOCKED.search(bare)
    if match:
        raise ToolError(f"'{match.group(0)}' isn't allowed. This server is read-only.")
    return query


# ------------------------------------------------------------------ tools

@mcp.tool(annotations=READ_ONLY)
def about_the_data() -> str:
    """Notes about the business and how to answer common questions. Read this first."""
    return DATA_NOTES


@mcp.tool(annotations=READ_ONLY)
def list_tables() -> dict[str, Any]:
    """List the reporting tables, with a description and row count for each."""
    return _fetch(
        """
        select table_name, comment as description, row_count
        from information_schema.tables
        where table_schema = %s
        order by table_name
        """,
        (SCHEMA,),
    )


@mcp.tool(annotations=READ_ONLY)
def describe_table(table_name: str) -> dict[str, Any]:
    """List a table's columns with their data types and descriptions.

    Args:
        table_name: A table from list_tables, for example agg_daily_location_sales.
    """
    name = table_name.strip().split(".")[-1].upper()
    result = _fetch(
        """
        select column_name, data_type, comment as description
        from information_schema.columns
        where table_schema = %s and table_name = %s
        order by ordinal_position
        """,
        (SCHEMA, name),
    )
    if not result["rows"]:
        raise ToolError(f"No table named {table_name} in {SCHEMA}. Call list_tables to see what exists.")
    return result


@mcp.tool(annotations=READ_ONLY)
def run_query(sql: str, max_rows: int = DEFAULT_ROWS) -> dict[str, Any]:
    """Run one read-only SELECT query against the MARTS schema and return the results.

    Tables can be referenced without a schema (fct_orders) or as marts.fct_orders. Queries time
    out after 30 seconds. Aggregate in SQL instead of pulling many rows.

    Args:
        sql: A single SELECT or WITH ... SELECT statement.
        max_rows: Most rows to return (default 200, up to 1000). truncated is true if there were more.
    """
    query = check_query(sql)
    return _fetch(query, max_rows=max(1, min(int(max_rows), MAX_ROWS)))


if __name__ == "__main__":
    mcp.run()
