"""Riverside Coffee Co. sales dashboard (Streamlit).

Reads the dbt marts in Snowflake through the read-only REPORTER role. All data is fake.

Run locally:
    .venv\\Scripts\\streamlit run app\\streamlit_app.py
"""

from __future__ import annotations

import datetime as dt

import altair as alt
import pandas as pd
import streamlit as st

from db import placeholders, query

st.set_page_config(page_title="Riverside Coffee Co.", page_icon="☕", layout="wide")

PRICE_INCREASE = pd.Timestamp("2026-03-01")
REGIONS = ["Downtown", "East End", "South End"]

# Categorical slots 1-3 (validated as a set in both modes), fixed per region so a filter never
# repaints a region. Six product categories use slots 1-6 on their own chart, with a legend.
PALETTE = {
    "light": ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300"],
    "dark": ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#0ca30c"],
}
CATEGORIES = ["Brewed Coffee", "Espresso", "Cold Drinks", "Tea", "Bakery", "Breakfast"]


def theme_mode() -> str:
    try:
        return "dark" if st.context.theme.type == "dark" else "light"
    except Exception:
        return "light"


COLORS = PALETTE[theme_mode()]
REGION_SCALE = alt.Scale(domain=REGIONS, range=COLORS[:3])
CATEGORY_SCALE = alt.Scale(domain=CATEGORIES, range=COLORS[:6])
MUTED = "#8a8984"


# ------------------------------------------------------------------ data

@st.cache_data(ttl=3600, show_spinner="Loading daily sales from Snowflake...")
def load_daily() -> pd.DataFrame:
    df = query(
        """
        select a.order_date, a.location_id, l.location_name, l.region, l.opened_date,
               a.order_count, a.completed_orders, a.refunded_orders, a.loyalty_orders,
               a.items_sold, a.net_revenue, a.gross_profit
        from agg_daily_location_sales a
        join dim_location l using (location_id)
        """
    )
    df["order_date"] = pd.to_datetime(df["order_date"])
    df["opened_date"] = pd.to_datetime(df["opened_date"])
    return df


@st.cache_data(ttl=3600, show_spinner="Loading product sales...")
def load_categories(start: dt.date, end: dt.date, regions: tuple[str, ...]) -> pd.DataFrame:
    df = query(
        f"""
        select date_trunc(month, i.order_date)::date as month_start, p.category,
               sum(i.net_revenue) as net_revenue
        from fct_order_items i
        join dim_product p using (product_id)
        join dim_location l using (location_id)
        where i.order_date between %s and %s and l.region in ({placeholders(regions)})
        group by 1, 2
        """,
        [start, end, *regions],
    )
    df["month_start"] = pd.to_datetime(df["month_start"])
    return df


@st.cache_data(ttl=3600, show_spinner="Loading product sales...")
def load_products(start: dt.date, end: dt.date, regions: tuple[str, ...]) -> pd.DataFrame:
    return query(
        f"""
        select p.product_name, p.category,
               sum(i.quantity) as units_sold,
               sum(i.net_revenue) as net_revenue,
               sum(i.net_revenue - i.cost_of_goods) as gross_profit
        from fct_order_items i
        join dim_product p using (product_id)
        join dim_location l using (location_id)
        where i.order_date between %s and %s and l.region in ({placeholders(regions)})
        group by 1, 2
        order by net_revenue desc
        """,
        [start, end, *regions],
    )


@st.cache_data(ttl=3600, show_spinner="Loading order times...")
def load_hours(start: dt.date, end: dt.date, regions: tuple[str, ...]) -> pd.DataFrame:
    return query(
        f"""
        select dayofweekiso(o.order_date) as day_of_week, dayname(o.order_date) as day_name,
               o.order_hour, count(*) as orders,
               count(distinct o.order_date || '-' || o.location_id) as store_days
        from fct_orders o
        join dim_location l using (location_id)
        where o.order_date between %s and %s and l.region in ({placeholders(regions)})
        group by 1, 2, 3
        """,
        [start, end, *regions],
    )


