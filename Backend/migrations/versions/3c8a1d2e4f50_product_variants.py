"""Product catalog, stable SKU aliases and historical invoice identity.

Revision ID: 3c8a1d2e4f50
Revises: 2b7f0c9d8e10
"""
import json
from alembic import op
import sqlalchemy as sa

revision = "3c8a1d2e4f50"
down_revision = "2b7f0c9d8e10"
branch_labels = None
depends_on = None


def timestamps():
    return [sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())]


def upgrade():
    connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        connection.execute(sa.text("SELECT pg_advisory_xact_lock(724021, 1)"))
        connection.execute(sa.text("LOCK TABLE items, sale_items, purchase_items IN ACCESS EXCLUSIVE MODE"))
    old_items = list(connection.execute(sa.text("SELECT id,item_name,sku,category FROM items ORDER BY id")).mappings())
    identifiers = [row["sku"].upper() for row in old_items]
    if len(set(identifiers)) != len(identifiers):
        raise RuntimeError("Case-insensitive legacy SKUs conflict; resolve their ownership before migration.")
    op.create_table("categories", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(150), nullable=False), sa.Column("name_key", sa.String(150), nullable=False, unique=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()), *timestamps())
    op.create_table("parent_products", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(150), nullable=False), sa.Column("name_key", sa.String(150), nullable=False),
        sa.Column("code", sa.String(20), nullable=False, unique=True),
        sa.Column("category_id", sa.Integer(), sa.ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("description", sa.Text()), sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("category_id", "name_key", name="uq_parent_category_name"), *timestamps())
    op.create_index("ix_parent_products_category_id", "parent_products", ["category_id"])
    op.create_table("product_varieties", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("parent_product_id", sa.Integer(), sa.ForeignKey("parent_products.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False), sa.Column("name_key", sa.String(100), nullable=False),
        sa.Column("code", sa.String(20), nullable=False), sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.UniqueConstraint("parent_product_id", "name_key", name="uq_variety_parent_name"),
        sa.UniqueConstraint("parent_product_id", "code", name="uq_variety_parent_code"), *timestamps())
    op.create_index("ix_product_varieties_parent_product_id", "product_varieties", ["parent_product_id"])
    op.create_table("quality_grades", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False), sa.Column("name_key", sa.String(100), nullable=False, unique=True),
        sa.Column("code", sa.String(20), nullable=False, unique=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()), *timestamps())
    with op.batch_alter_table("items") as batch:
        batch.alter_column("item_name", existing_type=sa.String(150), type_=sa.String(300))
        for column, target in (("parent_product_id", "parent_products"), ("variety_id", "product_varieties"), ("grade_id", "quality_grades")):
            batch.add_column(sa.Column(column, sa.Integer(), nullable=True))
            batch.create_foreign_key(f"fk_items_{column}", target, [column], ["id"], ondelete="RESTRICT")
            batch.create_index(f"ix_items_{column}", [column])
        batch.add_column(sa.Column("variant_key", sa.String(600), nullable=True))
        batch.create_unique_constraint("uq_items_variant_key", ["variant_key"])
        for column in ("origin", "size", "processing", "form"):
            batch.add_column(sa.Column(column, sa.String(80), nullable=False, server_default=""))
        batch.add_column(sa.Column("description", sa.Text()))
    op.create_table("sku_identifiers", sa.Column("sku", sa.String(100), primary_key=True),
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="RESTRICT"), nullable=False))
    op.create_index("ix_sku_identifiers_item_id", "sku_identifiers", ["item_id"])
    op.create_table("sku_changes", sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("items.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("old_sku", sa.String(100), nullable=False), sa.Column("new_sku", sa.String(100), nullable=False),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_sku_changes_item_id", "sku_changes", ["item_id"])
    categories, parent_names = {}, set()
    for row in old_items:
        category_name = " ".join((row["category"] or "Uncategorized").split())
        key = category_name.casefold()
        if key not in categories:
            categories[key] = connection.execute(sa.text("INSERT INTO categories (name,name_key) VALUES (:name,:key) RETURNING id"),
                {"name": category_name, "key": key}).scalar_one()
        category_id = categories[key]
        name = row["item_name"]
        if (category_id, name.casefold()) in parent_names:
            name = f"{name[:120]} (legacy {row['id']})"
        parent_names.add((category_id, name.casefold()))
        parent_id = connection.execute(sa.text("""INSERT INTO parent_products (name,name_key,code,category_id,description)
            VALUES (:name,:key,:code,:category,:description) RETURNING id"""),
            {"name": name, "key": name.casefold(), "code": f"LEGACY{row['id']}", "category": category_id,
             "description": f"Legacy item #{row['id']}; variety and grade unspecified."}).scalar_one()
        identity = json.dumps([parent_id, None, None, "", "", "", ""], separators=(",", ":"), ensure_ascii=False)
        connection.execute(sa.text("UPDATE items SET parent_product_id=:parent,variant_key=:identity WHERE id=:id"),
            {"parent": parent_id, "identity": identity, "id": row["id"]})
        connection.execute(sa.text("INSERT INTO sku_identifiers (sku,item_id) VALUES (:sku,:id)"), {"sku": row["sku"].upper(), "id": row["id"]})
    for table in ("sale_items", "purchase_items"):
        with op.batch_alter_table(table) as batch:
            for column, length in (("item_name_snapshot", 300), ("sku_snapshot", 100), ("parent_name_snapshot", 150),
                                   ("variety_snapshot", 100), ("grade_snapshot", 100), ("category_snapshot", 150)):
                batch.add_column(sa.Column(column, sa.String(length)))
            for column, target in (("parent_product_id_snapshot", "parent_products"), ("category_id_snapshot", "categories"),
                                   ("variety_id_snapshot", "product_varieties"), ("grade_id_snapshot", "quality_grades")):
                batch.add_column(sa.Column(column, sa.Integer()))
                batch.create_foreign_key(f"fk_{table}_{column}", target, [column], ["id"], ondelete="RESTRICT")
                if column in ("parent_product_id_snapshot", "category_id_snapshot"):
                    batch.create_index(f"ix_{table}_{column}", [column])
        connection.execute(sa.text(f"""UPDATE {table} SET
            item_name_snapshot=(SELECT item_name FROM items WHERE items.id={table}.item_id),
            sku_snapshot=(SELECT sku FROM items WHERE items.id={table}.item_id),
            parent_product_id_snapshot=(SELECT parent_product_id FROM items WHERE items.id={table}.item_id),
            parent_name_snapshot=(SELECT p.name FROM items i JOIN parent_products p ON p.id=i.parent_product_id WHERE i.id={table}.item_id),
            category_id_snapshot=(SELECT p.category_id FROM items i JOIN parent_products p ON p.id=i.parent_product_id WHERE i.id={table}.item_id),
            category_snapshot=(SELECT category FROM items WHERE items.id={table}.item_id)"""))


def downgrade():
    raise RuntimeError("Variant/SKU history must not be discarded. Restore a verified pre-variant backup into a separate database for rollback.")
