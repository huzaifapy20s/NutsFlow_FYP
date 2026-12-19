"""Normalize recognized weights to grams and snapshot original invoice units.

Revision ID: 2b7f0c9d8e10
Revises: 196aba981137
"""
from decimal import Decimal
import json

from alembic import op
import sqlalchemy as sa

revision = "2b7f0c9d8e10"
down_revision = "196aba981137"
branch_labels = None
depends_on = None

FACTORS = {"kg": Decimal("1000"), "g": Decimal("1"), "mg": Decimal("0.001")}
COUNT_UNITS = {"pc", "pcs", "piece", "pieces", "unit", "units", "pack", "packs", "box", "boxes", "dozen", "bottle", "bottles"}
Q = sa.Numeric(24, 6)
C = sa.Numeric(24, 12)
R = sa.Numeric(24, 8)


def upgrade():
    connection = op.get_bind()
    # Preflight BEFORE any DDL or conversion. Never guess an unfamiliar label.
    if connection.dialect.name == "postgresql":
        connection.execute(sa.text("LOCK TABLE items, sale_items, purchase_items, stock_movements IN ACCESS EXCLUSIVE MODE"))
    items = list(connection.execute(sa.text("SELECT id, unit, average_cost FROM items")).mappings())
    unknown = sorted({row["unit"] for row in items if row["unit"] not in FACTORS and row["unit"].lower() not in COUNT_UNITS})
    if unknown:
        raise RuntimeError(f"UOM migration stopped: clarify existing units {unknown} before conversion.")
    for name in ("default_purchase_unit", "default_selling_unit", "sale_pricing_unit", "purchase_pricing_unit"):
        op.add_column("items", sa.Column(name, sa.String(30), nullable=True))
    for name in ("allowed_purchase_units", "allowed_selling_units"):
        op.add_column("items", sa.Column(name, sa.JSON(), nullable=True))
    op.add_column("items", sa.Column("purchase_price", R, nullable=True))
    op.add_column("items", sa.Column("weight_precision", Q, nullable=True))
    for table in ("sale_items", "purchase_items"):
        for name in ("entered_quantity", "actual_measured_quantity", "conversion_factor"):
            op.add_column(table, sa.Column(name, sa.Numeric(24, 9) if name != "conversion_factor" else Q, nullable=True))
        for name in ("selected_unit", "base_unit", "pricing_unit"):
            op.add_column(table, sa.Column(name, sa.String(30), nullable=True))
    op.add_column("sale_items", sa.Column("selling_mode", sa.String(10), nullable=False, server_default="weight"))
    op.add_column("sale_items", sa.Column("requested_amount", sa.Numeric(10, 2), nullable=True))
    op.add_column("purchase_items", sa.Column("purchase_rate", R, nullable=True))
    changes = {"items": {"stock_quantity": Q, "low_stock_threshold": Q, "average_cost": C, "sale_price": R},
               "sale_items": {"quantity": Q, "unit_price": R, "unit_cost_snapshot": C},
               "purchase_items": {"quantity": Q, "unit_cost": C},
               "stock_movements": {"quantity": Q, "unit_cost": C}}
    for table, columns in changes.items():
        with op.batch_alter_table(table) as batch:
            for column, type_ in columns.items():
                batch.alter_column(column, type_=type_, existing_type=sa.Numeric(10, 2))
    for row in items:
        unit = row["unit"]
        factor = FACTORS.get(unit, Decimal("1"))
        base = "g" if unit in FACTORS else unit
        allowed = list(FACTORS) if unit in FACTORS else [unit]
        params = dict(id=row["id"], unit=unit, base=base, factor=factor,
                      allowed=json.dumps(allowed), precision=Decimal("0.001") if unit in FACTORS else Decimal("1"))
        # Invoice rates and totals stay unchanged. Only stock quantities and
        # base costs change; display fields preserve pre-migration quantities.
        for table in ("sale_items", "purchase_items"):
            rate = ", purchase_rate=unit_cost" if table == "purchase_items" else ""
            cost_column = "unit_cost" if table == "purchase_items" else "unit_cost_snapshot"
            connection.execute(sa.text(f"""UPDATE {table} SET entered_quantity=quantity,
                actual_measured_quantity=quantity, selected_unit=:unit, base_unit=:base,
                pricing_unit=:unit, conversion_factor=:factor {rate},
                quantity=quantity*:factor, {cost_column}={cost_column}/:factor WHERE item_id=:id"""), params)
        connection.execute(sa.text("UPDATE stock_movements SET quantity=quantity*:factor, unit_cost=unit_cost/:factor WHERE item_id=:id"), params)
        json_param = "CAST(:allowed AS JSON)" if connection.dialect.name == "postgresql" else ":allowed"
        connection.execute(sa.text(f"""UPDATE items SET unit=:base, stock_quantity=stock_quantity*:factor,
            low_stock_threshold=low_stock_threshold*:factor, average_cost=average_cost/:factor,
            default_purchase_unit=:unit, default_selling_unit=:unit,
            sale_pricing_unit=:unit, purchase_pricing_unit=:unit,
            purchase_price=:price, weight_precision=:precision,
            allowed_purchase_units={json_param}, allowed_selling_units={json_param} WHERE id=:id"""),
            {**params, "price": row["average_cost"]})
    required = {"items": ["default_purchase_unit", "default_selling_unit", "sale_pricing_unit", "purchase_pricing_unit", "allowed_purchase_units", "allowed_selling_units", "purchase_price", "weight_precision"],
                "sale_items": ["entered_quantity", "actual_measured_quantity", "selected_unit", "base_unit", "conversion_factor", "pricing_unit"],
                "purchase_items": ["entered_quantity", "actual_measured_quantity", "selected_unit", "base_unit", "conversion_factor", "pricing_unit", "purchase_rate"]}
    for table, columns in required.items():
        with op.batch_alter_table(table) as batch:
            for column in columns:
                batch.alter_column(column, nullable=False)
            if table == "items":
                batch.create_check_constraint("ck_items_weight_precision_positive", "weight_precision > 0")
                batch.create_check_constraint("ck_items_purchase_price_non_negative", "purchase_price >= 0")
            else:
                batch.create_check_constraint(f"ck_{table}_entered_positive", "entered_quantity > 0")
                batch.create_check_constraint(f"ck_{table}_normalized_quantity", "quantity = actual_measured_quantity * conversion_factor")
                batch.create_check_constraint(f"ck_{table}_unit_factor", "(base_unit = 'g' AND ((selected_unit = 'kg' AND conversion_factor = 1000) OR (selected_unit = 'g' AND conversion_factor = 1) OR (selected_unit = 'mg' AND conversion_factor = 0.001))) OR (base_unit <> 'g' AND selected_unit = base_unit AND conversion_factor = 1)")
                batch.create_check_constraint(f"ck_{table}_pricing_unit", "(base_unit = 'g' AND pricing_unit IN ('kg', 'g', 'mg')) OR (base_unit <> 'g' AND pricing_unit = base_unit)")
                batch.create_check_constraint(f"ck_{table}_conversion_positive", "conversion_factor > 0")
                batch.create_check_constraint(f"ck_{table}_actual_positive", "actual_measured_quantity > 0")
                if table == "sale_items":
                    batch.create_check_constraint("ck_sale_items_mode", "selling_mode IN ('weight', 'amount')")
                    batch.create_check_constraint("ck_sale_items_requested_positive", "requested_amount > 0 OR requested_amount IS NULL")


def downgrade():
    raise RuntimeError("UOM normalization is intentionally irreversible: restore a verified pre-migration backup to roll back without losing fractional quantities or invoice snapshots.")