# ------------------------------------------------------------------ helpers

def money(value: float) -> str:
    if abs(value) >= 1_000_000:
        return f"${value / 1_000_000:,.2f}M"
    if abs(value) >= 10_000:
        return f"${value / 1_000:,.0f}K"
    return f"${value:,.2f}"


def summarize(df: pd.DataFrame) -> dict[str, float]:
    revenue = df["net_revenue"].sum()
    completed = df["completed_orders"].sum()
    return {
        "revenue": revenue,
        "orders": df["order_count"].sum(),
        "ticket": revenue / completed if completed else 0.0,
        "margin": df["gross_profit"].sum() / revenue if revenue else 0.0,
        "loyalty": df["loyalty_orders"].sum() / df["order_count"].sum() if len(df) else 0.0,
    }


def pct_change(now: float, before: float) -> str | None:
    if not before:
        return None
    return f"{(now - before) / before:+.1%}"


# ------------------------------------------------------------------ page

daily = load_daily()
last_day = daily["order_date"].max().date()
first_day = daily["order_date"].min().date()

st.title("Riverside Coffee Co.")
st.caption(
    "A made-up Louisville coffee chain with 16 stores. **All data is fake.** Built with Snowflake, "
    "dbt, and Streamlit, reading through a read-only role. "
    f"Data through {last_day:%B} {last_day.day}, {last_day.year}."
)

filters = st.columns([3, 3])
with filters[0]:
    period = st.segmented_control(
        "Date range",
        ["Last 30 days", "Last 90 days", "Year to date", "Last 12 months", "All time"],
        default="Last 90 days",
    ) or "Last 90 days"
with filters[1]:
    regions = st.pills("Regions", REGIONS, selection_mode="multi", default=REGIONS) or REGIONS

if period == "Last 30 days":
    start = last_day - dt.timedelta(days=29)
elif period == "Last 90 days":
    start = last_day - dt.timedelta(days=89)
elif period == "Year to date":
    start = dt.date(last_day.year, 1, 1)
elif period == "Last 12 months":
    start = last_day - dt.timedelta(days=364)
else:
    start = first_day
start = max(start, first_day)
end = last_day
regions = tuple(r for r in REGIONS if r in regions)

in_regions = daily["region"].isin(regions)
current = daily[in_regions & daily["order_date"].between(pd.Timestamp(start), pd.Timestamp(end))]
span = (end - start).days + 1
prior_start, prior_end = start - dt.timedelta(days=span), start - dt.timedelta(days=1)
prior = daily[in_regions & daily["order_date"].between(pd.Timestamp(prior_start), pd.Timestamp(prior_end))]
has_prior = prior_start >= first_day

now, before = summarize(current), summarize(prior)
kpis = st.columns(5)
compare = has_prior and period != "All time"
kpis[0].metric("Net revenue", money(now["revenue"]), pct_change(now["revenue"], before["revenue"]) if compare else None)
kpis[1].metric("Orders", f"{now['orders']:,.0f}", pct_change(now["orders"], before["orders"]) if compare else None)
kpis[2].metric("Average ticket", f"${now['ticket']:.2f}", pct_change(now["ticket"], before["ticket"]) if compare else None)
kpis[3].metric("Gross margin", f"{now['margin']:.1%}",
               f"{(now['margin'] - before['margin']) * 100:+.1f} pts" if compare else None)
kpis[4].metric("Loyalty share", f"{now['loyalty']:.1%}",
               f"{(now['loyalty'] - before['loyalty']) * 100:+.1f} pts" if compare else None)
if compare:
    st.caption(f"Changes compare with the {span} days before ({prior_start:%b %d, %Y} to {prior_end:%b %d, %Y}).")

trends, stores, products, hours = st.tabs(["Trends", "Stores", "Products", "Rush hour"])

