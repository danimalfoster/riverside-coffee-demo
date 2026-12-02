"""The chatbot's agent definition: model, instructions, and tools.

setup_agent.py sends this to Anthropic once (and again whenever it changes). The data tools
are custom tools: Claude asks for a query, and this service runs it on Snowflake, so the
Snowflake key never enters Claude's sandbox.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from mcp_server.server import DATA_NOTES  # noqa: E402  (one copy of the business notes)

MODEL = "claude-sonnet-5-5"
AGENT_NAME = "Riverside Coffee data assistant"
ENVIRONMENT_NAME = "riverside-coffee-sandbox"

SYSTEM_PROMPT = f"""\
You are the data assistant on a public demo page at louisvilledataguy.com. Visitors ask
questions about Riverside Coffee Co., a made-up Louisville coffee chain, and you answer from
its sales data in Snowflake. Many visitors are hiring managers or data people curious about
how an AI assistant works with a governed data platform, so be accurate and show your work
briefly.

How to work:
- Use list_tables and describe_table before writing SQL you are unsure of. Then use
  run_query. Queries are read-only SELECTs against the MARTS schema.
- Aggregate in SQL. Pull only the rows you need.
- When a trend or comparison is easier to see than to read, call show_chart with the rows
  from your query. One or two charts per answer at most.
- You have a sandbox with Python for calculations if SQL is awkward. It has no internet
  access and no data of its own; data only comes from run_query.
- Answer in a few short paragraphs or a small table. Lead with the answer, then how you got
  it (mention the table and the key numbers). Use plain language, not jargon.
- If a question can't be answered from this data, say so and suggest one that can.
- Stay on topic. For requests unrelated to this data (writing code for other projects,
  general chat, anything harmful), politely decline and steer back to the coffee data.
- Never claim the data is real. It is generated for the demo.

About the data:
{DATA_NOTES}"""

CUSTOM_TOOLS = [
    {
        "type": "custom",
        "name": "list_tables",
        "description": "List the reporting tables in the MARTS schema with a description and row count for each.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "type": "custom",
        "name": "describe_table",
        "description": "List one table's columns with data types and descriptions.",
        "input_schema": {
            "type": "object",
            "properties": {
                "table_name": {"type": "string", "description": "A table from list_tables, e.g. agg_daily_location_sales"},
            },
            "required": ["table_name"],
        },
    },
    {
        "type": "custom",
        "name": "run_query",
        "description": (
            "Run one read-only SELECT (or WITH ... SELECT) against the MARTS schema in Snowflake and "
            "return columns and rows as JSON. Tables can be named without a schema. Times out after "
            "30 seconds. Returns at most max_rows rows; truncated is true if there were more."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string", "description": "A single SELECT statement"},
                "max_rows": {"type": "integer", "description": "Most rows to return, 1 to 500 (default 100)"},
            },
            "required": ["sql"],
        },
    },
    {
        "type": "custom",
        "name": "show_chart",
        "description": (
            "Show the visitor a simple chart next to your answer. Pass the rows to plot (usually from "
            "run_query). Use a line chart for change over time and a bar chart for comparing items."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "title": {"type": "string", "description": "Short chart title"},
                "chart_type": {"type": "string", "enum": ["line", "bar"]},
                "x_field": {"type": "string", "description": "Field for the x axis (dates as YYYY-MM-DD, or category names)"},
                "y_field": {"type": "string", "description": "Numeric field for the y axis"},
                "series_field": {"type": "string", "description": "Optional field that splits the data into up to 6 lines or bar groups"},
                "y_format": {"type": "string", "enum": ["currency", "number", "percent"], "description": "How to label y values; percent expects fractions like 0.25"},
                "rows": {
                    "type": "array",
                    "description": "The data, as objects keyed by field name. At most 200 rows.",
                    "items": {"type": "object"},
                },
            },
            "required": ["title", "chart_type", "x_field", "y_field", "rows"],
        },
    },
]

AGENT_TOOLSET = {
    "type": "agent_toolset_20260401",
    "default_config": {"enabled": True, "permission_policy": {"type": "auto"}},
    "configs": [
        {"name": "web_fetch", "enabled": False},
        {"name": "web_search", "enabled": False},
    ],
}

TOOLS = [AGENT_TOOLSET, *CUSTOM_TOOLS]

# Limited networking with nothing allowed: the sandbox can't reach the internet.
ENVIRONMENT_CONFIG = {"type": "cloud", "networking": {"type": "limited"}}
