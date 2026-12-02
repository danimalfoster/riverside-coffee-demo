"""Build the weekly sales report as one self-contained HTML file.

Pulls from the dbt marts through the read-only REPORTER role, works out the week-over-week and
year-over-year changes, writes plain-English highlights, and renders reports/template.html.
No JavaScript and no outside files: the charts are inline SVG, so the page can be emailed,
hosted anywhere, or opened from disk.

Usage:
    .venv\\Scripts\\python reports\\build_report.py              # latest full week (Mon-Sun)
    .venv\\Scripts\\python reports\\build_report.py --week 2026-11-16
"""

from __future__ import annotations

import argparse
import datetime as dt
import decimal
import os
from pathlib import Path

import pandas as pd
import snowflake.connector
from cryptography.hazmat.primitives import serialization
from jinja2 import Environment, FileSystemLoader, select_autoescape

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent
OUTPUT = HERE / "output"
TREND_WEEKS = 13


# ------------------------------------------------------------------ data

def _load_env() -> None:
    env_file = REPO_ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())


def connect() -> snowflake.connector.SnowflakeConnection:
    _load_env()
    key = serialization.load_pem_private_key(
        Path(os.environ["SNOWFLAKE_REPORTER_KEY_PATH"]).expanduser().read_bytes(), password=None)
    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user="RIVERSIDE_REPORTER",
        private_key=key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()),
        role="REPORTER", warehouse="REPORTING_WH", database="RIVERSIDE", schema="MARTS",
        session_parameters={"QUERY_TAG": "riverside-html-report", "WEEK_START": 1},
    )


def fetch(conn, sql: str, params=()) -> pd.DataFrame:
    cur = conn.cursor()
    try:
        cur.execute(sql, params)
        df = pd.DataFrame(cur.fetchall(), columns=[c[0].lower() for c in cur.description])
    finally:
        cur.close()
    for col in df.columns:
        if len(df) and isinstance(df[col].iloc[0], decimal.Decimal):
            df[col] = df[col].astype(float)
    return df


def load(conn) -> tuple[pd.DataFrame, pd.DataFrame]:
    weekly = fetch(conn, """
        select date_trunc(week, a.order_date)::date as week_start,
               l.location_name, l.region, l.opened_date,
               count(distinct a.order_date)  as days,
               sum(a.order_count)            as orders,
               sum(a.completed_orders)       as completed,
               sum(a.net_revenue)            as revenue,
               sum(a.gross_profit)           as gross_profit
        from agg_daily_location_sales a
        join dim_location l using (location_id)
        group by 1, 2, 3, 4
    """)
    categories = fetch(conn, """
        select date_trunc(week, i.order_date)::date as week_start, p.category,
               sum(i.net_revenue) as revenue
        from fct_order_items i
        join dim_product p using (product_id)
        where i.order_date >= dateadd(week, -60, current_date)
        group by 1, 2
    """)
    for df in (weekly, categories):
        df["week_start"] = pd.to_datetime(df["week_start"]).dt.date
    weekly["opened_date"] = pd.to_datetime(weekly["opened_date"]).dt.date
    return weekly, categories


# ------------------------------------------------------------------ numbers

def change(now: float, before: float | None) -> float | None:
    if before is None or pd.isna(before) or before == 0:
        return None
    return (now - before) / before


def totals(df: pd.DataFrame) -> dict:
    revenue = df["revenue"].sum()
    return {
        "revenue": revenue,
        "orders": df["orders"].sum(),
        "ticket": revenue / df["completed"].sum() if df["completed"].sum() else 0,
        "margin": df["gross_profit"].sum() / revenue if revenue else 0,
    }


