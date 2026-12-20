"""Retain cancelled sales and append correction history."""
from alembic import op
import sqlalchemy as sa
revision = "6f1d4a5b7283"
down_revision = "5e0c3f4a6172"
branch_labels = depends_on = None

def upgrade():
    op.add_column("sales", sa.Column("cancelled_at", sa.DateTime(timezone=True)))
    op.add_column("sales", sa.Column("cancelled_by_id", sa.Integer()))
    op.add_column("sales", sa.Column("cancellation_reason", sa.Text()))
    op.add_column("sales", sa.Column("request_key", sa.String(80)))
    with op.batch_alter_table("sales") as batch:
        batch.create_foreign_key("fk_sales_cancelled_by", "users", ["cancelled_by_id"], ["id"])
        batch.create_unique_constraint("uq_sales_request_key", ["request_key"])
    op.create_table("sale_audits", sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("sale_id",sa.Integer(),sa.ForeignKey("sales.id",ondelete="RESTRICT"),nullable=False),
        sa.Column("movement_ids",sa.JSON()),sa.Column("action",sa.String(30),nullable=False),sa.Column("old_values",sa.JSON()),sa.Column("new_values",sa.JSON()),
        sa.Column("reason",sa.Text()),sa.Column("user_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("journal_id",sa.Integer(),sa.ForeignKey("journal_entries.id")),sa.Column("reversal_id",sa.Integer(),sa.ForeignKey("journal_entries.id")),
        sa.Column("original_journal_id",sa.Integer(),sa.ForeignKey("journal_entries.id")),
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column("updated_at",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_index("ix_sale_audits_sale_id","sale_audits",["sale_id"])

def downgrade():
    op.drop_table("sale_audits")
    with op.batch_alter_table("sales") as batch:
        batch.drop_constraint("fk_sales_cancelled_by",type_="foreignkey")
        batch.drop_constraint("uq_sales_request_key",type_="unique")
        for name in ("request_key","cancellation_reason","cancelled_by_id","cancelled_at"):
            batch.drop_column(name)
