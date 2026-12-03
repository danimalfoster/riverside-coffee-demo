"""Read-only Snowflake access for the web app.

Signs in as RIVERSIDE_REPORTER (REPORTER role, MARTS schema only). Settings come from
Streamlit secrets when hosted, or from the environment / the repo's .env file locally:

    SNOWFLAKE_ACCOUNT
    SNOWFLAKE_REPORTER_KEY_PATH   path to the private key file (local)
    SNOWFLAKE_REPORTER_PRIVATE_KEY  the private key text itself (hosted, as a secret)
"""

from __future__ import annotations

import decimal
import os
import re
from pathlib import Path

import pandas as pd
import snowflake.connector
import streamlit as st
from cryptography.hazmat.primitives import serialization

REPO_ROOT = Path(__file__).resolve().parent.parent


def _setting(name: str) -> str | None:
    try:
        if name in st.secrets:
            return str(st.secrets[name])
    except Exception:  # no secrets file locally
        pass
    if name not in os.environ:
        env_file = REPO_ROOT / ".env"
        if env_file.exists():
            for line in env_file.read_text().splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    key, value = line.split("=", 1)
                    os.environ.setdefault(key.strip(), value.strip())
    return os.environ.get(name)


class SetupError(Exception):
    """A settings problem with a message that's safe to show on the page (never the key itself)."""


def _clean_pem(text: str) -> bytes:
    """Rebuild a PEM key from pasted text.

    Pasting into a secrets box can lose the line breaks, add indentation, or turn them into
    literal backslash-n. The key is the same base64 either way, so take what's between the BEGIN
    and END lines, drop all whitespace, and lay it out again in 64-character lines.
    """
    text = text.replace("\\n", "\n")
    match = re.search(r"-----BEGIN ([A-Z ]+)-----(.*?)-----END \1-----", text, re.DOTALL)
    if not match:
        raise SetupError(
            "SNOWFLAKE_REPORTER_PRIVATE_KEY doesn't look like a private key. It should start with "
            "-----BEGIN PRIVATE KEY----- and end with -----END PRIVATE KEY-----."
        )
    label, body = match.group(1), re.sub(r"\s+", "", match.group(2))
    lines = [body[i : i + 64] for i in range(0, len(body), 64)]
    return (f"-----BEGIN {label}-----\n" + "\n".join(lines) + f"\n-----END {label}-----\n").encode()


def _private_key() -> bytes:
    pem = _setting("SNOWFLAKE_REPORTER_PRIVATE_KEY")
    if pem:
        data = _clean_pem(pem)
    else:
        path = _setting("SNOWFLAKE_REPORTER_KEY_PATH")
        if not path:
            raise SetupError(
                "SNOWFLAKE_REPORTER_PRIVATE_KEY isn't set. Add it in the app's secrets "
                "(or set SNOWFLAKE_REPORTER_KEY_PATH when running locally)."
            )
        data = Path(path).expanduser().read_bytes()
    try:
        key = serialization.load_pem_private_key(data, password=None)
    except (ValueError, TypeError) as exc:
        raise SetupError(
            "SNOWFLAKE_REPORTER_PRIVATE_KEY couldn't be read as a private key. Copy the whole "
            "riverside_reporter.p8 file again, including the BEGIN and END lines."
        ) from exc
    return key.private_bytes(
        serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )


@st.cache_resource(show_spinner=False)
def connection() -> snowflake.connector.SnowflakeConnection:
    try:
        private_key = _private_key()
        if not _setting("SNOWFLAKE_ACCOUNT"):
            raise SetupError("SNOWFLAKE_ACCOUNT isn't set. Add it in the app's secrets.")
    except SetupError as exc:
        # Streamlit hides uncaught error messages on hosted apps, so show this one directly.
        st.error(str(exc))
        st.stop()
    return snowflake.connector.connect(
        account=_setting("SNOWFLAKE_ACCOUNT"),
        user="RIVERSIDE_REPORTER",
        private_key=private_key,
        role="REPORTER",
        warehouse="REPORTING_WH",
        database="RIVERSIDE",
        schema="MARTS",
        client_session_keep_alive=True,
        session_parameters={"STATEMENT_TIMEOUT_IN_SECONDS": 60, "QUERY_TAG": "riverside-web-app"},
    )


def query(sql: str, params: tuple | list = ()) -> pd.DataFrame:
    """Run a SELECT and return a DataFrame with lowercase columns and plain numbers."""
    conn = connection()
    if conn.is_closed():
        connection.clear()
        conn = connection()
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        columns = [c[0].lower() for c in cur.description]
        rows = cur.fetchall()
    finally:
        cur.close()
    df = pd.DataFrame(rows, columns=columns)
    for col in df.columns:
        if len(df) and isinstance(df[col].iloc[0], decimal.Decimal):
            df[col] = df[col].astype(float)
    return df


def placeholders(values: list) -> str:
    """'%s, %s, %s' for a SQL IN list."""
    return ", ".join(["%s"] * len(values))