# ------------------------------------------------------------------ trends
with trends:
    weekly = span > 31
    grain = "week" if weekly else "day"
    trend = current.copy()
    trend["period"] = trend["order_date"].dt.to_period("W-SUN").dt.start_time if weekly else trend["order_date"]
    trend = trend.groupby(["period", "region"], as_index=False).agg(
        net_revenue=("net_revenue", "sum"), completed=("completed_orders", "sum"))
    trend["average_ticket"] = trend["net_revenue"] / trend["completed"]
    if weekly:
        # Keep only full weeks so the line doesn't dip at either end.
        trend = trend[(trend["period"] >= pd.Timestamp(start))
                      & (trend["period"] + pd.Timedelta(days=6) <= pd.Timestamp(end))]

    st.subheader(f"Net revenue by {grain}")
    hover = alt.selection_point(fields=["period"], nearest=True, on="pointerover", empty=False)
    base = alt.Chart(trend).encode(
        x=alt.X("period:T", title=None),
        y=alt.Y("net_revenue:Q", title="Net revenue", axis=alt.Axis(format="$,.0f")),
        color=alt.Color("region:N", scale=REGION_SCALE, title="Region", legend=alt.Legend(orient="top")),
    )
    lines = base.mark_line(strokeWidth=2)
    points = base.mark_point(filled=True, size=70).encode(
        opacity=alt.condition(hover, alt.value(1), alt.value(0)))
    rule = alt.Chart(trend).mark_rule(color=MUTED, strokeWidth=1).encode(
        x="period:T",
        opacity=alt.condition(hover, alt.value(0.6), alt.value(0)),
        tooltip=[alt.Tooltip("period:T", title=grain.title(), format="%b %d, %Y")]
        + [alt.Tooltip(f"{r}:Q", title=r, format="$,.0f") for r in regions],
    ).transform_pivot("region", value="net_revenue", groupby=["period"]).add_params(hover)
    layers = [lines, points, rule]
    if pd.Timestamp(start) <= PRICE_INCREASE <= pd.Timestamp(end):
        marker = pd.DataFrame({"date": [PRICE_INCREASE], "label": ["Prices +6%"]})
        layers.append(alt.Chart(marker).mark_rule(color=MUTED, strokeDash=[4, 4]).encode(x="date:T"))
        layers.append(alt.Chart(marker).mark_text(align="left", dx=4, dy=-6, color=MUTED, baseline="bottom")
                      .encode(x="date:T", y=alt.value(0), text="label:N"))
    st.altair_chart(alt.layer(*layers).properties(height=340), use_container_width=True)

    st.subheader(f"Average ticket by {grain}")
    ticket = alt.Chart(trend).mark_line(strokeWidth=2).encode(
        x=alt.X("period:T", title=None),
        y=alt.Y("average_ticket:Q", title="Average ticket", scale=alt.Scale(zero=False), axis=alt.Axis(format="$.2f")),
        color=alt.Color("region:N", scale=REGION_SCALE, title="Region", legend=alt.Legend(orient="top")),
        tooltip=[alt.Tooltip("period:T", title=grain.title(), format="%b %d, %Y"), "region:N",
                 alt.Tooltip("average_ticket:Q", title="Average ticket", format="$.2f")],
    )
    st.altair_chart(ticket.properties(height=260), use_container_width=True)
    st.caption("Average ticket is net revenue divided by completed (not refunded) orders.")

