"""Back up, migrate the catalog, and compare every original column and record.

Stop the API first. From Backend: python scripts/migrate_variants.py
The preceding UOM migration must already be applied.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from app.models import db
from backup_database import backup_database
from flask_migrate import upgrade
from sqlalchemy import inspect, text

TARGET = "3c8a1d2e4f50"


def read_rows(connection, table, columns, primary_key):
    quote = connection.dialect.identifier_preparer.quote
    projection = ", ".join(quote(column) for column in columns)
    ordering = ", ".join(quote(column) for column in (primary_key or columns))
    return [dict(row) for row in connection.execute(
        text(f"SELECT {projection} FROM {quote(table)} ORDER BY {ordering}")).mappings()]


def main():
    app = create_app()
    with app.app_context():
        with db.engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            if revision == TARGET:
                print("Product variant migration is already applied; no changes made.")
                return
            if revision != "2b7f0c9d8e10":
                raise RuntimeError(f"Expected UOM revision 2b7f0c9d8e10; found {revision}.")
            inspector = inspect(connection)
            originals = {}
            for table in inspector.get_table_names():
                if table == "alembic_version":
                    continue
                columns = [column["name"] for column in inspector.get_columns(table)]
                primary_key = inspector.get_pk_constraint(table)["constrained_columns"]
                originals[table] = (columns, primary_key, read_rows(connection, table, columns, primary_key))
            items = originals["items"][2]
            if len({row["sku"].upper() for row in items}) != len(items):
                raise RuntimeError("Legacy SKU case collisions require administrator correction before migration.")
        backup = backup_database(prefix="before_variants")
        print(f"Verified backup archive: {backup}", flush=True)
        upgrade(directory=str(Path(__file__).resolve().parents[1] / "migrations"), revision=TARGET)
        with db.engine.connect() as connection:
            for table, (columns, primary_key, rows) in originals.items():
                if read_rows(connection, table, columns, primary_key) != rows:
                    raise RuntimeError(f"Preservation check failed for {table}. Keep the API stopped; inspect the backup and data before continuing.")
            checks = {
                "unmapped legacy items": "SELECT count(*) FROM items WHERE parent_product_id IS NULL OR variant_key IS NULL",
                "incorrect SKU ownership": "SELECT count(*) FROM items i LEFT JOIN sku_identifiers s ON s.sku=upper(i.sku) AND s.item_id=i.id WHERE s.sku IS NULL",
                "invented variety/grade": "SELECT count(*) FROM items WHERE variety_id IS NOT NULL OR grade_id IS NOT NULL",
            }
            for table in ("sale_items", "purchase_items"):
                checks[f"{table} missing identity snapshots"] = f"""SELECT count(*) FROM {table} l JOIN items i ON i.id=l.item_id
                    WHERE l.item_name_snapshot IS DISTINCT FROM i.item_name
                       OR l.sku_snapshot IS DISTINCT FROM i.sku
                       OR l.parent_product_id_snapshot IS DISTINCT FROM i.parent_product_id
                       OR l.category_id_snapshot IS NULL"""
            for label, query in checks.items():
                if connection.execute(text(query)).scalar_one():
                    raise RuntimeError(f"Migration verification failed: {label}. Keep the API stopped and investigate.")
            total = sum(len(rows) for _, _, rows in originals.values())
            print(f"Verified {len(originals)} original tables and {total} original records: every original column unchanged.")
            print(f"Mapped {len(items)} legacy items without changing IDs, SKUs, UOM, stock, valuation or financial history.")
            print("Historical line snapshots populated; unknown varieties and grades left unspecified.")


if __name__ == "__main__":
    main()
