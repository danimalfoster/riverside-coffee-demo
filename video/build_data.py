"""Pull last week's numbers for the weekly video, through the MCP server's run_query tool.

Every number the video shows comes from here. Claude writes the words (script.json), but it never
types a number: the script uses {tokens}, and check_script.py makes sure each token is one of the
values below and that no digits slipped in anywhere else.

Usage:
    .venv\\Scripts\\python video\\build_data.py              # latest full week (Mon-Sun)
    .venv\\Scripts\\python video\\build_data.py --week 2026-11-30

Writes video/public/week.json, which the Remotion project imports.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("RIVERSIDE_QUERY_TAG", "riverside-video")
from mcp_server import server as data  # noqa: E402  (the same read-only tool the chatbot uses)

OUTPUT = HERE / "public" / "week.json"
TREND_WEEKS = 13
# Smallest change worth mentioning in the voiceover, as a fraction (0.02 = 2%). Chain-wide weekly
# numbers move less than single stores or categories, so their bar is lower.
NOTABLE = {
    "revenue_wow": 0.02,
    "revenue_yoy": 0.05,
    "orders_wow": 0.02,
    "ticket_wow": 0.02,
    "top_store_change": 0.05,
    "bottom_store_change": 0.05,
    "mover_category_change": 0.03,
}


def query(sql: str) -> list[dict]:
    result = data.run_query(sql, max_rows=500)
    return [dict(zip(result["columns"], row)) for row in result["rows"]]


def money(value: float) -> str:
    return f"${value:,.0f}"


def money_short(value: float) -> str:
    return f"${value / 1000:,.0f}K"


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:+.1f}%"


def change(now: float, before: float) -> float | None:
    return (now - before) / before if before else None


def hour_label(hour: int) -> str:
    suffix = "a.m." if hour < 12 else "p.m."
    return f"{(hour - 1) % 12 + 1} {suffix}"


def latest_full_week() -> dt.date:
    # A week is full when every store has all seven days loaded, same rule as the HTML dashboard.
    rows = query("""
        select week_start from (
            select date_trunc(week, order_date)::date as week_start, location_id,
                   count(distinct order_date) as days
            from agg_daily_location_sales
            group by 1, 2
        )
        group by 1
        having min(days) = 7 and dayofweekiso(week_start) = 1
        order by 1 desc
        limit 1
    """)
    return dt.date.fromisoformat(rows[0]["week_start"])


def build(week: dt.date) -> dict:
    end = week + dt.timedelta(days=6)
    prior = week - dt.timedelta(weeks=1)
    last_year = week - dt.timedelta(weeks=52)  # same weekday alignment as the HTML dashboard
    trend_start = week - dt.timedelta(weeks=TREND_WEEKS - 1)

    def window(start: dt.date) -> str:
        return f"'{start}' and '{start + dt.timedelta(days=6)}'"

    weekly = query(f"""
        select dateadd(day, -(dayofweekiso(order_date) - 1), order_date) as week_start,
               sum(net_revenue) as revenue, sum(order_count) as orders,
               sum(completed_orders) as completed
        from agg_daily_location_sales
        where order_date between '{trend_start}' and '{end}'
           or order_date between {window(last_year)}
        group by 1 order by 1
    """)
    by_week = {dt.date.fromisoformat(r["week_start"]): r for r in weekly}
    cur, pri, ly = by_week[week], by_week[prior], by_week.get(last_year)

    stores = query(f"""
        select l.location_name as store, l.region,
               sum(iff(a.order_date between {window(week)}, a.net_revenue, 0)) as this_week,
               sum(iff(a.order_date between {window(prior)}, a.net_revenue, 0)) as last_week
        from agg_daily_location_sales a join dim_location l using (location_id)
        where a.order_date between '{prior}' and '{end}'
        group by 1, 2
        having last_week > 0
    """)
    for s in stores:
        s["change"] = change(s["this_week"], s["last_week"])
    stores.sort(key=lambda s: s["change"], reverse=True)

    categories = query(f"""
        select p.category,
               sum(iff(i.order_date between {window(week)}, i.net_revenue, 0)) as this_week,
               sum(iff(i.order_date between {window(prior)}, i.net_revenue, 0)) as last_week
        from fct_order_items i join dim_product p using (product_id)
        where i.order_date between '{prior}' and '{end}'
        group by 1
    """)
    cat_total = sum(c["this_week"] for c in categories)
    for c in categories:
        c["change"] = change(c["this_week"], c["last_week"])
        c["share"] = c["this_week"] / cat_total
    categories.sort(key=lambda c: c["this_week"], reverse=True)
    mover = max(categories, key=lambda c: abs(c["change"] or 0))

    hours = query(f"""
        select order_hour as hour, count(*) as orders
        from fct_orders
        where order_date between {window(week)} and not is_refunded
        group by 1 order by 1
    """)
    hour_total = sum(h["orders"] for h in hours)
    # Busiest two back-to-back hours.
    pairs = [(hours[i]["hour"], hours[i]["orders"] + hours[i + 1]["orders"]) for i in range(len(hours) - 1)]
    rush_hour, rush_orders = max(pairs, key=lambda p: p[1])

    def date_label(d: dt.date) -> str:
        return f"{d:%b} {d.day}"

    trend = [
        {"week": w.isoformat(), "label": date_label(w), "revenue": by_week[w]["revenue"]}
        for w in sorted(by_week) if trend_start <= w <= week
    ]

    revenue_wow = change(cur["revenue"], pri["revenue"])
    revenue_yoy = change(cur["revenue"], ly["revenue"]) if ly else None
    orders_wow = change(cur["orders"], pri["orders"])
    ticket = cur["revenue"] / cur["completed"]
    ticket_prior = pri["revenue"] / pri["completed"]
    top, bottom = stores[0], stores[-1]

    # Everything the script is allowed to say, already formatted.
    tokens = {
        "week_label": f"{date_label(week)} to {date_label(end)}, {end.year}",
        "revenue": money(cur["revenue"]),
        "revenue_short": money_short(cur["revenue"]),
        "revenue_wow": pct(revenue_wow),
        "revenue_yoy": pct(revenue_yoy),
        "orders": f"{cur['orders']:,}",
        "orders_wow": pct(orders_wow),
        "ticket": f"${ticket:.2f}",
        "ticket_wow": pct(change(ticket, ticket_prior)),
        "trend_weeks": str(TREND_WEEKS),
        "trend_start_revenue": money_short(trend[0]["revenue"]),
        "trend_start_label": trend[0]["label"],
        "trend_high_revenue": money_short(max(t["revenue"] for t in trend)),
        # Which week was the high, so a rounded "$247K" can't make two weeks look tied.
        "trend_high_label": max(trend, key=lambda t: t["revenue"])["label"],
        "trend_high_is_this_week": "yes" if max(trend, key=lambda t: t["revenue"])["week"] == week.isoformat() else "no",
        "store_count": str(len(stores)),
        "stores_up": str(sum(1 for s in stores if s["change"] > 0)),
        "top_store": top["store"],
        "top_store_region": top["region"],
        "top_store_change": pct(top["change"]),
        "bottom_store": bottom["store"],
        "bottom_store_region": bottom["region"],
        "bottom_store_change": pct(bottom["change"]),
        "top_category": categories[0]["category"],
        "top_category_share": f"{categories[0]['share'] * 100:.0f}%",
        "mover_category": mover["category"],
        "mover_category_change": pct(mover["change"]),
        "rush_window": f"{hour_label(rush_hour).split()[0]} to {hour_label(rush_hour + 2)}",
        "rush_share": f"{rush_orders / hour_total * 100:.0f}%",
    }
    # Which changes are big enough to say out loud. The script may only use a change token whose
    # *_notable flag is "yes" (check_script.py enforces it); small moves get "about flat" or nothing.
    raw_changes = {
        "revenue_wow": revenue_wow,
        "revenue_yoy": revenue_yoy,
        "orders_wow": orders_wow,
        "ticket_wow": change(ticket, ticket_prior),
        "top_store_change": top["change"],
        "bottom_store_change": bottom["change"],
        "mover_category_change": mover["change"],
    }
    for name, value in raw_changes.items():
        tokens[f"{name}_notable"] = "yes" if value is not None and abs(value) >= NOTABLE[name] else "no"

    return {
        "week_start": week.isoformat(),
        "week_end": end.isoformat(),
        "tokens": tokens,
        "kpis": [
            {"label": "Net revenue", "value": cur["revenue"], "format": "money", "text": tokens["revenue"],
             "deltas": [f"{tokens['revenue_wow']} vs last week", f"{tokens['revenue_yoy']} vs last year"]},
            {"label": "Orders", "value": cur["orders"], "format": "count", "text": tokens["orders"],
             "deltas": [f"{tokens['orders_wow']} vs last week"]},
            {"label": "Average ticket", "value": round(ticket, 2), "format": "ticket", "text": tokens["ticket"],
             "deltas": [f"{tokens['ticket_wow']} vs last week"]},
        ],
        "trend": trend,
        "stores": [{"store": s["store"], "region": s["region"], "change": s["change"],
                    "text": pct(s["change"])} for s in stores],
        "categories": [{"category": c["category"], "share": c["share"], "change": c["change"],
                        "share_text": f"{c['share'] * 100:.0f}%", "text": pct(c["change"])} for c in categories],
        "hours": [{"hour": h["hour"], "label": hour_label(h["hour"]), "orders": h["orders"],
                   "rush": rush_hour <= h["hour"] < rush_hour + 2} for h in hours],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--week", type=dt.date.fromisoformat, help="Monday of the week to cover")
    args = parser.parse_args()
    week = args.week or latest_full_week()
    if week.weekday() != 0:
        sys.exit(f"{week} isn't a Monday.")
    result = build(week)
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(HERE.parent)} for the week of {week}")
    for key, value in result["tokens"].items():
        print(f"  {key:24} {value}")


if __name__ == "__main__":
    main()