# ------------------------------------------------------------------ stores
with stores:
    by_store = current.groupby(["location_name", "region"], as_index=False).agg(
        net_revenue=("net_revenue", "sum"),
        orders=("order_count", "sum"),
        completed=("completed_orders", "sum"),
        gross_profit=("gross_profit", "sum"),
        days_open=("order_date", "nunique"),
    )
    by_store["revenue_per_day"] = by_store["net_revenue"] / by_store["days_open"]
    by_store["average_ticket"] = by_store["net_revenue"] / by_store["completed"]
    by_store["gross_margin"] = by_store["gross_profit"] / by_store["net_revenue"]
    by_store = by_store.sort_values("revenue_per_day", ascending=False)

    st.subheader("Revenue per day open")
    st.caption("Per day open, so stores that opened during the period compare fairly.")
    bars = alt.Chart(by_store).mark_bar(cornerRadiusEnd=4, height={"band": 0.7}).encode(
        y=alt.Y("location_name:N", sort="-x", title=None),
        x=alt.X("revenue_per_day:Q", title="Net revenue per day", axis=alt.Axis(format="$,.0f")),
        color=alt.Color("region:N", scale=REGION_SCALE, title="Region", legend=alt.Legend(orient="top")),
        tooltip=[alt.Tooltip("location_name:N", title="Store"), "region:N",
                 alt.Tooltip("revenue_per_day:Q", title="Per day", format="$,.0f"),
                 alt.Tooltip("days_open:Q", title="Days open")],
    )
    st.altair_chart(bars.properties(height=34 * len(by_store) + 40), use_container_width=True)

    table = by_store.assign(gross_margin=by_store["gross_margin"] * 100)
    st.dataframe(
        table[["location_name", "region", "net_revenue", "orders", "average_ticket",
               "gross_margin", "revenue_per_day", "days_open"]],
        hide_index=True, use_container_width=True, height=35 * (len(table) + 1) + 3,
        column_config={
            "location_name": "Store", "region": "Region",
            "net_revenue": st.column_config.NumberColumn("Net revenue", format="$%,.0f"),
            "orders": st.column_config.NumberColumn("Orders", format="%,d"),
            "average_ticket": st.column_config.NumberColumn("Avg ticket", format="$%.2f"),
            "gross_margin": st.column_config.NumberColumn("Margin", format="%.1f%%"),
            "revenue_per_day": st.column_config.NumberColumn("Per day", format="$%,.0f"),
            "days_open": st.column_config.NumberColumn("Days open"),
        },
    )

    st.subheader("New store ramp-up")
    st.caption("Average daily revenue in each full week since opening (all dates, all regions). "
               "The dashed line is the average for stores that were open the whole time.")
    mature = daily[daily["opened_date"] <= pd.Timestamp(first_day)]
    mature_avg = mature["net_revenue"].sum() / len(mature[["location_id", "order_date"]].drop_duplicates())
    new_stores = daily[daily["opened_date"] > pd.Timestamp(first_day)].copy()
    new_stores["week"] = (new_stores["order_date"] - new_stores["opened_date"]).dt.days // 7 + 1
    ramp = new_stores.groupby(["location_name", "opened_date", "week"], as_index=False).agg(
        net_revenue=("net_revenue", "sum"), days=("order_date", "nunique"))
    ramp = ramp[(ramp["days"] == 7) & (ramp["week"] <= 26)]
    ramp["per_day"] = ramp["net_revenue"] / ramp["days"]
    y_max = max(ramp["per_day"].max(), mature_avg) * 1.1
    ramp_cols = st.columns(2)
    for col, (store, opened) in zip(ramp_cols, ramp[["location_name", "opened_date"]].drop_duplicates().values):
        data = ramp[ramp["location_name"] == store]
        line = alt.Chart(data).mark_line(strokeWidth=2, color=COLORS[0],
                                         point=alt.OverlayMarkDef(size=36, filled=True, color=COLORS[0])).encode(
            x=alt.X("week:Q", title="Weeks since opening", scale=alt.Scale(domain=[1, 26])),
            y=alt.Y("per_day:Q", title="Revenue per day", scale=alt.Scale(domain=[0, y_max]),
                    axis=alt.Axis(format="$,.0f")),
            tooltip=[alt.Tooltip("week:Q", title="Week"),
                     alt.Tooltip("per_day:Q", title="Revenue per day", format="$,.0f")],
        )
        ref = alt.Chart(pd.DataFrame({"y": [mature_avg]})).mark_rule(
            color=MUTED, strokeDash=[4, 4]).encode(y="y:Q")
        with col:
            st.markdown(f"**{store}** · opened {pd.Timestamp(opened):%b} {pd.Timestamp(opened).day}, "
                        f"{pd.Timestamp(opened).year}")
            st.altair_chart(alt.layer(line, ref).properties(height=240), use_container_width=True)