def build(weekly: pd.DataFrame, categories: pd.DataFrame, week: dt.date) -> dict:
    prior = week - dt.timedelta(weeks=1)
    last_year = week - dt.timedelta(weeks=52)  # same weekday alignment
    full = weekly[weekly["days"] == 7]
    by_week = {w: g for w, g in weekly.groupby("week_start")}
    if week not in by_week or by_week[week]["days"].min() < 7:
        raise SystemExit(f"No full week of data starting {week}.")

    cur, pri = totals(by_week[week]), totals(by_week.get(prior, weekly.iloc[0:0]))
    ly = totals(by_week[last_year]) if last_year in by_week else None
    kpis = [
        {"label": "Net revenue", "value": f"${cur['revenue']:,.0f}",
         "wow": change(cur["revenue"], pri["revenue"]), "yoy": change(cur["revenue"], ly and ly["revenue"])},
        {"label": "Orders", "value": f"{cur['orders']:,.0f}",
         "wow": change(cur["orders"], pri["orders"]), "yoy": change(cur["orders"], ly and ly["orders"])},
        {"label": "Average ticket", "value": f"${cur['ticket']:.2f}",
         "wow": change(cur["ticket"], pri["ticket"]), "yoy": change(cur["ticket"], ly and ly["ticket"])},
        {"label": "Gross margin", "value": f"{cur['margin']:.1%}",
         "wow_pts": (cur["margin"] - pri["margin"]) * 100,
         "yoy_pts": (cur["margin"] - ly["margin"]) * 100 if ly else None},
    ]

    # Trend: company revenue for the last 13 full weeks.
    trend_weeks = sorted(w for w in full["week_start"].unique() if w <= week)[-TREND_WEEKS:]
    trend = [{"week": w, "revenue": by_week[w]["revenue"].sum(), "current": w == week} for w in trend_weeks]

    # Regions and stores.
    def table(key: str) -> list[dict]:
        rows = []
        this = by_week[week].groupby(key)
        before = by_week.get(prior, weekly.iloc[0:0]).groupby(key)["revenue"].sum()
        a_year = by_week[last_year].groupby(key)["revenue"].sum() if last_year in by_week else pd.Series(dtype=float)
        for name, g in this:
            t = totals(g)
            rows.append({
                "name": name,
                "region": g["region"].iloc[0],
                "opened": g["opened_date"].iloc[0],
                "revenue": t["revenue"], "orders": t["orders"], "ticket": t["ticket"],
                "wow": change(t["revenue"], before.get(name)),
                "yoy": change(t["revenue"], a_year.get(name)),
            })
        return sorted(rows, key=lambda r: r["revenue"], reverse=True)

    regions, stores = table("region"), table("location_name")

    # Categories: share this week and change from last week.
    cat_now = categories[categories["week_start"] == week].set_index("category")["revenue"]
    cat_before = categories[categories["week_start"] == prior].set_index("category")["revenue"]
    cats = [{"name": c, "revenue": v, "share": v / cat_now.sum(), "wow": change(v, cat_before.get(c))}
            for c, v in cat_now.sort_values(ascending=False).items()]

    return {
        "week": week, "week_end": week + dt.timedelta(days=6), "prior": prior, "last_year": last_year,
        "has_ly": ly is not None, "kpis": kpis, "trend": trend, "trend_svg": bar_chart(trend),
        "regions": regions, "stores": stores, "categories": cats,
        "highlights": highlights(cur, pri, ly, stores, cats, week),
    }


def pct(value: float | None) -> str:
    return "n/a" if value is None else f"{value:+.1%}"


def highlights(cur, pri, ly, stores, cats, week) -> list[str]:
    notes = []
    wow = change(cur["revenue"], pri["revenue"])
    line = f"Net revenue was ${cur['revenue']:,.0f}, {pct(wow)} from the week before"
    if ly:
        line += f" and {pct(change(cur['revenue'], ly['revenue']))} from the same week last year"
    notes.append(line + ".")

    comparable = [s for s in stores if s["wow"] is not None]
    if comparable:
        up = max(comparable, key=lambda s: s["wow"])
        down = min(comparable, key=lambda s: s["wow"])
        notes.append(f"{up['name']} had the strongest week-over-week change ({pct(up['wow'])}); "
                     f"{down['name']} had the weakest ({pct(down['wow'])}).")

    new = [s for s in stores if (week - s["opened"]).days < 365]
    for s in new:
        weeks_open = (week - s["opened"]).days // 7 + 1
        notes.append(f"{s['name']} is in week {weeks_open} since opening, with ${s['revenue']:,.0f} "
                     f"in net revenue this week ({pct(s['wow'])}).")

    movers = [c for c in cats if c["wow"] is not None]
    if movers:
        top = max(movers, key=lambda c: abs(c["wow"]))
        notes.append(f"{top['name']} had the biggest category swing at {pct(top['wow'])} "
                     f"and made up {top['share']:.0%} of revenue.")
    nov_first = dt.date(week.year, 11, 1)
    thanksgiving = nov_first + dt.timedelta(days=(3 - nov_first.weekday()) % 7 + 21)
    if week <= thanksgiving <= week + dt.timedelta(days=6):
        notes.append("This was Thanksgiving week, so compare it with care.")
    return notes


