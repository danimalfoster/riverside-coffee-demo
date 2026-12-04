"""Generate fake sales data for Riverside Coffee Co., a made-up Louisville coffee chain.

Everything here is invented. Names, emails, and addresses are fake, and emails use the
reserved example.com domain.

Usage:
    python generator/generate_data.py                      # full history, 2025-06-01 to yesterday
    python generator/generate_data.py --start 2026-12-01 --end 2026-12-01   # one day (daily load)

Output: gzipped CSV files under data/, one folder per table. Orders and order items are written
one file per day, so a daily run only adds new files. The same date always produces the same
rows (each day has its own random seed), so reruns are safe.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import math
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data"
HISTORY_START = date(2025, 6, 1)
PRICE_INCREASE = date(2026, 3, 1)  # menu prices go up 6% on this date
# The customer list is built as of this date, so every run (including the nightly one) produces
# the same customers. It was the date the full history was first generated and loaded.
CUSTOMER_LIST_DATE = date(2026, 11, 30)

# ---------------------------------------------------------------- reference data

REGIONS = {
    "Downtown": ["Main & 4th", "Riverfront", "Museum Row", "Market St", "Waterfront Park", "Convention Ctr"],
    "East End": ["Frankfort Ave", "Shelbyville Rd", "Middletown", "Lyndon", "Brownsboro"],
    "South End": ["Iroquois", "Fairdale", "Okolona", "Preston Hwy", "Valley Station"],
}
NEW_STORES = {"Brownsboro": date(2025, 11, 3), "Valley Station": date(2026, 4, 13)}
DRIVE_THRU = {"Shelbyville Rd", "Middletown", "Okolona", "Preston Hwy", "Valley Station", "Brownsboro"}

# (name, category, price, cost, weight, seasonal) seasonal: +1 sells more in summer, -1 in winter
PRODUCTS = [
    ("Drip Coffee", "Brewed Coffee", 2.95, 0.45, 18, -0.3),
    ("Dark Roast", "Brewed Coffee", 2.95, 0.45, 8, -0.3),
    ("Cafe au Lait", "Brewed Coffee", 3.75, 0.70, 4, -0.5),
    ("Latte", "Espresso", 4.95, 1.05, 16, -0.2),
    ("Cappuccino", "Espresso", 4.75, 0.95, 7, -0.3),
    ("Mocha", "Espresso", 5.45, 1.25, 6, -0.5),
    ("Americano", "Espresso", 3.75, 0.60, 6, 0.0),
    ("Bourbon Vanilla Latte", "Espresso", 5.95, 1.40, 5, -0.6),
    ("Cold Brew", "Cold Drinks", 4.45, 0.80, 9, 1.0),
    ("Iced Latte", "Cold Drinks", 5.15, 1.10, 8, 1.0),
    ("Lemonade", "Cold Drinks", 3.45, 0.55, 3, 1.2),
    ("Chai Latte", "Tea", 4.65, 0.95, 5, -0.4),
    ("Hot Tea", "Tea", 2.75, 0.35, 3, -0.6),
    ("Iced Tea", "Tea", 2.95, 0.35, 4, 1.1),
    ("Blueberry Muffin", "Bakery", 3.25, 0.90, 6, 0.0),
    ("Croissant", "Bakery", 3.45, 0.95, 5, 0.0),
    ("Chocolate Chip Cookie", "Bakery", 2.50, 0.55, 5, 0.0),
    ("Derby Pie Bar", "Bakery", 3.95, 1.10, 3, 0.0),
    ("Breakfast Sandwich", "Breakfast", 6.25, 2.10, 7, 0.0),
    ("Oatmeal", "Breakfast", 4.25, 0.90, 3, -0.8),
    ("Avocado Toast", "Breakfast", 7.45, 2.60, 3, 0.2),
]

FIRST = ["James", "Mary", "Robert", "Patricia", "John", "Jennifer", "Michael", "Linda", "David", "Elizabeth",
         "William", "Barbara", "Richard", "Susan", "Joseph", "Jessica", "Thomas", "Sarah", "Chris", "Karen",
         "Daniel", "Nancy", "Matthew", "Lisa", "Anthony", "Betty", "Mark", "Ashley", "Steven", "Emily",
         "Andrew", "Kimberly", "Josh", "Megan", "Kevin", "Amanda", "Brian", "Rachel", "Tyler", "Hannah"]
LAST = ["Smith", "Johnson", "Williams", "Brown", "Jones", "Miller", "Davis", "Wilson", "Anderson", "Taylor",
        "Thomas", "Moore", "Martin", "Jackson", "Thompson", "White", "Harris", "Clark", "Lewis", "Robinson",
        "Walker", "Young", "Allen", "King", "Wright", "Scott", "Hill", "Green", "Adams", "Baker",
        "Nelson", "Carter", "Mitchell", "Roberts", "Turner", "Phillips", "Campbell", "Parker", "Evans", "Collins"]

CHANNELS = ["in_store", "drive_thru", "mobile_app"]
PAYMENTS = ["card", "card", "card", "mobile_wallet", "mobile_wallet", "cash", "gift_card"]

# Share of a day's orders in each hour, 6am to 7pm (morning rush, small lunch bump).
HOURS = {6: 6, 7: 14, 8: 15, 9: 11, 10: 8, 11: 7, 12: 8, 13: 7, 14: 6, 15: 6, 16: 5, 17: 4, 18: 3}

N_CUSTOMERS = 24000


def build_locations(rng: random.Random) -> list[dict]:
    rows, loc_id = [], 1
    for region, names in REGIONS.items():
        for name in names:
            rows.append({
                "location_id": loc_id,
                "location_name": name,
                "region": region,
                "address": f"{rng.randint(100, 9999)} {name.split(' &')[0]} (fake address), Louisville, KY",
                "opened_date": NEW_STORES.get(name, date(2018 + rng.randint(0, 5), rng.randint(1, 12), 1)).isoformat(),
                "has_drive_thru": name in DRIVE_THRU,
                "seats": rng.choice([24, 32, 40, 48, 56]),
                # private generator settings, not written to the file
                "_base": 170 + rng.random() * 170,  # average orders per day
                "_trend": -0.00005 + rng.random() * 0.0004,  # daily growth
            })
            loc_id += 1
    return rows


def build_products() -> list[dict]:
    return [
        {"product_id": i, "product_name": n, "category": c, "base_price": p, "unit_cost": cost,
         "is_active": True, "_weight": w, "_season": s}
        for i, (n, c, p, cost, w, s) in enumerate(PRODUCTS, start=1)
    ]


def build_customers(rng: random.Random, locations: list[dict]) -> list[dict]:
    rows = []
    span = (CUSTOMER_LIST_DATE - HISTORY_START).days
    for cid in range(1, N_CUSTOMERS + 1):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        signup = date(2021, 1, 1) + timedelta(days=rng.randint(0, 1600 + span))
        rows.append({
            "customer_id": cid,
            "first_name": first,
            "last_name": last,
            "email": f"{first.lower()}.{last.lower()}{cid}@example.com",
            "signup_date": min(signup, CUSTOMER_LIST_DATE).isoformat(),
            "home_location_id": rng.choice(locations)["location_id"],
            "loyalty_tier": rng.choices(["Bean", "Roast", "Reserve"], [70, 24, 6])[0],
        })
    return rows


# ---------------------------------------------------------------- daily orders

def season_factor(d: date) -> float:
    """+1 at the height of summer, -1 in midwinter."""
    return math.cos((d.timetuple().tm_yday - 200) / 365 * 2 * math.pi)


def day_orders(d: date, locations, products, customers, next_order_id: int, next_item_id: int):
    rng = random.Random(f"riverside-{d.isoformat()}")
    s = season_factor(d)
    weights = [max(0.2, p["_weight"] * (1 + 0.45 * p["_season"] * s)) for p in products]
    price_mult = 1.06 if d >= PRICE_INCREASE else 1.0
    weekday = d.weekday()
    dow = [1.0, 1.02, 1.03, 1.04, 1.08, 0.92, 0.78][weekday]
    derby_week = d.month == 5 and 1 <= d.day <= 7  # Kentucky Derby week bump
    hours, hour_w = list(HOURS), list(HOURS.values())
    orders, items = [], []

    for loc in locations:
        if d < date.fromisoformat(loc["opened_date"]):
            continue
        days_in = (d - HISTORY_START).days
        expected = loc["_base"] * dow * (1 + loc["_trend"] * days_in) * (1 + 0.04 * -s)
        if derby_week and loc["region"] == "Downtown":
            expected *= 1.25
        if loc["location_name"] in NEW_STORES:  # new stores ramp up over ~90 days
            ramp = (d - NEW_STORES[loc["location_name"]]).days
            expected *= min(1.0, 0.45 + ramp / 160)
        n = max(0, int(rng.gauss(expected, expected * 0.08)))
        channels = [0.62, 0.20, 0.18] if loc["has_drive_thru"] else [0.80, 0.0, 0.20]

        for _ in range(n):
            hour = rng.choices(hours, hour_w)[0]
            ordered_at = datetime.combine(d, time(hour, rng.randint(0, 59), rng.randint(0, 59)))
            channel = rng.choices(CHANNELS, channels)[0]
            member = rng.random() < (0.85 if channel == "mobile_app" else 0.38)
            refunded = rng.random() < 0.006
            orders.append({
                "order_id": next_order_id,
                "location_id": loc["location_id"],
                "customer_id": rng.randint(1, N_CUSTOMERS) if member else "",
                "ordered_at": ordered_at.isoformat(sep=" "),
                "channel": channel,
                "payment_method": "mobile_wallet" if channel == "mobile_app" and rng.random() < 0.7 else rng.choice(PAYMENTS),
                "status": "refunded" if refunded else "completed",
                "updated_at": (ordered_at + timedelta(minutes=rng.randint(1, 30) if not refunded else rng.randint(60, 2000))).isoformat(sep=" "),
            })
            for prod in rng.choices(products, weights, k=rng.choices([1, 2, 3, 4], [52, 32, 12, 4])[0]):
                price = round(prod["base_price"] * price_mult, 2)
                qty = 1 if rng.random() < 0.94 else 2
                discount = round(price * qty * 0.10, 2) if member and rng.random() < 0.15 else 0.0
                items.append({
                    "order_item_id": next_item_id,
                    "order_id": next_order_id,
                    "product_id": prod["product_id"],
                    "quantity": qty,
                    "unit_price": f"{price:.2f}",
                    "discount_amount": f"{discount:.2f}",
                })
                next_item_id += 1
            next_order_id += 1
    return orders, items, next_order_id, next_item_id


# ---------------------------------------------------------------- output helpers

def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = [c for c in rows[0] if not c.startswith("_")] if rows else []
    with gzip.open(path, "wt", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def id_offsets(d: date) -> tuple[int, int]:
    """Order and item ids start from a per-day block, so a single day can be regenerated
    on its own without knowing how many orders came before it."""
    day_no = (d - HISTORY_START).days
    return day_no * 100_000 + 1, day_no * 200_000 + 1


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", type=date.fromisoformat, default=HISTORY_START)
    ap.add_argument("--end", type=date.fromisoformat, default=date.today() - timedelta(days=1))
    args = ap.parse_args()

    rng = random.Random("riverside-reference")
    locations, products = build_locations(rng), build_products()
    customers = build_customers(rng, locations)
    write_csv(OUT / "locations" / "locations.csv.gz", locations)
    write_csv(OUT / "products" / "products.csv.gz", products)
    write_csv(OUT / "customers" / "customers.csv.gz", customers)

    total_orders = total_items = 0
    d = args.start
    while d <= args.end:
        oid, iid = id_offsets(d)
        orders, items, _, _ = day_orders(d, locations, products, customers, oid, iid)
        write_csv(OUT / "orders" / f"orders_{d.isoformat()}.csv.gz", orders)
        write_csv(OUT / "order_items" / f"order_items_{d.isoformat()}.csv.gz", items)
        total_orders += len(orders)
        total_items += len(items)
        if d.day == 1 or d == args.end:
            print(f"{d}: {total_orders:,} orders, {total_items:,} items so far", flush=True)
        d += timedelta(days=1)

    print(f"Done. {len(locations)} locations, {len(products)} products, {len(customers):,} customers, "
          f"{total_orders:,} orders, {total_items:,} order items.")


if __name__ == "__main__":
    main()
