"""Price change audit; legacy initial prices remain unknown."""
from alembic import op
import sqlalchemy as sa
revision = "4d9b2e3f5061"
down_revision = "3c8a1d2e4f50"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("price_changes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("items.id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("old_rate", sa.Numeric(24,8)),
        sa.Column("new_rate", sa.Numeric(24,8), nullable=False),
        sa.Column("unit", sa.String(30), nullable=False),
        sa.Column("source", sa.String(30), nullable=False),
        sa.Column("reference_id", sa.Integer()),
        sa.Column("created_by_id", sa.Integer(), sa.ForeignKey("users.id")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_price_changes_item_id", "price_changes", ["item_id"])


def downgrade():
    op.drop_table("price_changes")