# ------------------------------------------------------------------ chart

def bar_chart(trend: list[dict]) -> str:
    """Inline SVG bar chart of weekly revenue. The current week is the darker bar."""
    width, height, left, bottom, top = 640, 230, 66, 34, 26
    plot_w, plot_h = width - left - 8, height - bottom - top
    peak = max(t["revenue"] for t in trend)
    step = 50_000 if peak > 150_000 else 25_000
    y_max = (int(peak // step) + 1) * step
    slot = plot_w / len(trend)
    bar_w = slot * 0.62
    parts = [f'<svg viewBox="0 0 {width} {height}" role="img" aria-labelledby="trend-title" class="chart">',
             '<title id="trend-title">Net revenue by week, last 13 weeks</title>']
    for tick in range(0, y_max + 1, step):
        y = top + plot_h - tick / y_max * plot_h
        parts.append(f'<line x1="{left}" x2="{width - 8}" y1="{y:.1f}" y2="{y:.1f}" class="grid"/>')
        parts.append(f'<text x="{left - 8}" y="{y + 4:.1f}" class="axis" text-anchor="end">${tick / 1000:,.0f}K</text>')
    for i, t in enumerate(trend):
        h = t["revenue"] / y_max * plot_h
        x = left + i * slot + (slot - bar_w) / 2
        y = top + plot_h - h
        r = min(4, bar_w / 2)
        cls = "bar current" if t["current"] else "bar"
        # Rounded top, square base.
        path = (f"M{x:.1f},{top + plot_h:.1f} V{y + r:.1f} Q{x:.1f},{y:.1f} {x + r:.1f},{y:.1f} "
                f"H{x + bar_w - r:.1f} Q{x + bar_w:.1f},{y:.1f} {x + bar_w:.1f},{y + r:.1f} V{top + plot_h:.1f} Z")
        label = f"Week of {t['week']:%b} {t['week'].day}: ${t['revenue']:,.0f}"
        parts.append(f'<path d="{path}" class="{cls}"><title>{label}</title></path>')
        if i % 2 == (len(trend) - 1) % 2:  # every other week, always including the latest
            parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{height - 8}" class="axis" '
                         f'text-anchor="middle">{t["week"]:%b} {t["week"].day}</text>')
        if t["current"]:
            parts.append(f'<text x="{x + bar_w / 2:.1f}" y="{y - 6:.1f}" class="value" '
                         f'text-anchor="middle">${t["revenue"] / 1000:,.0f}K</text>')
    parts.append("</svg>")
    return "\n".join(parts)


# ------------------------------------------------------------------ render

def render(context: dict) -> str:
    env = Environment(loader=FileSystemLoader(HERE), autoescape=select_autoescape(["html"]))
    env.filters["pct"] = pct
    env.filters["money"] = lambda v: f"${v:,.0f}"
    env.filters["day"] = lambda d: f"{d:%b} {d.day}, {d.year}"
    env.filters["short"] = lambda d: f"{d:%b} {d.day}"
    env.filters["tone"] = lambda v: "" if v is None else ("up" if v > 0.0005 else "down" if v < -0.0005 else "")
    return env.get_template("template.html").render(**context)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--week", type=dt.date.fromisoformat, help="Monday of the week to report on")
    args = parser.parse_args()

    conn = connect()
    try:
        weekly, categories = load(conn)
    finally:
        conn.close()

    full_weeks = sorted(weekly.groupby("week_start")["days"].min().loc[lambda s: s == 7].index)
    week = args.week or full_weeks[-1]
    context = build(weekly, categories, week)
    context["generated"] = dt.datetime.now().strftime("%b %d, %Y at %I:%M %p").replace(" 0", " ")

    OUTPUT.mkdir(exist_ok=True)
    html = render(context)
    dated = OUTPUT / f"weekly-report-{week}.html"
    dated.write_text(html, encoding="utf-8")
    (OUTPUT / "weekly-report-latest.html").write_text(html, encoding="utf-8")
    print(f"Wrote {dated}")


if __name__ == "__main__":
    main()
