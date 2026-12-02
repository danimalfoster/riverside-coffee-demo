"""Start the MCP server over stdio and exercise each tool, the way Claude Desktop would.

Usage:
    .venv\\Scripts\\python mcp_server\\smoke_test.py
"""

import asyncio
import json
import sys
from pathlib import Path

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

SERVER = Path(__file__).with_name("server.py")

CHECKS = [
    ("about_the_data", {}),
    ("list_tables", {}),
    ("describe_table", {"table_name": "agg_daily_location_sales"}),
    ("run_query", {"sql": """
        select l.region,
               sum(a.net_revenue) as net_revenue,
               round(sum(a.net_revenue) / sum(a.completed_orders), 2) as average_ticket
        from agg_daily_location_sales a
        join dim_location l using (location_id)
        group by l.region order by net_revenue desc"""}),
    # These must be refused.
    ("run_query", {"sql": "delete from fct_orders"}),
    ("run_query", {"sql": "select 1; drop table fct_orders"}),
    ("run_query", {"sql": "select * from riverside.raw.customers"}),
]


def show(result) -> str:
    text = " ".join(getattr(c, "text", "") for c in result.content)
    status = "REFUSED" if result.is_error else "ok"
    return f"{status}: {text[:300]}"


async def main() -> None:
    params = StdioServerParameters(command=sys.executable, args=[str(SERVER)])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            print("tools:", ", ".join(t.name for t in tools.tools))
            for name, args in CHECKS:
                result = await session.call_tool(name, args)
                print(f"\n{name} {json.dumps(args)[:80]}\n  {show(result)}")


if __name__ == "__main__":
    asyncio.run(main())