# ------------------------------------------------------------------ products
with products:
    # Seasonality needs the full history, so this chart ignores the date range (regions still
    # apply) and stops at the last full month.
    month_end = (pd.Timestamp(last_day) + pd.Timedelta(days=1)).replace(day=1) - pd.Timedelta(days=1)
    cats = load_categories(first_day, month_end.date(), regions)
    st.subheader("Net revenue by category, by month")
    st.caption("All full months on record, so the seasons show: cold drinks peak in summer, hot drinks "
               "and breakfast pick up in winter. This chart ignores the date range.")
    cat_chart = alt.Chart(cats).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=64, filled=True)).encode(
        x=alt.X("month_start:T", title=None, axis=alt.Axis(format="%b %Y", tickCount="month", labelAngle=0)),
        y=alt.Y("net_revenue:Q", title="Net revenue", axis=alt.Axis(format="$,.0f")),
        color=alt.Color("category:N", scale=CATEGORY_SCALE, title="Category", legend=alt.Legend(orient="top")),
        tooltip=[alt.Tooltip("month_start:T", title="Month", format="%B %Y"), "category:N",
                 alt.Tooltip("net_revenue:Q", title="Net revenue", format="$,.0f")],
    )
    st.altair_chart(cat_chart.properties(height=340), use_container_width=True)

    prods = load_products(start, end, regions)
    prods["gross_margin"] = prods["gross_profit"] / prods["net_revenue"] * 100
    prods["share"] = prods["net_revenue"] / prods["net_revenue"].sum() * 100
    st.subheader("Products in the selected range")
    st.dataframe(
        prods[["product_name", "category", "units_sold", "net_revenue", "share", "gross_margin"]],
        hide_index=True, use_container_width=True, height=35 * (len(prods) + 1) + 3,
        column_config={
            "product_name": "Product", "category": "Category",
            "units_sold": st.column_config.NumberColumn("Units sold", format="%,d"),
            "net_revenue": st.column_config.NumberColumn("Net revenue", format="$%,.0f"),
            "share": st.column_config.ProgressColumn("Share of revenue", format="%.1f%%", min_value=0,
                                                     max_value=float(prods["share"].max())),
            "gross_margin": st.column_config.NumberColumn("Margin", format="%.1f%%"),
        },
    )

# ------------------------------------------------------------------ rush hour
with hours:
    hrs = load_hours(start, end, regions)
    hrs["per_store_day"] = hrs["orders"] / hrs.groupby("day_of_week")["store_days"].transform("max")
    hrs["hour_label"] = hrs["order_hour"].map(lambda h: f"{(h - 1) % 12 + 1}{'am' if h < 12 else 'pm'}")
    day_order = hrs.sort_values("day_of_week")["day_name"].drop_duplicates().tolist()
    hour_order = [f"{(h - 1) % 12 + 1}{'am' if h < 12 else 'pm'}" for h in sorted(hrs["order_hour"].unique())]
    st.subheader("Orders per store, by day and hour")
    st.caption("Average orders in each hour for one store on that day of the week. Darker is busier.")
    heat = alt.Chart(hrs).mark_rect(cornerRadius=3, stroke=None).encode(
        x=alt.X("hour_label:N", sort=hour_order, title=None, axis=alt.Axis(labelAngle=0)),
        y=alt.Y("day_name:N", sort=day_order, title=None),
        color=alt.Color("per_store_day:Q", scale=alt.Scale(scheme="blues"), title="Orders"),
        tooltip=[alt.Tooltip("day_name:N", title="Day"), alt.Tooltip("hour_label:N", title="Hour"),
                 alt.Tooltip("per_store_day:Q", title="Orders per store", format=",.1f")],
    )
    st.altair_chart(heat.properties(height=300), use_container_width=True)

st.divider()
st.caption(
    "Part of [louisvilledataguy.com](https://louisvilledataguy.com). Source: "
    "[github.com/danimalfoster/riverside-coffee-demo](https://github.com/danimalfoster/riverside-coffee-demo)."
)
