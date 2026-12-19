"""Back up, apply the UOM migration, and verify existing data preservation.

Run with the API stopped: python scripts/migrate_uom.py
"""
from decimal import Decimal
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import create_app
from app.models import db
from app.services.uom_service import FACTORS
from flask_migrate import upgrade
from sqlalchemy import inspect, text
from backup_database import backup_database


def rows(connection, table, columns="*"):
    return [dict(row) for row in connection.execute(text(f'SELECT {columns} FROM "{table}" ORDER BY id')).mappings()]


def main():
    app = create_app()
    with app.app_context():
        with db.engine.connect() as connection:
            revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar()
            if revision in ("2b7f0c9d8e10", "3c8a1d2e4f50"):
                print("UOM migration is already applied.")
                return
            if revision != "196aba981137":
                raise RuntimeError(f"Unexpected database revision: {revision}")
            tables = [name for name in inspect(connection).get_table_names() if name != "alembic_version"]
            counts = {name: connection.execute(text(f'SELECT count(*) FROM "{name}"')).scalar() for name in tables}
            before_items = rows(connection, "items")
            before_sales = rows(connection, "sale_items")
            before_purchases = rows(connection, "purchase_items")
            before_movements = rows(connection, "stock_movements")
            untouched_tables = ("sales", "purchases", "customers", "suppliers", "financial_accounts", "journal_entries", "journal_entry_lines")
            untouched = {name: rows(connection, name) for name in untouched_tables}
        print(f"Backup: {backup_database()}")
        upgrade(directory=str(Path(__file__).resolve().parents[1] / "migrations"), revision="2b7f0c9d8e10")
        with db.engine.connect() as connection:
            after_counts = {name: connection.execute(text(f'SELECT count(*) FROM "{name}"')).scalar() for name in tables}
            assert after_counts == counts, "Existing record counts changed."
            for name in untouched_tables:
                assert rows(connection, name) == untouched[name], f"Unexpected financial changes in {name}."
            units = {item["id"]: item["unit"] for item in before_items}
            after_items = {item["id"]: item for item in rows(connection, "items")}
            for old in before_items:
                new = after_items[old["id"]]
                factor = FACTORS.get(old["unit"], Decimal("1"))
                assert new["stock_quantity"] == old["stock_quantity"] * factor
                assert new["low_stock_threshold"] == old["low_stock_threshold"] * factor
                assert new["average_cost"] == old["average_cost"] / factor
                assert new["sale_price"] == old["sale_price"]
                assert abs(new["stock_quantity"] * new["average_cost"] - old["stock_quantity"] * old["average_cost"]) < Decimal("0.01")
            for table, originals, cost_name in (("sale_items", before_sales, "unit_cost_snapshot"),
                    ("purchase_items", before_purchases, "unit_cost"), ("stock_movements", before_movements, "unit_cost")):
                updated = {row["id"]: row for row in rows(connection, table)}
                for old in originals:
                    new = updated[old["id"]]
                    factor = FACTORS.get(units[old["item_id"]], Decimal("1"))
                    assert new["quantity"] == old["quantity"] * factor
                    if old[cost_name] is not None:
                        assert new[cost_name] == old[cost_name] / factor
                    if table != "stock_movements":
                        assert new["entered_quantity"] == old["quantity"]
                        assert new["actual_measured_quantity"] == old["quantity"]
                        assert new["line_total"] == old["line_total"]
            print(f"Migration verified: {len(tables)} tables; all {sum(counts.values())} existing records retained.")
            print("Invoice totals, journals, customer/supplier/account balances unchanged; stock and base costs normalized; valuation preserved.")


if __name__ == "__main__":
    main()
