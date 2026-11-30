"""Load the generated CSV files into Snowflake's RAW schema (the "EL" in ELT).

Files are uploaded to an internal stage and copied into tables as-is, with two extra
columns: _loaded_at and _file. COPY INTO remembers which files it has already loaded,
so running this every day only loads the new day's files.

Reference tables (locations, products, customers) are small and are fully replaced
on every run.

Usage:
    python snowflake/load_raw.py

Needs SNOWFLAKE_ACCOUNT and SNOWFLAKE_LOADER_KEY_PATH in the environment (see .env.example).
"""

from __future__ import annotations

import os
from pathlib import Path

import snowflake.connector
from cryptography.hazmat.primitives import serialization

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

TABLES = {
    "locations": ("location_id int, location_name string, region string, address string, "
                  "opened_date string, has_drive_thru string, seats string", True),
    "products": ("product_id int, product_name string, category string, base_price string, "
                 "unit_cost string, is_active string", True),
    "customers": ("customer_id int, first_name string, last_name string, email string, "
                  "signup_date string, home_location_id string, loyalty_tier string", True),
    "orders": ("order_id int, location_id string, customer_id string, ordered_at string, "
               "channel string, payment_method string, status string, updated_at string", False),
    "order_items": ("order_item_id int, order_id string, product_id string, quantity string, "
                    "unit_price string, discount_amount string", False),
}


def connect():
    key_path = Path(os.environ["SNOWFLAKE_LOADER_KEY_PATH"]).expanduser()
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    der = key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ.get("SNOWFLAKE_LOADER_USER", "RIVERSIDE_LOADER"),
        private_key=der,
        role="LOADER",
        warehouse="TRANSFORM_WH",
        database="RIVERSIDE",
        schema="RAW",
    )


def main() -> None:
    con = connect()
    cur = con.cursor()
    cur.execute("""
        create file format if not exists csv_gz
            type = csv compression = gzip skip_header = 1
            field_optionally_enclosed_by = '"' empty_field_as_null = false
    """)
    cur.execute("create stage if not exists landing file_format = csv_gz")

    for table, (columns, replace) in TABLES.items():
        cur.execute(f"create table if not exists {table} ({columns}, _loaded_at timestamp_ntz, _file string)")
        folder = DATA / table
        files = sorted(folder.glob("*.csv.gz"))
        if not files:
            print(f"{table}: no files, skipped")
            continue
        if replace:
            cur.execute(f"remove @landing/{table}/")
            cur.execute(f"truncate table {table}")
        # PUT skips files already in the stage unless they changed (overwrite=false).
        glob = (folder / "*.csv.gz").as_posix()
        cur.execute(f"put 'file://{glob}' @landing/{table}/ auto_compress=false parallel=8")
        n_cols = columns.count(",") + 1
        select_cols = ", ".join(f"${i}" for i in range(1, n_cols + 1))
        cur.execute(f"""
            copy into {table}
            from (select {select_cols}, current_timestamp()::timestamp_ntz, metadata$filename
                  from @landing/{table}/)
            {'force = true' if replace else ''}
        """)
        loaded = sum(r[3] or 0 for r in cur.fetchall() if len(r) > 3 and isinstance(r[3], int))
        print(f"{table}: {len(files)} files in folder, {loaded:,} new rows loaded")

    con.close()


if __name__ == "__main__":
    main()
