"""Payment allocations and reversal audit. No historical backfill."""
from alembic import op
import sqlalchemy as sa

revision = "9c407d8ea516"
down_revision = "8b3f6c7d9405"
branch_labels = depends_on = None


def upgrade():
    for table in ("customer_payments", "supplier_payments"):
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column("source_journal_id", sa.Integer(), sa.ForeignKey("journal_entries.id", name=f"fk_{table}_source")))
            batch.add_column(sa.Column("verification_note", sa.Text()))
            batch.add_column(sa.Column("cancelled_at", sa.DateTime(timezone=True)))
            batch.add_column(sa.Column("cancelled_by_id", sa.Integer(), sa.ForeignKey("users.id", name=f"fk_{table}_cancel_user")))
            batch.add_column(sa.Column("cancellation_reason", sa.Text()))
            batch.add_column(sa.Column("reversal_id", sa.Integer(), sa.ForeignKey("journal_entries.id", name=f"fk_{table}_reversal")))
            batch.create_unique_constraint(f"uq_{table}_source", ["source_journal_id"])
            batch.create_unique_constraint(f"uq_{table}_reversal", ["reversal_id"])
    op.create_table("payment_allocations",
        sa.Column("id", sa.Integer(), primary_key=True),
        *[sa.Column(name, sa.Integer(), sa.ForeignKey(f"{target}.id", ondelete="RESTRICT")) for name, target in
          (("customer_payment_id", "customer_payments"), ("supplier_payment_id", "supplier_payments"), ("sale_id", "sales"), ("purchase_id", "purchases"))],
        sa.Column("amount", sa.Numeric(10, 2), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_payment_allocation_positive"),
        sa.CheckConstraint("(customer_payment_id IS NOT NULL AND sale_id IS NOT NULL AND supplier_payment_id IS NULL AND purchase_id IS NULL) OR (supplier_payment_id IS NOT NULL AND purchase_id IS NOT NULL AND customer_payment_id IS NULL AND sale_id IS NULL)", name="ck_payment_allocation_kind"))
    for column in ("customer_payment_id", "supplier_payment_id", "sale_id", "purchase_id"):
        op.create_index(f"ix_payment_allocations_{column}", "payment_allocations", [column])
    op.create_table("payment_commands",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("request_key", sa.String(80), nullable=False, unique=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))


def downgrade():
    # Downgrading a populated allocation ledger would discard financial audit history.
    connection = op.get_bind()
    if connection.execute(sa.text("SELECT COUNT(*) FROM payment_commands")).scalar():
        raise RuntimeError("Cannot discard payment audit history. Restore a verified backup instead.")
    op.drop_table("payment_allocations")
    op.drop_table("payment_commands")
    for table in ("customer_payments", "supplier_payments"):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(f"uq_{table}_source", type_="unique")
            batch.drop_constraint(f"uq_{table}_reversal", type_="unique")
            for name in ("source", "cancel_user", "reversal"):
                batch.drop_constraint(f"fk_{table}_{name}", type_="foreignkey")
            for column in ("source_journal_id", "verification_note", "cancelled_at", "cancelled_by_id", "cancellation_reason", "reversal_id"):
                batch.drop_column(column)
