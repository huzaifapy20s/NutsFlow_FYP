"""Append linked return documents without changing historical invoices."""
from alembic import op
import sqlalchemy as sa
revision = "8b3f6c7d9405"
down_revision = "7a2e5b6c8394"
branch_labels = depends_on = None


def upgrade():
    op.create_table("return_documents",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("reference",sa.String(100),unique=True,nullable=False),
        sa.Column("kind",sa.String(20),nullable=False),
        sa.Column("sale_id",sa.Integer(),sa.ForeignKey("sales.id",ondelete="RESTRICT")),
        sa.Column("purchase_id",sa.Integer(),sa.ForeignKey("purchases.id",ondelete="RESTRICT")),
        sa.Column("request_key",sa.String(80),unique=True,nullable=False),
        sa.Column("fingerprint",sa.String(64),nullable=False),
        sa.Column("status",sa.String(20),nullable=False),sa.Column("revision",sa.Integer(),nullable=False),
        sa.Column("reason",sa.Text(),nullable=False),sa.Column("settlement",sa.String(30),nullable=False),
        *[sa.Column(name,sa.Numeric(14,2),nullable=False) for name in ("amount","due_applied","refund")],
        sa.Column("account_id",sa.Integer(),sa.ForeignKey("financial_accounts.id")),
        sa.Column("user_id",sa.Integer(),sa.ForeignKey("users.id"),nullable=False),
        sa.Column("journal_id",sa.Integer(),sa.ForeignKey("journal_entries.id")),
        sa.Column("reversal_id",sa.Integer(),sa.ForeignKey("journal_entries.id")),
        *[sa.Column(name,sa.JSON(),nullable=False) for name in ("snapshot","lines","audit")],
        sa.Column("created_at",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()),
        sa.Column("updated_at",sa.DateTime(timezone=True),nullable=False,server_default=sa.func.now()))
    op.create_index("ix_returns_sale","return_documents",["sale_id"])
    op.create_index("ix_returns_purchase","return_documents",["purchase_id"])


def downgrade():
    op.drop_table("return_documents")
